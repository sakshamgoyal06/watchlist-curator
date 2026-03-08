"""Bulk metadata enrichment for existing TMDB-backed catalog rows."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
import json
import logging
from pathlib import Path
import time
from typing import Any, Dict, List, Optional, Tuple

import requests

from app.config import get_settings
from db.models import ContentItem
from db.sqlite import SessionLocal
from utils.language_normalization import normalize_language_display

logger = logging.getLogger(__name__)
settings = get_settings()


class MetadataEnrichmentService:
    """Enriches existing content rows using TMDB detail APIs by tmdb_id."""

    def __init__(self, session_factory=None):
        self.session_factory = session_factory or SessionLocal
        self.api_key = settings.tmdb_api_key
        self.base_url = settings.tmdb_base_url.rstrip("/")
        self.batch_size = max(50, int(settings.metadata_enrich_batch_size))
        self.delay_seconds = max(0.0, float(settings.metadata_enrich_delay_seconds))
        self.workers = max(1, int(settings.metadata_enrich_workers))
        self.request_timeout = max(3, int(settings.metadata_enrich_request_timeout_seconds))
        self.retries = max(0, int(settings.metadata_enrich_retries))
        self.checkpoint_file = Path(settings.metadata_enrich_checkpoint_file)
        self.priority_languages = [
            value.strip().lower()
            for value in str(settings.metadata_enrich_priority_languages).split(",")
            if value.strip()
        ]
        self.priority_platforms = [
            value.strip().lower()
            for value in str(settings.metadata_enrich_priority_platforms).split(",")
            if value.strip()
        ]

    def enrich(self, target_updates: int = 10000, source_origin: Optional[str] = "tmdb_export") -> Dict[str, Any]:
        if not self.api_key:
            raise ValueError("TMDB_API_KEY is required for metadata enrichment")

        checkpoint = self._load_checkpoint()
        last_id = int(checkpoint.get("last_id", 0))
        updated = 0
        processed = 0
        not_found = 0
        failures = 0
        db = self.session_factory()
        try:
            while updated < target_updates:
                remaining_updates = max(target_updates - updated, 0)
                chunk_limit = min(self.batch_size, remaining_updates)
                chunk = self._select_candidates(
                    db=db,
                    last_id=last_id,
                    source_origin=source_origin,
                    limit_count=chunk_limit,
                )
                if not chunk:
                    break

                fetch_results = self._fetch_chunk_parallel(chunk)
                for item, payload, error in fetch_results:
                    processed += 1
                    last_id = item.id
                    if error:
                        failures += 1
                        logger.warning("Metadata enrich failed for item_id=%s tmdb_id=%s: %s", item.id, item.tmdb_id, error)
                        continue
                    if payload is None:
                        not_found += 1
                        continue

                    changed = self._apply_payload(item, payload)
                    if changed:
                        updated += 1

                    if processed % self.batch_size == 0:
                        db.commit()
                        self._write_checkpoint(last_id=last_id, processed=processed, updated=updated, not_found=not_found, failures=failures)

                    if updated >= target_updates:
                        break

                if self.delay_seconds:
                    time.sleep(self.delay_seconds)

            db.commit()
            self._write_checkpoint(last_id=last_id, processed=processed, updated=updated, not_found=not_found, failures=failures)
            return {
                "target_updates": target_updates,
                "updated": updated,
                "processed": processed,
                "not_found": not_found,
                "failures": failures,
                "last_id": last_id,
                "checkpoint_file": str(self.checkpoint_file),
            }
        finally:
            db.close()

    def _select_candidates(self, db, last_id: int, source_origin: Optional[str], limit_count: int) -> List[ContentItem]:
        query = db.query(ContentItem).filter(
            ContentItem.id > last_id,
            ContentItem.tmdb_id.isnot(None),
        )
        if source_origin:
            query = query.filter(ContentItem.content_origin == source_origin)

        # Focus first on low-quality placeholder records from export ingestion.
        query = query.filter(
            (ContentItem.language == "Unknown")
            | (ContentItem.genre == "Unknown")
            | (ContentItem.brief == "Imported from TMDB export snapshot.")
            | (ContentItem.release_year.is_(None))
            | (ContentItem.poster_url.is_(None))
            | (ContentItem.imdb_id.is_(None))
        )
        scan_limit = max(1, int(limit_count) * 6)
        candidates = query.order_by(ContentItem.id.asc()).limit(scan_limit).all()
        if not candidates:
            return []

        ranked = sorted(
            candidates,
            key=lambda item: (-self._priority_score(item), item.id),
        )
        return ranked[: max(1, int(limit_count))]

    def _priority_score(self, item: ContentItem) -> int:
        """Prioritize rows likely to impact users quickly."""
        score = 0
        language = str(item.language or "").strip().lower()
        platform = str(item.platform or "").strip().lower()
        if language and language in self.priority_languages:
            score += 3
        if any(name in platform for name in self.priority_platforms):
            score += 2
        if language == "unknown":
            score += 1
        return score

    def _fetch_chunk_parallel(self, chunk: List[ContentItem]) -> List[Tuple[ContentItem, Optional[Dict[str, Any]], Optional[str]]]:
        """Fetch TMDB payloads in parallel for a chunk."""
        results_by_id: Dict[int, Tuple[Optional[Dict[str, Any]], Optional[str]]] = {}
        with ThreadPoolExecutor(max_workers=self.workers) as executor:
            future_to_item = {
                executor.submit(self._fetch_tmdb_payload, item.tmdb_id, item.content_type): item for item in chunk
            }
            for future in as_completed(future_to_item):
                item = future_to_item[future]
                try:
                    payload = future.result()
                    results_by_id[item.id] = (payload, None)
                except Exception as exc:
                    results_by_id[item.id] = (None, str(exc))

        ordered: List[Tuple[ContentItem, Optional[Dict[str, Any]], Optional[str]]] = []
        for item in chunk:
            payload, error = results_by_id.get(item.id, (None, "Missing future result"))
            ordered.append((item, payload, error))
        return ordered

    def _fetch_tmdb_payload(self, tmdb_id: int, content_type: str) -> Optional[Dict[str, Any]]:
        media_type = "tv" if str(content_type).lower() in {"show", "series", "tv"} else "movie"
        detail_url = f"{self.base_url}/{media_type}/{tmdb_id}"
        params = {
            "api_key": self.api_key,
            "append_to_response": "external_ids",
        }

        attempts = self.retries + 1
        for attempt in range(attempts):
            detail_resp = requests.get(detail_url, params=params, timeout=self.request_timeout)
            if detail_resp.status_code == 404:
                return None
            if detail_resp.status_code in {429, 500, 502, 503, 504} and attempt < attempts - 1:
                time.sleep(0.4 * (attempt + 1))
                continue
            detail_resp.raise_for_status()
            details = detail_resp.json()
            return {
                "details": details,
                "external_ids": details.get("external_ids") or {},
                "media_type": media_type,
            }
        return None

    def _apply_payload(self, item: ContentItem, payload: Dict[str, Any]) -> bool:
        details = payload["details"]
        external_ids = payload["external_ids"]
        media_type = payload["media_type"]
        changed = False

        title = details.get("title") or details.get("name")
        if title and item.title != title:
            item.title = title
            changed = True

        overview = details.get("overview")
        if overview and item.brief != overview:
            item.brief = overview
            changed = True

        genres = details.get("genres") or []
        genre_str = ", ".join([g.get("name") for g in genres if g.get("name")]) if genres else None
        if genre_str and item.genre != genre_str:
            item.genre = genre_str
            changed = True

        language = normalize_language_display(details.get("original_language"))
        if language and item.language != language:
            item.language = language
            changed = True

        release = details.get("release_date") or details.get("first_air_date") or ""
        if release[:4].isdigit():
            year = int(release[:4])
            if item.release_year != year:
                item.release_year = year
                changed = True

        runtime = details.get("runtime")
        if runtime is None and media_type == "tv":
            episode_run = details.get("episode_run_time") or []
            runtime = int(episode_run[0]) if episode_run else 0
        if isinstance(runtime, int) and item.time_minutes != runtime:
            item.time_minutes = runtime
            changed = True

        poster_path = details.get("poster_path")
        poster_url = f"https://image.tmdb.org/t/p/w500{poster_path}" if poster_path else None
        if poster_url and item.poster_url != poster_url:
            item.poster_url = poster_url
            changed = True

        backdrop_path = details.get("backdrop_path")
        backdrop_url = f"https://image.tmdb.org/t/p/w780{backdrop_path}" if backdrop_path else None
        if backdrop_url and item.backdrop_url != backdrop_url:
            item.backdrop_url = backdrop_url
            changed = True

        imdb_id = external_ids.get("imdb_id")
        if imdb_id and item.imdb_id != imdb_id:
            item.imdb_id = imdb_id
            changed = True

        avg_vote = details.get("vote_average")
        if avg_vote is not None and item.avg_vote != avg_vote:
            item.avg_vote = avg_vote
            changed = True

        vote_count = details.get("vote_count")
        if vote_count is not None and item.vote_count != vote_count:
            item.vote_count = vote_count
            changed = True

        if changed:
            item.content_origin = "tmdb_enriched"
            item.search_text = f"{item.title} {item.brief or ''}".lower().strip()
        return changed

    def _load_checkpoint(self) -> Dict[str, Any]:
        if not self.checkpoint_file.exists():
            return {}
        try:
            return json.loads(self.checkpoint_file.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def _write_checkpoint(self, last_id: int, processed: int, updated: int, not_found: int, failures: int):
        self.checkpoint_file.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "updated_at_utc": datetime.utcnow().isoformat(),
            "last_id": int(last_id),
            "processed": int(processed),
            "updated": int(updated),
            "not_found": int(not_found),
            "failures": int(failures),
        }
        self.checkpoint_file.write_text(json.dumps(payload, indent=2), encoding="utf-8")
