"""Retrieval Agent - Queries database for matching content candidates."""

import logging
from typing import List, Optional
from types import SimpleNamespace
from sqlalchemy.orm import Session

from graph.state import AgentState
from db.sqlite import DatabaseOperations
from db.models import ContentItem
from app.config import get_settings
from agents.discovery_fallback_agent import DiscoveryFallbackAgent

logger = logging.getLogger(__name__)
settings = get_settings()


class RetrievalAgent:
    """Agent responsible for retrieving content candidates from the database."""
    
    def __init__(self):
        self.max_candidates = settings.max_candidates
        self.discovery_fallback_agent = DiscoveryFallbackAgent()
    
    async def process(self, state: AgentState) -> AgentState:
        """Retrieve content candidates based on user constraints."""
        
        try:
            state.add_step("RetrievalAgent", "Starting content search")
            
            if not state.database_session:
                state.set_error("Database session not available")
                return state
            
            db_ops = DatabaseOperations(state.database_session)
            
            # Retrieve candidates based on constraints
            candidates = self._retrieve_candidates(db_ops, state.constraints)

            # If language is too restrictive for sparse metadata, relax once before generic fallback.
            if not candidates and state.constraints.get("language"):
                relaxed_constraints = dict(state.constraints)
                relaxed_constraints.pop("language", None)
                candidates = self._retrieve_candidates(db_ops, relaxed_constraints)
                if candidates:
                    state.language_fallback_used = True
            
            if not candidates:
                # Try broader search if no results
                candidates = self._retrieve_fallback_candidates(db_ops, state.constraints)

            # If no subscription matches, transparently relax to rent/buy.
            monetization_pref = str(state.constraints.get("monetization_preference") or settings.preferred_monetization).lower()
            if not candidates and monetization_pref == "flatrate":
                state.rental_fallback_used = True
                rental_constraints = dict(state.constraints)
                rental_constraints["monetization_preference"] = "any"
                candidates = self._retrieve_candidates(db_ops, rental_constraints)
                if not candidates:
                    candidates = db_ops.get_content_items(
                        monetization_types=["rent", "buy"],
                        subscription_only=False,
                        limit=self.max_candidates,
                    )
                    for candidate in candidates:
                        candidate.resolved_offers = db_ops.get_content_offers(
                            candidate.id,
                            monetization_types=["rent", "buy"],
                        )

            if not candidates:
                fallback_links = self.discovery_fallback_agent.search_links(
                    title=state.message,
                    max_results=self.max_candidates,
                )
                candidates = []
                synthetic_id = -1
                for link in fallback_links:
                    candidates.append(
                        SimpleNamespace(
                            id=synthetic_id,
                            title=f"{state.message.title()} (web result)",
                            content_type=state.constraints.get("content_type") or "movie",
                            tmdb_id=None,
                            imdb_id=None,
                            release_year=None,
                            seasons=None,
                            episodes=None,
                            brief="Availability discovered from trusted web source fallback.",
                            genre="Unknown",
                            mood="neutral",
                            time_minutes=0,
                            intensity="light",
                            platform=link.get("provider_name", "Unknown"),
                            language="Unknown",
                            tags="web_fallback",
                            poster_url=None,
                            avg_vote=None,
                            vote_count=None,
                            resolved_offers=[link],
                        )
                    )
                    synthetic_id -= 1
                if candidates:
                    state.add_step("RetrievalAgent", "Used web fallback discovery links")
            
            state.availability_country_code = "GLOBAL"
            for candidate in candidates:
                if not hasattr(candidate, "resolved_offers"):
                    candidate.resolved_offers = db_ops.get_content_offers(
                        candidate.id,
                    )
            state.candidate_items = candidates
            
            logger.info(f"Retrieved {len(candidates)} candidates")
            state.add_step("RetrievalAgent", f"Found {len(candidates)} candidates")
            
            return state
            
        except Exception as e:
            logger.error(f"Error in RetrievalAgent: {e}")
            state.set_error(f"Failed to search for content: {str(e)}")
            return state
    
    def _retrieve_candidates(self, db_ops: DatabaseOperations, constraints: dict) -> List[ContentItem]:
        """Retrieve candidates based on specific constraints."""
        
        try:
            # Extract search parameters
            content_type = constraints.get('content_type')
            genre = constraints.get('genre')
            mood = constraints.get('mood')
            max_time = constraints.get('time_max')
            platforms = constraints.get('platforms')
            language = constraints.get('language')
            intensity = constraints.get('intensity')
            monetization_pref = str(constraints.get("monetization_preference") or settings.preferred_monetization).lower()
            subscription_only = monetization_pref == "flatrate"
            monetization_types = None if monetization_pref == "any" else [monetization_pref]
            
            # Convert genre list to string for database search
            genre_str = None
            if genre:
                if isinstance(genre, list):
                    # Use the first genre for primary search
                    genre_str = genre[0] if genre else None
                else:
                    genre_str = genre
            
            # Convert platform list to string
            platform_str = None
            if platforms:
                if isinstance(platforms, list):
                    platform_str = platforms[0] if platforms else None
                else:
                    platform_str = platforms
            
            # Convert language list to string
            language_str = None
            if language:
                if isinstance(language, list):
                    language_str = language[0] if language else None
                else:
                    language_str = language
            
            # Perform database query
            candidates = db_ops.get_content_items(
                genre=genre_str,
                mood=mood,
                max_time=max_time,
                platform=platform_str,
                language=language_str,
                content_type=content_type,
                monetization_types=monetization_types,
                subscription_only=subscription_only,
                limit=self.max_candidates
            )
            
            # If we have multiple genres, filter further
            if genre and isinstance(genre, list) and len(genre) > 1:
                candidates = self._filter_by_multiple_genres(candidates, genre)
            
            # If we have multiple platforms, include content from any of them
            if platforms and isinstance(platforms, list) and len(platforms) > 1:
                candidates.extend(
                    self._get_candidates_from_other_platforms(
                        db_ops, constraints, platforms, candidates
                    )
                )
            
            # Remove duplicates
            seen_ids = set()
            unique_candidates = []
            for candidate in candidates:
                if candidate.id not in seen_ids:
                    seen_ids.add(candidate.id)
                    candidate.resolved_offers = db_ops.get_content_offers(
                        candidate.id,
                        monetization_types=None if monetization_pref == "any" else monetization_types,
                    )
                    unique_candidates.append(candidate)
            
            return unique_candidates[:self.max_candidates]
            
        except Exception as e:
            logger.error(f"Error retrieving candidates: {e}")
            return []
    
    def _retrieve_fallback_candidates(self, db_ops: DatabaseOperations, constraints: dict) -> List[ContentItem]:
        """Retrieve fallback candidates with relaxed constraints."""
        
        try:
            logger.info("Using fallback candidate retrieval")
            
            # Try with just content type
            content_type = constraints.get('content_type')
            monetization_pref = str(constraints.get("monetization_preference") or settings.preferred_monetization).lower()
            subscription_only = monetization_pref == "flatrate"
            monetization_types = None if monetization_pref == "any" else [monetization_pref]
            if content_type:
                candidates = db_ops.get_content_items(
                    content_type=content_type,
                    monetization_types=monetization_types,
                    subscription_only=subscription_only,
                    limit=self.max_candidates
                )
                if candidates:
                    return candidates
            
            # Try with just genre
            genre = constraints.get('genre')
            if genre:
                genre_str = genre[0] if isinstance(genre, list) else genre
                candidates = db_ops.get_content_items(
                    genre=genre_str,
                    monetization_types=monetization_types,
                    subscription_only=subscription_only,
                    limit=self.max_candidates
                )
                if candidates:
                    return candidates
            
            # Try with just platform
            platforms = constraints.get('platforms')
            if platforms:
                platform_str = platforms[0] if isinstance(platforms, list) else platforms
                candidates = db_ops.get_content_items(
                    platform=platform_str,
                    monetization_types=monetization_types,
                    subscription_only=subscription_only,
                    limit=self.max_candidates
                )
                if candidates:
                    return candidates
            
            # Last resort - get any content
            return db_ops.get_content_items(
                monetization_types=monetization_types,
                subscription_only=subscription_only,
                limit=self.max_candidates,
            )
            
        except Exception as e:
            logger.error(f"Error in fallback retrieval: {e}")
            return []
    
    def _filter_by_multiple_genres(self, candidates: List[ContentItem], genres: List[str]) -> List[ContentItem]:
        """Filter candidates that match multiple genres."""
        
        filtered = []
        for candidate in candidates:
            candidate_genres = candidate.genre.lower()
            # Check if candidate matches any of the requested genres
            for genre in genres:
                if genre.lower() in candidate_genres:
                    filtered.append(candidate)
                    break
        
        return filtered
    
    def _get_candidates_from_other_platforms(
        self, 
        db_ops: DatabaseOperations, 
        constraints: dict, 
        platforms: List[str], 
        existing_candidates: List[ContentItem]
    ) -> List[ContentItem]:
        """Get additional candidates from other specified platforms."""
        
        additional_candidates = []
        existing_ids = {candidate.id for candidate in existing_candidates}
        
        for platform in platforms[1:]:  # Skip first platform as it's already searched
            try:
                platform_candidates = db_ops.get_content_items(
                    platform=platform,
                    content_type=constraints.get('content_type'),
                    genre=constraints.get('genre', [None])[0] if constraints.get('genre') else None,
                    monetization_types=[
                        str(constraints.get("monetization_preference") or settings.preferred_monetization).lower()
                    ] if str(constraints.get("monetization_preference") or settings.preferred_monetization).lower() != "any" else None,
                    subscription_only=str(constraints.get("monetization_preference") or settings.preferred_monetization).lower() == "flatrate",
                    limit=5  # Fewer from each additional platform
                )
                
                # Add non-duplicate candidates
                for candidate in platform_candidates:
                    if candidate.id not in existing_ids:
                        additional_candidates.append(candidate)
                        existing_ids.add(candidate.id)
                
            except Exception as e:
                logger.error(f"Error retrieving from platform {platform}: {e}")
        
        return additional_candidates
    
    async def search_by_title(self, state: AgentState, title: str) -> Optional[ContentItem]:
        """Search for a specific content item by title."""
        
        try:
            if not state.database_session:
                return None
            
            db_ops = DatabaseOperations(state.database_session)
            
            # Search for the title
            content = db_ops.search_content_by_title(title)
            
            if content:
                state.add_step("RetrievalAgent", f"Found content by title: {content.title}")
                return content
            else:
                state.add_step("RetrievalAgent", f"No content found for title: {title}")
                return None
                
        except Exception as e:
            logger.error(f"Error searching by title: {e}")
            return None