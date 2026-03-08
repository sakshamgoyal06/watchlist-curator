from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from db.models import Base, ContentItem, ContentOffer, ContentReview
from services.catalog_sync_service import CatalogSyncService


def test_catalog_sync_service_persists_metadata_offers_and_reviews():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    SessionFactory = sessionmaker(bind=engine)

    service = CatalogSyncService(session_factory=SessionFactory)

    class _MetadataProvider:
        def search_title(self, title, year=None, content_type=None):
            return {
                "title": "Inception",
                "tmdb_id": 27205,
                "imdb_id": "tt1375666",
                "release_year": 2010,
                "content_type": "movie",
                "brief": "A mind-bending thriller.",
                "genre": "Sci-Fi",
                "mood": "intense",
                "time_minutes": 148,
                "intensity": "heavy",
                "platform": "Unknown",
                "india_available": True,
                "language": "EN",
                "search_text": "inception thriller",
                "content_origin": "tmdb",
            }

    class _AvailabilityProvider:
        def get_offers(self, tmdb_id, imdb_id, country_code="IN", content_type="movie"):
            return [
                {
                    "country_code": "IN",
                    "provider_name": "Netflix",
                    "provider_id": "8",
                    "monetization_type": "flatrate",
                    "offer_url": "https://www.netflix.com/title/70131314",
                    "source": "tmdb",
                    "confidence": 0.95,
                },
                {
                    "country_code": "IN",
                    "provider_name": "Apple TV",
                    "provider_id": "2",
                    "monetization_type": "rent",
                    "offer_url": "https://tv.apple.com/movie/test",
                    "source": "tmdb",
                    "confidence": 0.9,
                },
            ]

    class _RatingsProvider:
        def get_ratings(self, imdb_id, title, year=None):
            return {
                "imdb_id": "tt1375666",
                "avg_vote": 8.8,
                "vote_count": 2500000,
                "reviews": [
                    {
                        "source": "omdb",
                        "author": "Internet Movie Database",
                        "external_review_id": "imdb:tt1375666",
                        "summary": "IMDb score: 8.8/10",
                        "sentiment_label": "positive",
                    }
                ],
            }

    service.metadata_provider = _MetadataProvider()
    service.availability_provider = _AvailabilityProvider()
    service.ratings_provider = _RatingsProvider()

    result = service.sync_title("Inception", country_code="IN")
    assert result is not None
    assert result["offers_synced"] == 2
    assert result["has_ratings"] is True

    session = SessionFactory()
    try:
        items = session.query(ContentItem).all()
        offers = session.query(ContentOffer).all()
        reviews = session.query(ContentReview).all()
        assert len(items) == 1
        assert items[0].title == "Inception"
        assert items[0].avg_vote == 8.8
        assert len(offers) == 2
        assert {offer.monetization_type for offer in offers} == {"flatrate", "rent"}
        assert len(reviews) == 1
        assert reviews[0].source == "omdb"
    finally:
        session.close()
