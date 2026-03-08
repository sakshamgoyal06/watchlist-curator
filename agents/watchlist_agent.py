"""Watchlist Agent - Manages user watchlist operations."""

import logging
from typing import Optional
from sqlalchemy.orm import Session

from graph.state import AgentState
from db.sqlite import DatabaseOperations
from utils.formatting import format_watchlist_display, format_watchlist_confirmation, format_error_response
from agents.retrieval_agent import RetrievalAgent

logger = logging.getLogger(__name__)


class WatchlistAgent:
    """Agent responsible for managing user watchlist operations."""
    
    def __init__(self):
        self.retrieval_agent = RetrievalAgent()
    
    async def process(self, state: AgentState) -> AgentState:
        """Process watchlist operations."""
        
        try:
            state.add_step("WatchlistAgent", f"Processing {state.watchlist_operation}")
            
            if not state.database_session:
                state.set_error("Database session not available")
                return state
            
            db_ops = DatabaseOperations(state.database_session)
            
            # Load user watchlist
            state.user_watchlist = db_ops.get_user_watchlist(state.user_id)
            
            # Process specific operations
            if state.watchlist_operation == "view":
                await self._handle_view_watchlist(state, db_ops)
            elif state.watchlist_operation == "add":
                await self._handle_add_to_watchlist(state, db_ops)
            elif state.watchlist_operation == "remove":
                await self._handle_remove_from_watchlist(state, db_ops)
            elif state.watchlist_operation == "mark_watched":
                await self._handle_mark_watched(state, db_ops)
            else:
                state.response_message = "I'm not sure what you want to do with your watchlist. You can:\n• 'Show my watchlist'\n• 'Add [title] to watchlist'\n• 'Remove [title] from watchlist'\n• 'Mark [title] as watched'"
            
            return state
            
        except Exception as e:
            logger.error(f"Error in WatchlistAgent: {e}")
            state.set_error(f"Failed to manage watchlist: {str(e)}")
            return state
    
    async def _handle_view_watchlist(self, state: AgentState, db_ops: DatabaseOperations):
        """Handle viewing the user's watchlist."""
        
        try:
            state.response_message = format_watchlist_display(state.user_watchlist)
            state.add_step("WatchlistAgent", f"Displayed watchlist with {len(state.user_watchlist)} items")
            
        except Exception as e:
            logger.error(f"Error displaying watchlist: {e}")
            state.response_message = format_error_response("general_error")
    
    async def _handle_add_to_watchlist(self, state: AgentState, db_ops: DatabaseOperations):
        """Handle adding content to the user's watchlist."""
        
        try:
            if not state.watchlist_target:
                state.response_message = "Please specify what you'd like to add to your watchlist. For example: 'Add Inception to my watchlist'"
                return
            
            # Search for the content by title
            content = await self.retrieval_agent.search_by_title(state, state.watchlist_target)
            
            if not content:
                state.response_message = format_error_response("no_content_found")
                return
            
            # Check if already in watchlist
            existing_item = None
            for item in state.user_watchlist:
                if item.content_id == content.id:
                    existing_item = item
                    break
            
            if existing_item:
                state.response_message = format_error_response("already_in_watchlist")
                return
            
            # Add to watchlist
            watchlist_item = db_ops.add_to_watchlist(
                user_id=state.user_id,
                content_id=content.id,
                added_via="user_request"
            )
            
            if watchlist_item:
                db_ops.log_feedback_event(
                    user_id=state.user_id,
                    feedback_type="accepted",
                    content_id=content.id,
                    context='{"source":"watchlist_add_direct"}',
                )
                state.response_message = format_watchlist_confirmation(content.title, "add", success=True)
                state.add_step("WatchlistAgent", f"Added '{content.title}' to watchlist")
                
                # Add some info about the added content
                duration = f"{content.time_minutes // 60}h {content.time_minutes % 60}m" if content.time_minutes > 60 else f"{content.time_minutes}m"
                state.response_message += f"\n\n🎬 **{content.title}**\n📺 {content.content_type.title()} | {content.genre} | {duration}\n📱 {content.platform}\n📝 {content.brief}"
            else:
                state.response_message = format_watchlist_confirmation(content.title, "add", success=False)
                
        except Exception as e:
            logger.error(f"Error adding to watchlist: {e}")
            state.response_message = format_error_response("general_error")
    
    async def _handle_remove_from_watchlist(self, state: AgentState, db_ops: DatabaseOperations):
        """Handle removing content from the user's watchlist."""
        
        try:
            if not state.watchlist_target:
                state.response_message = "Please specify what you'd like to remove from your watchlist. For example: 'Remove Inception from my watchlist'"
                return
            
            # Find the item in the watchlist
            target_item = None
            for item in state.user_watchlist:
                if state.watchlist_target.lower() in item.content_item.title.lower():
                    target_item = item
                    break
            
            if not target_item:
                state.response_message = format_error_response("not_in_watchlist")
                return
            
            # Remove from watchlist
            success = db_ops.remove_from_watchlist(state.user_id, target_item.content_id)
            
            if success:
                db_ops.log_feedback_event(
                    user_id=state.user_id,
                    feedback_type="removed",
                    content_id=target_item.content_id,
                    context='{"source":"watchlist_remove"}',
                )
                state.response_message = format_watchlist_confirmation(target_item.content_item.title, "remove", success=True)
                state.add_step("WatchlistAgent", f"Removed '{target_item.content_item.title}' from watchlist")
            else:
                state.response_message = format_watchlist_confirmation(target_item.content_item.title, "remove", success=False)
                
        except Exception as e:
            logger.error(f"Error removing from watchlist: {e}")
            state.response_message = format_error_response("general_error")
    
    async def _handle_mark_watched(self, state: AgentState, db_ops: DatabaseOperations):
        """Handle marking content as watched."""
        
        try:
            if not state.watchlist_target:
                state.response_message = "Please specify what you'd like to mark as watched. For example: 'Mark Inception as watched'"
                return
            
            # Find the item in the watchlist
            target_item = None
            for item in state.user_watchlist:
                if state.watchlist_target.lower() in item.content_item.title.lower():
                    target_item = item
                    break
            
            if not target_item:
                state.response_message = format_error_response("not_in_watchlist")
                return
            
            # Mark as watched
            updated_item = db_ops.update_watchlist_item(
                user_id=state.user_id,
                content_id=target_item.content_id,
                watched_status=True
            )
            
            if updated_item:
                db_ops.log_feedback_event(
                    user_id=state.user_id,
                    feedback_type="watched",
                    content_id=target_item.content_id,
                    context='{"source":"watchlist_mark_watched"}',
                )
                state.response_message = format_watchlist_confirmation(target_item.content_item.title, "mark_watched", success=True)
                state.add_step("WatchlistAgent", f"Marked '{target_item.content_item.title}' as watched")
                
                # Ask for rating
                state.response_message += f"\n\nHow was it? You can rate it by saying 'Rate {target_item.content_item.title} 4 stars' ⭐"
            else:
                state.response_message = format_watchlist_confirmation(target_item.content_item.title, "mark_watched", success=False)
                
        except Exception as e:
            logger.error(f"Error marking as watched: {e}")
            state.response_message = format_error_response("general_error")
    
    async def add_recommendation_to_watchlist(
        self, 
        state: AgentState, 
        content_title: str
    ) -> bool:
        """Add a recommended item to the user's watchlist."""
        
        try:
            if not state.database_session:
                return False
            
            db_ops = DatabaseOperations(state.database_session)
            
            # Find the content by title in recommendations
            content = None
            for rec in state.recommendations:
                if rec['content']['title'].lower() == content_title.lower():
                    content_id = rec['content']['id']
                    # Find the actual ContentItem
                    for candidate in state.candidate_items:
                        if candidate.id == content_id:
                            content = candidate
                            break
                    break
            
            if not content:
                return False
            
            # Add to watchlist
            watchlist_item = db_ops.add_to_watchlist(
                user_id=state.user_id,
                content_id=content.id,
                added_via="recommendation"
            )
            
            return watchlist_item is not None
            
        except Exception as e:
            logger.error(f"Error adding recommendation to watchlist: {e}")
            return False