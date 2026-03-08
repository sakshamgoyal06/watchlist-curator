"""Configuration management for the Movie Recommendation Agent."""

import os
from typing import Optional
from pydantic_settings import BaseSettings
from pydantic import Field


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""
    
    # API Keys
    openai_api_key: str = Field(default="", env="OPENAI_API_KEY")
    twilio_account_sid: str = Field(default="", env="TWILIO_ACCOUNT_SID")
    twilio_auth_token: str = Field(default="", env="TWILIO_AUTH_TOKEN")
    twilio_phone_number: str = Field(default="", env="TWILIO_PHONE_NUMBER")
    
    # Database
    database_url: str = Field(default="sqlite:///./movie_bot.db", env="DATABASE_URL")
    
    # Application settings
    app_name: str = Field(default="Movie Recommendation Agent", env="APP_NAME")
    debug: bool = Field(default=False, env="DEBUG")
    
    # OpenAI settings
    openai_model: str = Field(default="gpt-3.5-turbo", env="OPENAI_MODEL")
    openai_temperature: float = Field(default=0.7, env="OPENAI_TEMPERATURE")
    max_tokens: int = Field(default=1000, env="MAX_TOKENS")
    
    # Agent settings
    max_candidates: int = Field(default=50, env="MAX_CANDIDATES")
    recommendation_count: int = Field(default=3, env="RECOMMENDATION_COUNT")
    default_country_code: str = Field(default="IN", env="DEFAULT_COUNTRY_CODE")
    default_locale: str = Field(default="en-IN", env="DEFAULT_LOCALE")
    preferred_monetization: str = Field(default="flatrate", env="PREFERRED_MONETIZATION")
    diversity_history_days: int = Field(default=30, env="DIVERSITY_HISTORY_DAYS")
    diversity_half_life_hours: int = Field(default=36, env="DIVERSITY_HALF_LIFE_HOURS")
    diversity_penalty_weight: float = Field(default=0.9, env="DIVERSITY_PENALTY_WEIGHT")
    diversity_max_penalty: float = Field(default=3.0, env="DIVERSITY_MAX_PENALTY")
    watchlist_boost_weight: float = Field(default=0.6, env="WATCHLIST_BOOST_WEIGHT")
    subscription_boost_weight: float = Field(default=0.35, env="SUBSCRIPTION_BOOST_WEIGHT")
    recommendation_min_pool_size: int = Field(default=15, env="RECOMMENDATION_MIN_POOL_SIZE")
    recommendation_shortlist_size: int = Field(default=24, env="RECOMMENDATION_SHORTLIST_SIZE")
    recommendation_exploration_ratio: float = Field(default=0.35, env="RECOMMENDATION_EXPLORATION_RATIO")

    # External provider integrations
    tmdb_api_key: Optional[str] = Field(default=None, env="TMDB_API_KEY")
    tmdb_base_url: str = Field(default="https://api.themoviedb.org/3", env="TMDB_BASE_URL")
    justwatch_partner_token: Optional[str] = Field(default=None, env="JUSTWATCH_PARTNER_TOKEN")
    omdb_api_key: Optional[str] = Field(default=None, env="OMDB_API_KEY")
    youtube_api_key: Optional[str] = Field(default=None, env="YOUTUBE_API_KEY")

    # Bulk catalog ingestion settings
    tmdb_exports_base_url: str = Field(default="http://files.tmdb.org/p/exports", env="TMDB_EXPORTS_BASE_URL")
    bulk_ingest_target_titles: int = Field(default=500000, env="BULK_INGEST_TARGET_TITLES")
    bulk_ingest_batch_size: int = Field(default=1000, env="BULK_INGEST_BATCH_SIZE")
    bulk_ingest_max_days_back: int = Field(default=7, env="BULK_INGEST_MAX_DAYS_BACK")
    bulk_ingest_checkpoint_file: str = Field(default="./data/bulk_ingest_checkpoint.json", env="BULK_INGEST_CHECKPOINT_FILE")
    bulk_omdb_daily_limit: int = Field(default=1000, env="BULK_OMDB_DAILY_LIMIT")
    metadata_enrich_checkpoint_file: str = Field(default="./data/metadata_enrich_checkpoint.json", env="METADATA_ENRICH_CHECKPOINT_FILE")
    metadata_enrich_batch_size: int = Field(default=500, env="METADATA_ENRICH_BATCH_SIZE")
    metadata_enrich_delay_seconds: float = Field(default=0.04, env="METADATA_ENRICH_DELAY_SECONDS")
    metadata_enrich_workers: int = Field(default=12, env="METADATA_ENRICH_WORKERS")
    metadata_enrich_request_timeout_seconds: int = Field(default=12, env="METADATA_ENRICH_REQUEST_TIMEOUT_SECONDS")
    metadata_enrich_retries: int = Field(default=2, env="METADATA_ENRICH_RETRIES")
    metadata_enrich_priority_languages: str = Field(
        default="English,Hindi,Tamil,Telugu",
        env="METADATA_ENRICH_PRIORITY_LANGUAGES",
    )
    metadata_enrich_priority_platforms: str = Field(
        default="Netflix,Amazon Prime Video,JioHotstar,YouTube,Apple TV",
        env="METADATA_ENRICH_PRIORITY_PLATFORMS",
    )
    
    # Twilio webhook settings
    webhook_url: Optional[str] = Field(default=None, env="WEBHOOK_URL")
    
    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


# Global settings instance
settings = Settings()


def get_settings() -> Settings:
    """Get application settings."""
    return settings