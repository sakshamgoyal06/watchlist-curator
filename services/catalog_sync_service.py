"""Catalog sync orchestrator for metadata, offers, and rating signals."""

from __future__ import annotations

from typing import Dict, Any, Optional
import logging

from db.sqlite import DatabaseOperations, SessionLocal
from services.metadata_provider import CompositeMetadataProvider
from services.availability_provider import CompositeAvailabilityProvider
from services.ratings_provider import CompositeRatingsProvider
from app.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()


class CatalogSyncService:
    """Syncs a canonical content record from provider adapters."""

    def __init__(self, session_factory=None):
        self.metadata_provider = CompositeMetadataProvider()
        self.availability_provider = CompositeAvailabilityProvider()
        self.ratings_provider = CompositeRatingsProvider()
        self.session_factory = session_factory or SessionLocal

    def sync_title(
        self,
        title: str,
        year: Optional[int] = None,
        content_type: Optional[str] = None,
        country_code: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        country = (country_code or settings.default_country_code or "IN").upper()
        metadata = self.metadata_provider.search_title(title=title, year=year, content_type=content_type)
        if not metadata:
            logger.info("No metadata found for title=%s", title)
            return None

        db = self.session_factory()
        try:
            db_ops = DatabaseOperations(db)
            item = db_ops.upsert_content_item(metadata)

            offers = self.availability_provider.get_offers(
                tmdb_id=item.tmdb_id,
                imdb_id=item.imdb_id,
                country_code=country,
                content_type=item.content_type,
            )
            db_ops.replace_content_offers(item.id, offers)

            rating_data = self.ratings_provider.get_ratings(
                imdb_id=item.imdb_id,
                title=item.title,
                year=item.release_year,
            )
            if rating_data:
                item_update = {
                    "tmdb_id": item.tmdb_id,
                    "imdb_id": rating_data.get("imdb_id") or item.imdb_id,
                    "title": item.title,
                    "avg_vote": rating_data.get("avg_vote"),
                    "vote_count": rating_data.get("vote_count"),
                }
                item = db_ops.upsert_content_item(item_update)
                db_ops.replace_content_reviews(item.id, rating_data.get("reviews", []))

            return {
                "content_id": item.id,
                "title": item.title,
                "country_code": country,
                "offers_synced": len(offers),
                "has_ratings": bool(rating_data),
            }
        finally:
            db.close()
