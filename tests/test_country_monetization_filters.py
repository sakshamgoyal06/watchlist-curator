from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from db.models import Base, ContentItem, ContentOffer
from db.sqlite import DatabaseOperations


def _build_db_ops():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    return DatabaseOperations(session), session


def test_subscription_only_filter_uses_flatrate():
    db_ops, session = _build_db_ops()
    item = ContentItem(
        title="Sample Movie",
        content_type="movie",
        brief="Sample",
        genre="Drama",
        mood="neutral",
        time_minutes=100,
        intensity="light",
        platform="Unknown",
        language="English",
        search_text="sample movie",
    )
    session.add(item)
    session.commit()
    session.refresh(item)

    session.add(
        ContentOffer(
            content_id=item.id,
            country_code="IN",
            provider_name="Netflix",
            monetization_type="flatrate",
            offer_url="https://netflix.com/title/1",
            source="tmdb",
        )
    )
    session.add(
        ContentOffer(
            content_id=item.id,
            country_code="IN",
            provider_name="Apple TV",
            monetization_type="rent",
            offer_url="https://tv.apple.com/movie/1",
            source="tmdb",
        )
    )
    session.commit()

    results = db_ops.get_content_items(country_code="IN", subscription_only=True, limit=10)
    assert len(results) == 1
    assert results[0].title == "Sample Movie"


def test_monetization_filter_supports_rent_buy():
    db_ops, session = _build_db_ops()
    sub_only = ContentItem(
        title="Sub Only",
        content_type="movie",
        brief="Sub",
        genre="Drama",
        mood="neutral",
        time_minutes=90,
        intensity="light",
        platform="Unknown",
        language="English",
        search_text="sub only",
    )
    rent_only = ContentItem(
        title="Rent Only",
        content_type="movie",
        brief="Rent",
        genre="Action",
        mood="neutral",
        time_minutes=95,
        intensity="light",
        platform="Unknown",
        language="English",
        search_text="rent only",
    )
    session.add_all([sub_only, rent_only])
    session.commit()
    session.refresh(sub_only)
    session.refresh(rent_only)

    session.add(
        ContentOffer(
            content_id=sub_only.id,
            country_code="IN",
            provider_name="Netflix",
            monetization_type="flatrate",
            offer_url="https://netflix.com/title/2",
            source="tmdb",
        )
    )
    session.add(
        ContentOffer(
            content_id=rent_only.id,
            country_code="IN",
            provider_name="Amazon",
            monetization_type="rent",
            offer_url="https://amazon.in/title/2",
            source="tmdb",
        )
    )
    session.commit()

    rent_results = db_ops.get_content_items(country_code="IN", monetization_types=["rent"], limit=10)
    assert len(rent_results) == 1
    assert rent_results[0].title == "Rent Only"
