"""Memory Agent - Manages persistent user preferences and learning."""

import logging
from typing import Dict, Any, List, Optional
import json
from datetime import datetime, timedelta

from graph.state import AgentState
from db.sqlite import DatabaseOperations
from services.openai_service import get_openai_service

logger = logging.getLogger(__name__)


class MemoryAgent:
    """Agent responsible for managing user memory and preferences."""
    
    def __init__(self):
        self.openai_service = get_openai_service()
    
    async def process(self, state: AgentState) -> AgentState:
        """Update user memory based on the interaction."""
        
        try:
            state.add_step("MemoryAgent", "Updating user preferences")
            
            if not state.database_session:
                logger.warning("No database session available for memory update")
                return state
            
            db_ops = DatabaseOperations(state.database_session)
            
            # Load existing user memory
            if not state.user_memory:
                state.user_memory = db_ops.get_user_memory(state.user_id)
            
            # Log the current interaction
            await self._log_interaction(state, db_ops)
            
            # Update preferences based on the interaction
            await self._update_preferences(state, db_ops)
            
            state.add_step("MemoryAgent", "Memory updated successfully")
            
            return state
            
        except Exception as e:
            logger.error(f"Error in MemoryAgent: {e}")
            # Don't fail the entire flow if memory update fails
            state.add_step("MemoryAgent", f"Memory update failed: {str(e)}")
            return state
    
    async def _log_interaction(self, state: AgentState, db_ops: DatabaseOperations):
        """Log the current interaction for future analysis."""
        
        try:
            # Determine accepted title if any
            accepted_title = None
            if state.intent == "watchlist_add" and state.watchlist_target:
                accepted_title = state.watchlist_target
            
            # Create summary of response
            response_summary = None
            if state.recommendations:
                titles = [rec['content']['title'] for rec in state.recommendations]
                response_summary = f"Recommended: {', '.join(titles)}"
            elif state.watchlist_operation:
                response_summary = f"Watchlist {state.watchlist_operation}"
            
            # Log the interaction
            db_ops.log_interaction(
                user_id=state.user_id,
                query=state.message,
                response_summary=response_summary,
                accepted_title=accepted_title,
                intent_type=state.intent
            )

            if state.intent == "watchlist_add" and state.watchlist_target:
                target = state.watchlist_target.lower().strip()
                matched_content_id = None
                event_context: Dict[str, Any] = {"source": "watchlist_add", "query": state.message}
                for rec in state.recommendations or []:
                    content = rec.get("content", {})
                    title = str(content.get("title", "")).lower().strip()
                    if title == target:
                        matched_content_id = content.get("id")
                        event_context["platform"] = content.get("platform")
                        offers = content.get("offers") or []
                        event_context["monetization"] = [offer.get("monetization_type") for offer in offers if offer.get("monetization_type")]
                        break
                db_ops.log_feedback_event(
                    user_id=state.user_id,
                    feedback_type="accepted",
                    content_id=matched_content_id,
                    context=json.dumps(event_context),
                )
            
            logger.info(f"Logged interaction for user {state.user_id}")
            
        except Exception as e:
            logger.error(f"Error logging interaction: {e}")
    
    async def _update_preferences(self, state: AgentState, db_ops: DatabaseOperations):
        """Update user preferences based on the interaction."""
        
        try:
            # Get recent interactions for pattern analysis
            recent_interactions = db_ops.get_user_interactions(state.user_id, limit=10)
            recent_feedback = db_ops.get_user_feedback_events(state.user_id, limit=50)
            
            if len(recent_interactions) < 2:
                # Not enough data for meaningful preference extraction
                logger.info("Not enough interactions for preference analysis")
                return
            
            # Prepare interaction data for analysis
            interaction_texts = []
            for interaction in recent_interactions:
                text = f"Query: {interaction.query}"
                if interaction.response_summary:
                    text += f" | Response: {interaction.response_summary}"
                if interaction.accepted_title:
                    text += f" | Accepted: {interaction.accepted_title}"
                interaction_texts.append(text)
            for event in recent_feedback:
                interaction_texts.append(
                    f"Feedback: {event.feedback_type} | content_id={event.content_id} | value={event.feedback_value}"
                )
            
            # Get current preferences
            current_prefs = self._get_current_preferences(state.user_memory)
            
            # Extract preferences using LLM
            updated_prefs = await self.openai_service.extract_preferences(
                user_interactions=interaction_texts,
                current_preferences=current_prefs
            )
            
            if updated_prefs and not updated_prefs.get('error'):
                feedback_prefs = self._derive_feedback_preferences(recent_feedback, state)
                if feedback_prefs:
                    for key, value in feedback_prefs.items():
                        if key not in updated_prefs or not updated_prefs.get(key):
                            updated_prefs[key] = value
                # Update user memory in database
                await self._save_preferences(state, db_ops, updated_prefs)
            
        except Exception as e:
            logger.error(f"Error updating preferences: {e}")
    
    def _get_current_preferences(self, user_memory) -> Dict[str, Any]:
        """Get current user preferences from memory."""
        
        if not user_memory:
            return {}
        
        current_prefs = {}
        
        try:
            if user_memory.liked_genres:
                current_prefs['liked_genres'] = json.loads(user_memory.liked_genres)
            if user_memory.disliked_genres:
                current_prefs['disliked_genres'] = json.loads(user_memory.disliked_genres)
            if user_memory.preferred_platforms:
                current_prefs['preferred_platforms'] = json.loads(user_memory.preferred_platforms)
            if user_memory.preferred_languages:
                current_prefs['preferred_languages'] = json.loads(user_memory.preferred_languages)
            if user_memory.watch_patterns:
                current_prefs['watch_patterns'] = json.loads(user_memory.watch_patterns)
        except json.JSONDecodeError as e:
            logger.warning(f"Error parsing existing preferences: {e}")
        
        return current_prefs
    
    async def _save_preferences(self, state: AgentState, db_ops: DatabaseOperations, preferences: Dict[str, Any]):
        """Save updated preferences to database."""
        
        try:
            # Prepare data for storage
            updates = {}
            
            if preferences.get('liked_genres'):
                updates['liked_genres'] = json.dumps(preferences['liked_genres'])
            
            if preferences.get('disliked_genres'):
                updates['disliked_genres'] = json.dumps(preferences['disliked_genres'])
            
            if preferences.get('preferred_platforms'):
                updates['preferred_platforms'] = json.dumps(preferences['preferred_platforms'])
            
            if preferences.get('preferred_languages'):
                updates['preferred_languages'] = json.dumps(preferences['preferred_languages'])
            
            if preferences.get('watch_patterns'):
                updates['watch_patterns'] = json.dumps(preferences['watch_patterns'])
            
            # Update user memory
            state.user_memory = db_ops.create_or_update_user_memory(
                user_id=state.user_id,
                **updates
            )
            
            logger.info(f"Updated preferences for user {state.user_id}")
            
        except Exception as e:
            logger.error(f"Error saving preferences: {e}")

    def _derive_feedback_preferences(self, feedback_events: List[Any], state: AgentState) -> Dict[str, Any]:
        """Create lightweight preference vectors from explicit feedback events."""
        if not feedback_events:
            return {}

        accepted_count = 0
        rated_values: List[float] = []
        for event in feedback_events:
            if event.feedback_type == "accepted":
                accepted_count += 1
            if event.feedback_type == "rated" and event.feedback_value is not None:
                rated_values.append(float(event.feedback_value))

        watch_patterns = dict(state.user_preferences.get("watch_patterns", {}))
        watch_patterns["accepted_recommendations"] = accepted_count
        platform_counts: Dict[str, int] = {}
        monetization_counts: Dict[str, int] = {}

        for event in feedback_events:
            if not event.context:
                continue
            try:
                payload = json.loads(event.context)
            except json.JSONDecodeError:
                continue
            platform = payload.get("platform")
            if platform:
                platform_counts[platform] = platform_counts.get(platform, 0) + 1
            monetizations = payload.get("monetization") or []
            if isinstance(monetizations, list):
                for mon in monetizations:
                    if mon:
                        monetization_counts[str(mon)] = monetization_counts.get(str(mon), 0) + 1

        if platform_counts:
            watch_patterns["platform_affinity"] = platform_counts
        if monetization_counts:
            watch_patterns["monetization_tolerance"] = monetization_counts
        if rated_values:
            watch_patterns["avg_explicit_rating"] = round(sum(rated_values) / len(rated_values), 2)

        return {"watch_patterns": watch_patterns}
    
    async def analyze_watchlist_patterns(self, state: AgentState) -> Dict[str, Any]:
        """Analyze user's watchlist patterns for insights."""
        
        if not state.user_watchlist:
            return {}
        
        try:
            patterns = {}
            
            # Analyze content types
            content_types = {}
            for item in state.user_watchlist:
                ct = item.content_item.content_type
                content_types[ct] = content_types.get(ct, 0) + 1
            patterns['content_type_preferences'] = content_types
            
            # Analyze genres
            genres = {}
            for item in state.user_watchlist:
                item_genres = item.content_item.genre.split(',')
                for genre in item_genres:
                    genre = genre.strip().lower()
                    genres[genre] = genres.get(genre, 0) + 1
            patterns['genre_preferences'] = genres
            
            # Analyze platforms
            platforms = {}
            for item in state.user_watchlist:
                platform = item.content_item.platform
                platforms[platform] = platforms.get(platform, 0) + 1
            patterns['platform_usage'] = platforms
            
            # Analyze source (recommendation vs user_request)
            sources = {}
            for item in state.user_watchlist:
                source = item.added_via
                sources[source] = sources.get(source, 0) + 1
            patterns['addition_sources'] = sources
            
            # Analyze watch completion
            total_items = len(state.user_watchlist)
            watched_items = sum(1 for item in state.user_watchlist if item.watched_status)
            patterns['completion_rate'] = watched_items / total_items if total_items > 0 else 0
            
            # Analyze time preferences
            durations = [item.content_item.time_minutes for item in state.user_watchlist if item.content_item.time_minutes]
            if durations:
                patterns['avg_duration'] = sum(durations) / len(durations)
                patterns['duration_range'] = {'min': min(durations), 'max': max(durations)}
            
            return patterns
            
        except Exception as e:
            logger.error(f"Error analyzing watchlist patterns: {e}")
            return {}
    
    async def load_user_context(self, state: AgentState) -> AgentState:
        """Load user memory and context at the start of the workflow."""
        
        try:
            if not state.database_session:
                logger.warning("No database session for loading user context")
                return state
            
            db_ops = DatabaseOperations(state.database_session)
            
            # Load user memory
            state.user_memory = db_ops.get_user_memory(state.user_id)
            
            # Extract preferences for easy access
            if state.user_memory:
                state.user_preferences = self._get_current_preferences(state.user_memory)
            
            state.add_step("MemoryAgent", "Loaded user context")
            
            return state
            
        except Exception as e:
            logger.error(f"Error loading user context: {e}")
            return state