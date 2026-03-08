"""Database seeding script for initial content."""

import pandas as pd
import logging
import asyncio
from pathlib import Path
from sqlalchemy.orm import Session

from db.sqlite import SessionLocal, sync_engine
from db.models import Base, ContentItem
from utils.language_normalization import normalize_language_display

logger = logging.getLogger(__name__)


def seed_content_items():
    """Seed the database with initial content items from CSV."""
    
    # Read CSV file
    csv_path = Path(__file__).parent.parent / "data" / "content_seed.csv"
    
    if not csv_path.exists():
        logger.error(f"Seed data file not found: {csv_path}")
        return False
    
    try:
        df = pd.read_csv(csv_path)
        logger.info(f"Loading {len(df)} content items from CSV...")
        
        db = SessionLocal()
        try:
            # Clear existing content items (optional - for fresh start)
            db.query(ContentItem).delete()
            db.commit()
            
            # Insert new content items
            for _, row in df.iterrows():
                content_item = ContentItem(
                    title=row['title'],
                    tmdb_id=int(row['tmdb_id']) if 'tmdb_id' in df.columns and pd.notna(row.get('tmdb_id')) else None,
                    imdb_id=row['imdb_id'] if 'imdb_id' in df.columns and pd.notna(row.get('imdb_id')) else None,
                    release_year=int(row['release_year']) if 'release_year' in df.columns and pd.notna(row.get('release_year')) else None,
                    content_type=row['content_type'],
                    seasons=row['seasons'] if pd.notna(row['seasons']) else None,
                    episodes=row['episodes'] if pd.notna(row['episodes']) else None,
                    brief=row['brief'],
                    genre=row['genre'],
                    mood=row['mood'],
                    time_minutes=int(row['time_minutes']),
                    intensity=row['intensity'],
                    platform=row['platform'],
                    india_available=bool(row['india_available']),
                    language=normalize_language_display(row['language']),
                    tags=row['tags'] if pd.notna(row['tags']) else None,
                    youtube_url=row['youtube_url'] if pd.notna(row['youtube_url']) else None,
                    poster_url=row['poster_url'] if 'poster_url' in df.columns and pd.notna(row.get('poster_url')) else None,
                    backdrop_url=row['backdrop_url'] if 'backdrop_url' in df.columns and pd.notna(row.get('backdrop_url')) else None,
                    avg_vote=float(row['avg_vote']) if 'avg_vote' in df.columns and pd.notna(row.get('avg_vote')) else None,
                    vote_count=int(row['vote_count']) if 'vote_count' in df.columns and pd.notna(row.get('vote_count')) else None,
                    content_origin=row['content_origin'] if 'content_origin' in df.columns and pd.notna(row.get('content_origin')) else "seed",
                    search_text=row['search_text']
                )
                db.add(content_item)
            
            db.commit()
            logger.info(f"Successfully seeded {len(df)} content items")
            return True
            
        finally:
            db.close()
            
    except Exception as e:
        logger.error(f"Error seeding database: {e}")
        return False


async def seed_database():
    """Main seeding function."""
    logger.info("Starting database seeding...")
    
    try:
        # Create tables if they don't exist
        Base.metadata.create_all(bind=sync_engine)
        logger.info("Database tables created/verified")
        
        # Seed content items
        success = seed_content_items()
        
        if success:
            logger.info("Database seeding completed successfully!")
        else:
            logger.error("Database seeding failed!")
            
        return success
        
    except Exception as e:
        logger.error(f"Database seeding error: {e}")
        return False


def main():
    """Main function for running seeding script directly."""
    logging.basicConfig(level=logging.INFO)
    
    # Run seeding
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    
    try:
        success = loop.run_until_complete(seed_database())
        if success:
            print("✅ Database seeding completed successfully!")
        else:
            print("❌ Database seeding failed!")
            exit(1)
    finally:
        loop.close()


if __name__ == "__main__":
    main()