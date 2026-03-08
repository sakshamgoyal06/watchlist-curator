"""Ratings and review provider adapters."""

from __future__ import annotations

from typing import Dict, Any, Optional, List
import logging
import requests

from app.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()


class RatingsProvider:
    """Interface for ratings and review signal providers."""

    def get_ratings(self, imdb_id: Optional[str], title: str, year: Optional[int] = None) -> Dict[str, Any]:
        raise NotImplementedError


class OMDbRatingsProvider(RatingsProvider):
    """OMDb integration used as practical fallback for ratings/review snippets."""

    def __init__(self):
        self.api_key = settings.omdb_api_key
        self.base_url = "https://www.omdbapi.com/"

    def get_ratings(self, imdb_id: Optional[str], title: str, year: Optional[int] = None) -> Dict[str, Any]:
        if not self.api_key:
            return {}
        params: Dict[str, Any] = {"apikey": self.api_key, "plot": "short", "tomatoes": "true"}
        if imdb_id:
            params["i"] = imdb_id
        else:
            params["t"] = title
            if year:
                params["y"] = year

        response = requests.get(self.base_url, params=params, timeout=12)
        response.raise_for_status()
        payload = response.json()
        if payload.get("Response") == "False":
            return {}

        try:
            avg_vote = float(payload["imdbRating"]) if payload.get("imdbRating") not in {None, "N/A"} else None
        except ValueError:
            avg_vote = None
        try:
            vote_count = int(str(payload.get("imdbVotes", "0")).replace(",", "")) if payload.get("imdbVotes") not in {None, "N/A"} else None
        except ValueError:
            vote_count = None

        reviews: List[Dict[str, Any]] = []
        ratings_list = payload.get("Ratings", []) or []
        for rating in ratings_list[:3]:
            source = rating.get("Source", "rating")
            value = rating.get("Value", "")
            reviews.append(
                {
                    "source": "omdb",
                    "author": source,
                    "external_review_id": f"{source}:{title}",
                    "rating": None,
                    "summary": f"{source} score: {value}",
                    "sentiment_label": "positive" if "100%" in value else None,
                    "sentiment_score": None,
                    "review_url": None,
                }
            )

        return {
            "imdb_id": payload.get("imdbID") or imdb_id,
            "avg_vote": avg_vote,
            "vote_count": vote_count,
            "reviews": reviews,
        }


class IMDbLicensedRatingsProvider(RatingsProvider):
    """Placeholder for IMDb licensed API integration via AWS Data Exchange."""

    def get_ratings(self, imdb_id: Optional[str], title: str, year: Optional[int] = None) -> Dict[str, Any]:
        # Intentionally left as a stub to avoid coupling AWS credentials in local dev.
        # Production adapter should call Data Exchange GraphQL endpoint.
        logger.info("IMDb licensed provider not configured in local runtime for title=%s", title)
        return {}


class CompositeRatingsProvider(RatingsProvider):
    """Combines licensed and fallback ratings providers."""

    def __init__(self, providers: Optional[List[RatingsProvider]] = None):
        self.providers = providers or [IMDbLicensedRatingsProvider(), OMDbRatingsProvider()]

    def get_ratings(self, imdb_id: Optional[str], title: str, year: Optional[int] = None) -> Dict[str, Any]:
        for provider in self.providers:
            try:
                data = provider.get_ratings(imdb_id=imdb_id, title=title, year=year)
                if data:
                    return data
            except Exception as exc:
                logger.warning("Ratings provider %s failed for %s: %s", provider.__class__.__name__, title, exc)
        return {}
