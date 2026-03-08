"""Provider adapters for canonical content metadata."""

from __future__ import annotations

from typing import Dict, Any, Optional, List
import logging
import requests

from app.config import get_settings
from utils.language_normalization import normalize_language_display

logger = logging.getLogger(__name__)
settings = get_settings()


class MetadataProvider:
    """Interface for metadata provider adapters."""

    def search_title(self, title: str, year: Optional[int] = None, content_type: Optional[str] = None) -> Optional[Dict[str, Any]]:
        raise NotImplementedError


class TMDBMetadataProvider(MetadataProvider):
    """TMDB implementation for canonical title metadata."""

    def __init__(self):
        self.api_key = settings.tmdb_api_key
        self.base_url = settings.tmdb_base_url.rstrip("/")

    def _get(self, path: str, params: Dict[str, Any]) -> Dict[str, Any]:
        if not self.api_key:
            raise ValueError("TMDB_API_KEY is not configured")
        response = requests.get(
            f"{self.base_url}{path}",
            params={"api_key": self.api_key, **params},
            timeout=12,
        )
        response.raise_for_status()
        return response.json()

    def search_title(self, title: str, year: Optional[int] = None, content_type: Optional[str] = None) -> Optional[Dict[str, Any]]:
        media_type = "tv" if content_type in {"show", "series", "tv"} else "movie"
        payload = {"query": title, "include_adult": False}
        if year and media_type == "movie":
            payload["year"] = year
        search = self._get(f"/search/{media_type}", payload)
        results = search.get("results") or []
        if not results:
            return None

        best = results[0]
        details = self._get(f"/{media_type}/{best['id']}", {})
        external_ids = self._get(f"/{media_type}/{best['id']}/external_ids", {})
        release = details.get("release_date") or details.get("first_air_date") or ""

        return {
            "title": details.get("title") or details.get("name") or title,
            "tmdb_id": best["id"],
            "imdb_id": external_ids.get("imdb_id"),
            "release_year": int(release[:4]) if release[:4].isdigit() else None,
            "content_type": "show" if media_type == "tv" else "movie",
            "brief": details.get("overview") or "Description unavailable",
            "genre": ", ".join([g["name"] for g in details.get("genres", [])]) or "Unknown",
            "mood": "neutral",
            "time_minutes": details.get("runtime") or 0,
            "intensity": "light",
            "platform": "Unknown",
            "india_available": True,
            "language": normalize_language_display(details.get("original_language")),
            "tags": None,
            "youtube_url": None,
            "poster_url": (
                f"https://image.tmdb.org/t/p/w500{details['poster_path']}"
                if details.get("poster_path")
                else None
            ),
            "backdrop_url": (
                f"https://image.tmdb.org/t/p/w780{details['backdrop_path']}"
                if details.get("backdrop_path")
                else None
            ),
            "avg_vote": details.get("vote_average"),
            "vote_count": details.get("vote_count"),
            "content_origin": "tmdb",
            "search_text": f"{title} {(details.get('overview') or '')}".lower(),
        }


class YouTubeMetadataProvider(MetadataProvider):
    """Fallback metadata for YouTube-first or trailer-first discovery."""

    def __init__(self):
        self.api_key = settings.youtube_api_key

    def search_title(self, title: str, year: Optional[int] = None, content_type: Optional[str] = None) -> Optional[Dict[str, Any]]:
        if not self.api_key:
            return None
        response = requests.get(
            "https://www.googleapis.com/youtube/v3/search",
            params={
                "key": self.api_key,
                "part": "snippet",
                "type": "video",
                "maxResults": 5,
                "q": f"{title} official trailer",
                "videoType": "movie",
            },
            timeout=12,
        )
        response.raise_for_status()
        items = response.json().get("items", [])
        if not items:
            return None
        video_id = items[0]["id"]["videoId"]
        return {
            "title": title,
            "content_type": content_type or "movie",
            "brief": "Metadata imported from YouTube search fallback.",
            "genre": "Unknown",
            "mood": "neutral",
            "time_minutes": 0,
            "intensity": "light",
            "platform": "YouTube",
            "india_available": True,
            "language": "Unknown",
            "youtube_url": f"https://www.youtube.com/watch?v={video_id}",
            "content_origin": "youtube",
            "search_text": title.lower(),
        }


class AppleMetadataProvider(MetadataProvider):
    """Fallback metadata adapter using iTunes Search API."""

    def search_title(self, title: str, year: Optional[int] = None, content_type: Optional[str] = None) -> Optional[Dict[str, Any]]:
        response = requests.get(
            "https://itunes.apple.com/search",
            params={
                "term": title,
                "media": "movie",
                "entity": "movie",
                "country": "IN",
                "limit": 5,
            },
            timeout=12,
        )
        response.raise_for_status()
        items = response.json().get("results", [])
        if not items:
            return None
        match = items[0]
        release_date = str(match.get("releaseDate", ""))
        return {
            "title": match.get("trackName") or title,
            "release_year": int(release_date[:4]) if release_date[:4].isdigit() else None,
            "content_type": "movie",
            "brief": match.get("longDescription") or match.get("shortDescription") or "Description unavailable",
            "genre": match.get("primaryGenreName", "Unknown"),
            "mood": "neutral",
            "time_minutes": int(match["trackTimeMillis"] / 60000) if match.get("trackTimeMillis") else 0,
            "intensity": "light",
            "platform": "Apple TV",
            "india_available": True,
            "language": "Unknown",
            "poster_url": match.get("artworkUrl100"),
            "content_origin": "apple_itunes",
            "search_text": f"{title} {match.get('primaryGenreName', '')}".lower(),
        }


class CompositeMetadataProvider(MetadataProvider):
    """Orchestrates provider order: TMDB first, then Apple/YouTube fallbacks."""

    def __init__(self, providers: Optional[List[MetadataProvider]] = None):
        self.providers = providers or [
            TMDBMetadataProvider(),
            AppleMetadataProvider(),
            YouTubeMetadataProvider(),
        ]

    def search_title(self, title: str, year: Optional[int] = None, content_type: Optional[str] = None) -> Optional[Dict[str, Any]]:
        for provider in self.providers:
            try:
                result = provider.search_title(title=title, year=year, content_type=content_type)
                if result:
                    return result
            except Exception as exc:
                logger.warning("Metadata provider %s failed for %s: %s", provider.__class__.__name__, title, exc)
        return None
