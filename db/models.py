"""SQLAlchemy models for the Movie Recommendation Agent."""

from sqlalchemy import Column, Integer, String, Text, Boolean, Float, DateTime, ForeignKey
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

Base = declarative_base()


class ContentItem(Base):
    """Content items table - stores movie/show/video catalog."""
    
    __tablename__ = "content_items"
    
    id = Column(Integer, primary_key=True, index=True)
    title = Column(String(255), nullable=False, index=True)
    tmdb_id = Column(Integer, nullable=True, unique=True, index=True)
    imdb_id = Column(String(20), nullable=True, index=True)
    release_year = Column(Integer, nullable=True, index=True)
    content_type = Column(String(50), nullable=False)  # movie, show, video
    seasons = Column(Integer, nullable=True)
    episodes = Column(Integer, nullable=True)
    brief = Column(Text, nullable=False)
    genre = Column(String(255), nullable=False, index=True)
    mood = Column(String(100), nullable=False)  # light, heavy, uplifting, etc.
    time_minutes = Column(Integer, nullable=False, index=True)
    intensity = Column(String(50), nullable=False)  # light, heavy
    platform = Column(String(255), nullable=False, index=True)
    india_available = Column(Boolean, default=True)
    language = Column(String(100), nullable=False, index=True)
    tags = Column(Text, nullable=True)  # JSON string of additional tags
    youtube_url = Column(String(512), nullable=True)
    poster_url = Column(String(512), nullable=True)
    backdrop_url = Column(String(512), nullable=True)
    avg_vote = Column(Float, nullable=True)
    vote_count = Column(Integer, nullable=True)
    content_origin = Column(String(50), nullable=False, default="seed")
    search_text = Column(Text, nullable=False, index=True)  # Full-text search field
    metadata_updated_at = Column(DateTime, default=func.now(), onupdate=func.now())
    created_at = Column(DateTime, default=func.now())
    
    # Relationships
    watchlist_items = relationship("UserWatchlistItem", back_populates="content_item")
    offers = relationship("ContentOffer", back_populates="content_item", cascade="all, delete-orphan")
    reviews = relationship("ContentReview", back_populates="content_item", cascade="all, delete-orphan")
    
    def __repr__(self):
        return f"<ContentItem(title='{self.title}', type='{self.content_type}')>"


class UserMemory(Base):
    """User memory table - stores persistent preferences."""
    
    __tablename__ = "user_memory"
    
    user_id = Column(String(255), primary_key=True, index=True)  # WhatsApp phone number
    liked_genres = Column(Text, nullable=True)  # JSON array of preferred genres
    disliked_genres = Column(Text, nullable=True)  # JSON array of avoided genres
    preferred_platforms = Column(Text, nullable=True)  # JSON array of preferred platforms
    preferred_languages = Column(Text, nullable=True)  # JSON array of preferred languages
    watch_patterns = Column(Text, nullable=True)  # JSON object of behavioral patterns
    created_at = Column(DateTime, default=func.now())
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now())
    
    # Relationships
    watchlist_items = relationship("UserWatchlistItem", back_populates="user")
    interactions = relationship("InteractionLog", back_populates="user")
    feedback_events = relationship("UserFeedbackEvent", back_populates="user")
    chat_transcripts = relationship("ChatTranscript", back_populates="user")
    
    def __repr__(self):
        return f"<UserMemory(user_id='{self.user_id}')>"


class UserWatchlistItem(Base):
    """User watchlist table - stores personal watchlist with metadata."""
    
    __tablename__ = "user_watchlist"
    
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(255), ForeignKey("user_memory.user_id"), nullable=False, index=True)
    content_id = Column(Integer, ForeignKey("content_items.id"), nullable=False, index=True)
    added_via = Column(String(50), nullable=False)  # "recommendation" or "user_request"
    date_added = Column(DateTime, default=func.now())
    watched_status = Column(Boolean, default=False)
    user_rating = Column(Integer, nullable=True)  # 1-5 scale
    notes = Column(Text, nullable=True)  # User's personal notes
    
    # Relationships
    user = relationship("UserMemory", back_populates="watchlist_items")
    content_item = relationship("ContentItem", back_populates="watchlist_items")
    
    def __repr__(self):
        return f"<UserWatchlistItem(user_id='{self.user_id}', content_id={self.content_id})>"


class InteractionLog(Base):
    """Interaction log table - tracks user queries and responses."""
    
    __tablename__ = "interaction_log"
    
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(255), ForeignKey("user_memory.user_id"), nullable=False, index=True)
    query = Column(Text, nullable=False)
    response_summary = Column(Text, nullable=True)
    accepted_title = Column(String(255), nullable=True)  # If user accepted a recommendation
    intent_type = Column(String(50), nullable=True)  # recommendation, watchlist_add, etc.
    created_at = Column(DateTime, default=func.now())
    
    # Relationships
    user = relationship("UserMemory", back_populates="interactions")
    
    def __repr__(self):
        return f"<InteractionLog(user_id='{self.user_id}', created_at='{self.created_at}')>"


class ChatTranscript(Base):
    """Full chat transcript table for inbound/outbound message debugging."""
    
    __tablename__ = "chat_transcripts"
    
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(255), ForeignKey("user_memory.user_id"), nullable=False, index=True)
    direction = Column(String(10), nullable=False, index=True)  # inbound | outbound
    channel = Column(String(50), nullable=False, default="whatsapp", index=True)
    message_text = Column(Text, nullable=False)
    message_sid = Column(String(255), nullable=True, index=True)
    metadata_json = Column(Text, nullable=True)  # JSON payload for debug fields
    created_at = Column(DateTime, default=func.now(), index=True)
    
    # Relationships
    user = relationship("UserMemory", back_populates="chat_transcripts")
    
    def __repr__(self):
        return f"<ChatTranscript(user_id='{self.user_id}', direction='{self.direction}')>"


class UserFeedbackEvent(Base):
    """Explicit user feedback signals for long-term reranking."""
    
    __tablename__ = "user_feedback_events"
    
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(255), ForeignKey("user_memory.user_id"), nullable=False, index=True)
    content_id = Column(Integer, ForeignKey("content_items.id"), nullable=True, index=True)
    feedback_type = Column(String(50), nullable=False, index=True)  # accepted, ignored, skipped, watched, rated
    feedback_value = Column(Float, nullable=True)  # e.g., rating score
    context = Column(Text, nullable=True)  # optional JSON metadata
    created_at = Column(DateTime, default=func.now())

    # Relationships
    user = relationship("UserMemory", back_populates="feedback_events")
    content_item = relationship("ContentItem")

    def __repr__(self):
        return f"<UserFeedbackEvent(user_id='{self.user_id}', feedback_type='{self.feedback_type}')>"


class ContentOffer(Base):
    """Country-specific content offer availability and deep links."""
    
    __tablename__ = "content_offers"
    
    id = Column(Integer, primary_key=True, index=True)
    content_id = Column(Integer, ForeignKey("content_items.id"), nullable=False, index=True)
    country_code = Column(String(2), nullable=False, index=True)  # ISO 3166-1 alpha-2
    provider_name = Column(String(100), nullable=False, index=True)
    provider_id = Column(String(50), nullable=True, index=True)
    monetization_type = Column(String(20), nullable=False, index=True)  # flatrate, rent, buy, free, ads
    quality = Column(String(20), nullable=True)
    price = Column(Float, nullable=True)
    currency = Column(String(10), nullable=True)
    offer_url = Column(String(1024), nullable=True)
    source = Column(String(50), nullable=False, default="tmdb")
    confidence = Column(Float, nullable=True)
    is_active = Column(Boolean, default=True, nullable=False)
    last_verified_at = Column(DateTime, default=func.now(), onupdate=func.now())
    created_at = Column(DateTime, default=func.now())
    
    # Relationships
    content_item = relationship("ContentItem", back_populates="offers")
    
    def __repr__(self):
        return (
            f"<ContentOffer(content_id={self.content_id}, provider='{self.provider_name}', "
            f"country='{self.country_code}', type='{self.monetization_type}')>"
        )


class ContentReview(Base):
    """Normalized review snippets and sentiment metadata per title."""
    
    __tablename__ = "content_reviews"
    
    id = Column(Integer, primary_key=True, index=True)
    content_id = Column(Integer, ForeignKey("content_items.id"), nullable=False, index=True)
    source = Column(String(50), nullable=False, index=True)  # imdb, tmdb, web_fallback
    author = Column(String(255), nullable=True)
    review_url = Column(String(1024), nullable=True)
    external_review_id = Column(String(255), nullable=True, index=True)
    rating = Column(Float, nullable=True)
    summary = Column(Text, nullable=False)
    sentiment_label = Column(String(20), nullable=True)  # positive, neutral, negative
    sentiment_score = Column(Float, nullable=True)
    created_at = Column(DateTime, default=func.now())
    
    # Relationships
    content_item = relationship("ContentItem", back_populates="reviews")
    
    def __repr__(self):
        return f"<ContentReview(content_id={self.content_id}, source='{self.source}')>"