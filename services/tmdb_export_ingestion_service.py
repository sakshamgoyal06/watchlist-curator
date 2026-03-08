"""High-volume catalog ingestion from TMDB daily export dumps."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
import gzip
import io
import json
import logging
from pathlib import Path
from typing import Dict, Any, Iterable, List, Optional, Set, Tuple

import requests

from app.config import get_settings
from db.models import ContentItem
from db.sqlite import SessionLocal
from utils.language_normalization import normalize_language_display

logger = logging.getLogger(__name__)
settings = get_settings()


@dataclass
class IngestionStats:
    requested_target: int
    inserted: int = 0
    skipped_existing: int = 0
    processed_records: int = 0
    source_files: List[str] = None

    def __post_init__(self):
        if self.source_files is None:
            self.source_files = []


class TMDBExportIngestionService:
    """Bulk ingests titles from TMDB export files with resumable behavior."""

    def __init__(self, session_factory=None):
        self.session_factory = session_factory or SessionLocal
        self.api_key = settings.tmdb_api_key
        self.exports_base_url = settings.tmdb_exports_base_url.rstrip("/")
        self.batch_size = max(100, int(settings.bulk_ingest_batch_size))
        self.max_days_back = max(1, int(settings.bulk_ingest_max_days_back))
        self.checkpoint_file = Path(settings.bulk_ingest_checkpoint_file)

    def ingest_catalog(
        self,
        target_titles: Optional[int] = None,
        include_movies: bool = True,
        include_tv: bool = True,
    ) -> Dict[str, Any]:
        """Ingest up to target_titles into content_items from TMDB exports."""
        if not self.api_key:
            raise ValueError("TMDB_API_KEY is required for bulk ingestion")

        target = int(target_titles or settings.bulk_ingest_target_titles)
        stats = IngestionStats(requested_target=target)
        existing_tmdb_ids = self._load_existing_tmdb_ids()
        pending: List[ContentItem] = []

        kinds: List[Tuple[str, str]] = []
        if include_movies:
            kinds.append(("movie_ids", "movie"))
        if include_tv:
            kinds.append(("tv_series_ids", "show"))

        db = self.session_factory()
        try:
            for export_kind, content_type in kinds:
                file_date = self._resolve_export_date(export_kind)
                if not file_date:
                    logger.warning("No export file found for %s in last %s days", export_kind, self.max_days_back)
                    continue
                source_file = self._build_export_filename(export_kind, file_date)
                stats.source_files.append(source_file)

                for record in self._iter_export_records(export_kind, file_date):
                    if stats.inserted >= target:
                        break
                    stats.processed_records += 1

                    tmdb_id = record.get("id")
                    if not isinstance(tmdb_id, int):
                        continue
                    if tmdb_id in existing_tmdb_ids:
                        stats.skipped_existing += 1
                        continue

                    title = (
                        record.get("title")
                        or record.get("name")
                        or record.get("original_title")
                        or record.get("original_name")
                    )
                    if not title:
                        continue

                    original_title = (
                        record.get("original_title")
                        or record.get("original_name")
                        or title
                    )
                    language = normalize_language_display(record.get("original_language"))
                    search_text = f"{title} {original_title}".strip().lower()
                    item = ContentItem(
                        title=title,
                        tmdb_id=tmdb_id,
                        content_type=content_type,
                        brief="Imported from TMDB export snapshot.",
                        genre="Unknown",
                        mood="neutral",
                        time_minutes=0,
                        intensity="light",
                        platform="Unknown",
                        india_available=True,
                        language=language,
                        tags=None,
                        youtube_url=None,
                        content_origin="tmdb_export",
                        search_text=search_text,
                    )
                    pending.append(item)
                    existing_tmdb_ids.add(tmdb_id)
                    stats.inserted += 1

                    if len(pending) >= self.batch_size:
                        db.bulk_save_objects(pending)
                        db.commit()
                        pending.clear()
                        self._write_checkpoint(stats, export_kind, file_date)

                if stats.inserted >= target:
                    break

            if pending:
                db.bulk_save_objects(pending)
                db.commit()
                pending.clear()

            self._write_checkpoint(stats, "done", datetime.utcnow().date().isoformat())
            return {
                "requested_target": stats.requested_target,
                "inserted": stats.inserted,
                "skipped_existing": stats.skipped_existing,
                "processed_records": stats.processed_records,
                "source_files": stats.source_files,
                "checkpoint_file": str(self.checkpoint_file),
            }
        finally:
            db.close()

    def _load_existing_tmdb_ids(self) -> Set[int]:
        db = self.session_factory()
        try:
            rows = db.query(ContentItem.tmdb_id).filter(ContentItem.tmdb_id.isnot(None)).all()
            return {int(row[0]) for row in rows if row[0] is not None}
        finally:
            db.close()

    def _candidate_dates(self) -> Iterable[datetime]:
        today = datetime.utcnow().date()
        for delta in range(self.max_days_back):
            yield today - timedelta(days=delta)

    def _build_export_filename(self, export_kind: str, date_obj) -> str:
        return f"{export_kind}_{date_obj:%m_%d_%Y}.json.gz"

    def _resolve_export_date(self, export_kind: str):
        for date_obj in self._candidate_dates():
            filename = self._build_export_filename(export_kind, date_obj)
            url = f"{self.exports_base_url}/{filename}"
            try:
                response = requests.head(url, timeout=10)
                if response.status_code == 200:
                    return date_obj
            except Exception:
                continue
        return None

    def _iter_export_records(self, export_kind: str, date_obj) -> Iterable[Dict[str, Any]]:
        filename = self._build_export_filename(export_kind, date_obj)
        url = f"{self.exports_base_url}/{filename}"
        response = requests.get(url, timeout=60)
        response.raise_for_status()

        with gzip.GzipFile(fileobj=io.BytesIO(response.content), mode="rb") as gz:
            for raw_line in gz:
                line = raw_line.decode("utf-8").strip()
                if not line:
                    continue
                try:
                    yield json.loads(line)
                except json.JSONDecodeError:
                    continue

    def _write_checkpoint(self, stats: IngestionStats, stage: str, marker: str):
        self.checkpoint_file.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "updated_at_utc": datetime.utcnow().isoformat(),
            "stage": stage,
            "marker": str(marker),
            "requested_target": stats.requested_target,
            "inserted": stats.inserted,
            "skipped_existing": stats.skipped_existing,
            "processed_records": stats.processed_records,
            "source_files": stats.source_files,
        }
        self.checkpoint_file.write_text(json.dumps(payload, indent=2), encoding="utf-8")
