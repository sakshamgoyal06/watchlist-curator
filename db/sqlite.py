"""SQLite database connection and operations."""

from sqlalchemy import create_engine, text, inspect, func
from sqlalchemy.orm import sessionmaker, Session
from typing import Optional, List, Dict, Any
import logging
from datetime import datetime, timedelta
import json

from app.config import get_settings
from db.models import (
    Base,
    ContentItem,
    UserMemory,
    UserWatchlistItem,
    InteractionLog,
    ChatTranscript,
    ContentOffer,
    ContentReview,
    UserFeedbackEvent,
)
from utils.language_normalization import normalize_language_display, expand_language_aliases

logger = logging.getLogger(__name__)
settings = get_settings()

# Create synchronous engine for database initialization
sync_engine = create_engine(
    settings.database_url,
    connect_args={"check_same_thread": False} if "sqlite" in settings.database_url else {}
)

# Create session factory
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=sync_engine)


def get_db() -> Session:
    """Get database session."""
    db = SessionLocal()
    try:
        return db
    finally:
        pass  # Session will be closed by caller


async def init_database():
    """Initialize database tables."""
    try:
        # Create all tables
        Base.metadata.create_all(bind=sync_engine)
        _ensure_schema_compatibility()
        logger.info("Database tables created successfully")
        
        # Check if we need to seed data
        db = SessionLocal()
        try:
            content_count = db.query(ContentItem).count()
            if content_count == 0:
                logger.info("Database is empty, seeding with initial data...")
                from db.seed import seed_database
                await seed_database()
        finally:
            db.close()
            
    except Exception as e:
        logger.error(f"Database initialization failed: {e}")
        raise


def _table_exists(table_name: str) -> bool:
    inspector = inspect(sync_engine)
    return table_name in inspector.get_table_names()


def _column_exists(table_name: str, column_name: str) -> bool:
    if not _table_exists(table_name):
        return False
    inspector = inspect(sync_engine)
    columns = inspector.get_columns(table_name)
    return any(col["name"] == column_name for col in columns)


def _ensure_column(table_name: str, column_name: str, column_type_sql: str):
    if _column_exists(table_name, column_name):
        return
    with sync_engine.begin() as conn:
        conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {column_type_sql}"))
    logger.info(f"Added missing column '{column_name}' to '{table_name}'")


def _ensure_schema_compatibility():
    """Apply additive schema upgrades for existing local SQLite databases."""
    # New columns for canonical content model
    _ensure_column("content_items", "tmdb_id", "INTEGER")
    _ensure_column("content_items", "imdb_id", "VARCHAR(20)")
    _ensure_column("content_items", "release_year", "INTEGER")
    _ensure_column("content_items", "poster_url", "VARCHAR(512)")
    _ensure_column("content_items", "backdrop_url", "VARCHAR(512)")
    _ensure_column("content_items", "avg_vote", "FLOAT")
    _ensure_column("content_items", "vote_count", "INTEGER")
    _ensure_column("content_items", "content_origin", "VARCHAR(50) DEFAULT 'seed'")
    _ensure_column("content_items", "metadata_updated_at", "DATETIME")
    _normalize_existing_language_values()


def _normalize_existing_language_values():
    """Backfill legacy language values (e.g., EN -> English)."""
    session = SessionLocal()
    try:
        items = session.query(ContentItem).all()
        changed = 0
        for item in items:
            normalized = normalize_language_display(item.language)
            if normalized != item.language:
                item.language = normalized
                changed += 1
        if changed:
            session.commit()
            logger.info("Normalized language values for %s content rows", changed)
    except Exception as exc:
        session.rollback()
        logger.warning("Language normalization backfill skipped: %s", exc)
    finally:
        session.close()


class DatabaseOperations:
    """Database operations helper class."""
    
    def __init__(self, db: Session):
        self.db = db
    
    # Content operations
    def get_content_items(
        self,
        genre: Optional[str] = None,
        mood: Optional[str] = None,
        max_time: Optional[int] = None,
        platform: Optional[str] = None,
        language: Optional[str] = None,
        content_type: Optional[str] = None,
        country_code: Optional[str] = None,
        monetization_types: Optional[List[str]] = None,
        subscription_only: bool = False,
        limit: int = 10
    ) -> List[ContentItem]:
        """Get content items with filters."""
        query = self.db.query(ContentItem)
        
        if genre:
            query = query.filter(ContentItem.genre.contains(genre))
        if mood:
            query = query.filter(ContentItem.mood == mood)
        if max_time:
            query = query.filter(ContentItem.time_minutes <= max_time)
        if language:
            language_aliases = sorted(expand_language_aliases(language))
            query = query.filter(func.lower(ContentItem.language).in_(language_aliases))
        if content_type:
            query = query.filter(ContentItem.content_type == content_type)
        if platform:
            # Keep legacy platform text filter support for seeded titles.
            query = query.filter(ContentItem.platform.contains(platform))

        # Country filtering is disabled for now; only monetization controls offer join/filtering.
        needs_offer_join = bool(monetization_types or subscription_only)
        if needs_offer_join:
            query = query.join(ContentOffer, ContentOffer.content_id == ContentItem.id)
            query = query.filter(ContentOffer.is_active.is_(True))
            if subscription_only:
                query = query.filter(ContentOffer.monetization_type == "flatrate")
            elif monetization_types:
                normalized_types = [m.lower() for m in monetization_types]
                query = query.filter(ContentOffer.monetization_type.in_(normalized_types))

        return query.distinct(ContentItem.id).limit(limit).all()
    
    def search_content_by_title(self, title: str) -> Optional[ContentItem]:
        """Search for content by title (exact or partial match)."""
        # First try exact match
        item = self.db.query(ContentItem).filter(
            ContentItem.title.ilike(f"%{title}%")
        ).first()
        
        if not item:
            # Try search in search_text field
            item = self.db.query(ContentItem).filter(
                ContentItem.search_text.contains(title.lower())
            ).first()
        
        return item

    def get_content_offers(
        self,
        content_id: int,
        country_code: Optional[str] = None,
        monetization_types: Optional[List[str]] = None,
    ) -> List[ContentOffer]:
        """Get active offers for a content item, optionally filtered by country and type."""
        query = self.db.query(ContentOffer).filter(
            ContentOffer.content_id == content_id,
            ContentOffer.is_active.is_(True),
        )
        # Country filtering is disabled for now.
        if monetization_types:
            normalized_types = [m.lower() for m in monetization_types]
            query = query.filter(ContentOffer.monetization_type.in_(normalized_types))
        return query.all()

    def upsert_content_item(self, payload: Dict[str, Any]) -> ContentItem:
        """Create or update canonical content item by TMDB ID or title."""
        tmdb_id = payload.get("tmdb_id")
        item = None
        if tmdb_id:
            item = self.db.query(ContentItem).filter(ContentItem.tmdb_id == tmdb_id).first()
        if not item and payload.get("imdb_id"):
            item = self.db.query(ContentItem).filter(ContentItem.imdb_id == payload["imdb_id"]).first()
        if not item and payload.get("title"):
            item = self.db.query(ContentItem).filter(ContentItem.title == payload["title"]).first()

        allowed_fields = {
            "title",
            "tmdb_id",
            "imdb_id",
            "release_year",
            "content_type",
            "seasons",
            "episodes",
            "brief",
            "genre",
            "mood",
            "time_minutes",
            "intensity",
            "platform",
            "india_available",
            "language",
            "tags",
            "youtube_url",
            "poster_url",
            "backdrop_url",
            "avg_vote",
            "vote_count",
            "content_origin",
            "search_text",
        }
        updates = {k: v for k, v in payload.items() if k in allowed_fields and v is not None}
        if "language" in updates:
            updates["language"] = normalize_language_display(updates["language"])

        if item:
            for key, value in updates.items():
                setattr(item, key, value)
        else:
            # Keep required fields compatible with existing schema expectations.
            defaults = {
                "content_type": "movie",
                "brief": "Description unavailable",
                "genre": "Unknown",
                "mood": "neutral",
                "time_minutes": 0,
                "intensity": "light",
                "platform": "Unknown",
                "language": "Unknown",
                "search_text": (payload.get("title") or "").lower(),
                "content_origin": "provider_api",
            }
            defaults.update(updates)
            item = ContentItem(**defaults)
            self.db.add(item)

        self.db.commit()
        self.db.refresh(item)
        return item

    def replace_content_offers(self, content_id: int, offers: List[Dict[str, Any]]) -> int:
        """Replace offers for a content item in a refresh-safe way."""
        self.db.query(ContentOffer).filter(ContentOffer.content_id == content_id).delete()
        for offer in offers:
            offer_obj = ContentOffer(
                content_id=content_id,
                country_code=str(offer.get("country_code", "IN")).upper(),
                provider_name=offer.get("provider_name", "Unknown"),
                provider_id=str(offer["provider_id"]) if offer.get("provider_id") is not None else None,
                monetization_type=str(offer.get("monetization_type", "flatrate")).lower(),
                quality=offer.get("quality"),
                price=offer.get("price"),
                currency=offer.get("currency"),
                offer_url=offer.get("offer_url"),
                source=offer.get("source", "tmdb"),
                confidence=offer.get("confidence"),
                is_active=offer.get("is_active", True),
            )
            self.db.add(offer_obj)
        self.db.commit()
        return len(offers)

    def replace_content_reviews(self, content_id: int, reviews: List[Dict[str, Any]]) -> int:
        """Replace reviews for a content item with normalized snippets."""
        self.db.query(ContentReview).filter(ContentReview.content_id == content_id).delete()
        for review in reviews:
            review_obj = ContentReview(
                content_id=content_id,
                source=review.get("source", "unknown"),
                author=review.get("author"),
                review_url=review.get("review_url"),
                external_review_id=review.get("external_review_id"),
                rating=review.get("rating"),
                summary=review.get("summary", "").strip() or "No review summary available.",
                sentiment_label=review.get("sentiment_label"),
                sentiment_score=review.get("sentiment_score"),
            )
            self.db.add(review_obj)
        self.db.commit()
        return len(reviews)
    
    # User memory operations
    def get_user_memory(self, user_id: str) -> Optional[UserMemory]:
        """Get user memory by user_id."""
        return self.db.query(UserMemory).filter(UserMemory.user_id == user_id).first()
    
    def create_or_update_user_memory(self, user_id: str, **kwargs) -> UserMemory:
        """Create or update user memory."""
        user_memory = self.get_user_memory(user_id)
        if not user_memory:
            user_memory = UserMemory(user_id=user_id, **kwargs)
            self.db.add(user_memory)
        else:
            for key, value in kwargs.items():
                if hasattr(user_memory, key) and value is not None:
                    setattr(user_memory, key, value)
        
        self.db.commit()
        self.db.refresh(user_memory)
        return user_memory
    
    # Watchlist operations
    def get_user_watchlist(self, user_id: str) -> List[UserWatchlistItem]:
        """Get user's watchlist."""
        return self.db.query(UserWatchlistItem).filter(
            UserWatchlistItem.user_id == user_id
        ).join(ContentItem).all()
    
    def add_to_watchlist(
        self,
        user_id: str,
        content_id: int,
        added_via: str,
        notes: Optional[str] = None
    ) -> UserWatchlistItem:
        """Add item to user's watchlist."""
        # Check if already in watchlist
        existing = self.db.query(UserWatchlistItem).filter(
            UserWatchlistItem.user_id == user_id,
            UserWatchlistItem.content_id == content_id
        ).first()
        
        if existing:
            return existing
        
        # Ensure user exists in user_memory
        user_memory = self.get_user_memory(user_id)
        if not user_memory:
            user_memory = UserMemory(user_id=user_id)
            self.db.add(user_memory)
            self.db.commit()
        
        watchlist_item = UserWatchlistItem(
            user_id=user_id,
            content_id=content_id,
            added_via=added_via,
            notes=notes
        )
        self.db.add(watchlist_item)
        self.db.commit()
        self.db.refresh(watchlist_item)
        return watchlist_item
    
    def remove_from_watchlist(self, user_id: str, content_id: int) -> bool:
        """Remove item from user's watchlist."""
        item = self.db.query(UserWatchlistItem).filter(
            UserWatchlistItem.user_id == user_id,
            UserWatchlistItem.content_id == content_id
        ).first()
        
        if item:
            self.db.delete(item)
            self.db.commit()
            return True
        return False
    
    def update_watchlist_item(
        self,
        user_id: str,
        content_id: int,
        watched_status: Optional[bool] = None,
        user_rating: Optional[int] = None,
        notes: Optional[str] = None
    ) -> Optional[UserWatchlistItem]:
        """Update watchlist item."""
        item = self.db.query(UserWatchlistItem).filter(
            UserWatchlistItem.user_id == user_id,
            UserWatchlistItem.content_id == content_id
        ).first()
        
        if item:
            if watched_status is not None:
                item.watched_status = watched_status
            if user_rating is not None:
                item.user_rating = user_rating
            if notes is not None:
                item.notes = notes
            
            self.db.commit()
            self.db.refresh(item)
            return item
        return None
    
    # Interaction log operations
    def log_interaction(
        self,
        user_id: str,
        query: str,
        response_summary: Optional[str] = None,
        accepted_title: Optional[str] = None,
        intent_type: Optional[str] = None
    ) -> InteractionLog:
        """Log user interaction."""
        # Ensure user exists in user_memory
        user_memory = self.get_user_memory(user_id)
        if not user_memory:
            user_memory = UserMemory(user_id=user_id)
            self.db.add(user_memory)
            self.db.commit()
        
        interaction = InteractionLog(
            user_id=user_id,
            query=query,
            response_summary=response_summary,
            accepted_title=accepted_title,
            intent_type=intent_type
        )
        self.db.add(interaction)
        self.db.commit()
        self.db.refresh(interaction)
        return interaction
    
    def get_user_interactions(
        self,
        user_id: str,
        limit: int = 10
    ) -> List[InteractionLog]:
        """Get recent user interactions."""
        return self.db.query(InteractionLog).filter(
            InteractionLog.user_id == user_id
        ).order_by(InteractionLog.created_at.desc()).limit(limit).all()

    # Feedback signal operations
    def log_feedback_event(
        self,
        user_id: str,
        feedback_type: str,
        content_id: Optional[int] = None,
        feedback_value: Optional[float] = None,
        context: Optional[str] = None,
    ) -> UserFeedbackEvent:
        """Persist an explicit user feedback signal."""
        user_memory = self.get_user_memory(user_id)
        if not user_memory:
            user_memory = UserMemory(user_id=user_id)
            self.db.add(user_memory)
            self.db.commit()

        event = UserFeedbackEvent(
            user_id=user_id,
            content_id=content_id,
            feedback_type=feedback_type,
            feedback_value=feedback_value,
            context=context,
        )
        self.db.add(event)
        self.db.commit()
        self.db.refresh(event)
        return event

    def get_user_feedback_events(self, user_id: str, limit: int = 50) -> List[UserFeedbackEvent]:
        """Get recent explicit feedback events for a user."""
        return self.db.query(UserFeedbackEvent).filter(
            UserFeedbackEvent.user_id == user_id
        ).order_by(UserFeedbackEvent.created_at.desc()).limit(limit).all()

    def log_chat_transcript(
        self,
        user_id: str,
        direction: str,
        message_text: str,
        channel: str = "whatsapp",
        message_sid: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> ChatTranscript:
        """Persist full inbound/outbound chat transcript messages."""
        user_memory = self.get_user_memory(user_id)
        if not user_memory:
            user_memory = UserMemory(user_id=user_id)
            self.db.add(user_memory)
            self.db.commit()

        transcript = ChatTranscript(
            user_id=user_id,
            direction=direction,
            channel=channel,
            message_text=message_text,
            message_sid=message_sid,
            metadata_json=json.dumps(metadata) if metadata else None,
        )
        self.db.add(transcript)
        self.db.commit()
        self.db.refresh(transcript)
        return transcript

    def get_recent_chat_transcripts(self, user_id: str, limit: int = 50) -> List[ChatTranscript]:
        """Get recent full transcript entries for a user."""
        return (
            self.db.query(ChatTranscript)
            .filter(ChatTranscript.user_id == user_id)
            .order_by(ChatTranscript.created_at.desc())
            .limit(limit)
            .all()
        )

    def log_recommendation_impressions(
        self,
        user_id: str,
        recommendations: List[Dict[str, Any]],
        query: str,
    ) -> int:
        """Log recommendation impressions for diversity and repetition control."""
        if not recommendations:
            return 0
        logged = 0
        for rank, recommendation in enumerate(recommendations, start=1):
            content = recommendation.get("content", {}) if isinstance(recommendation, dict) else {}
            content_id = content.get("id")
            if not content_id:
                continue
            context_payload = {
                "query": query,
                "rank": rank,
                "title": content.get("title"),
                "platform": content.get("platform"),
                "offers": [
                    {
                        "provider_name": offer.get("provider_name"),
                        "monetization_type": offer.get("monetization_type"),
                    }
                    for offer in (content.get("offers") or [])
                ],
            }
            event = UserFeedbackEvent(
                user_id=user_id,
                content_id=content_id,
                feedback_type="recommended",
                context=json.dumps(context_payload),
            )
            self.db.add(event)
            logged += 1
        self.db.commit()
        return logged

    def get_recent_recommendation_impressions(
        self,
        user_id: str,
        days: int = 30,
        limit: int = 500,
    ) -> List[UserFeedbackEvent]:
        """Get recent recommendation impressions for diversity scoring."""
        since = datetime.utcnow() - timedelta(days=max(1, int(days)))
        return (
            self.db.query(UserFeedbackEvent)
            .filter(
                UserFeedbackEvent.user_id == user_id,
                UserFeedbackEvent.feedback_type == "recommended",
                UserFeedbackEvent.created_at >= since,
            )
            .order_by(UserFeedbackEvent.created_at.desc())
            .limit(limit)
            .all()
        )