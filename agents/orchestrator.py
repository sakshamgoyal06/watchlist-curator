"""Main orchestrator for the Movie Recommendation Agent system."""

import logging
from typing import Optional
from datetime import datetime

from graph.state import AgentState
from graph.flow import MovieRecommendationFlow
from db.sqlite import get_db

logger = logging.getLogger(__name__)


class MovieRecommendationOrchestrator:
    """Main orchestrator that coordinates the entire agent system."""
    
    def __init__(self):
        self.flow = MovieRecommendationFlow()
    
    async def process_user_message(
        self,
        user_id: str,
        message: str,
        user_name: str = ""
    ) -> str:
        """Process a user message and return the response."""
        
        try:
            logger.info(f"Processing message from {user_id}: {message}")
            
            # Create initial state
            state = AgentState(
                user_id=user_id,
                user_name=user_name,
                message=message.strip(),
                start_time=datetime.now()
            )
            
            # Get database session
            db = get_db()
            state.database_session = db
            
            try:
                # Run the workflow
                final_state = await self.flow.run(state)
                
                # Return the response
                if final_state.error_message:
                    response = final_state.error_message
                elif final_state.response_message:
                    response = final_state.response_message
                else:
                    response = "I'm sorry, I couldn't process your request right now. Please try again! 🤔"
                
                # Log completion
                processing_time = (datetime.now() - state.start_time).total_seconds()
                logger.info(f"Request processed in {processing_time:.2f}s for user {user_id}")
                
                return response
                
            finally:
                # Always close the database session
                db.close()
                
        except Exception as e:
            logger.error(f"Error in orchestrator: {e}")
            return "I'm having trouble processing your request right now. Please try again in a moment! 🤔"
    
    async def handle_watchlist_addition_from_recommendation(
        self,
        user_id: str,
        content_title: str,
        recommendation_context: Optional[dict] = None
    ) -> str:
        """Handle adding a recommended item to watchlist."""
        
        try:
            # Create state for watchlist operation
            state = AgentState(
                user_id=user_id,
                message=f"Add {content_title} to my watchlist",
                intent="watchlist_add",
                watchlist_operation="add",
                watchlist_target=content_title
            )
            
            # Set up database session
            db = get_db()
            state.database_session = db
            
            try:
                # If we have recommendation context, use it
                if recommendation_context:
                    state.recommendations = recommendation_context.get('recommendations', [])
                    state.candidate_items = recommendation_context.get('candidates', [])
                
                # Process through watchlist agent
                from agents.watchlist_agent import WatchlistAgent
                watchlist_agent = WatchlistAgent()
                
                # Load user context first
                from agents.memory_agent import MemoryAgent
                memory_agent = MemoryAgent()
                state = await memory_agent.load_user_context(state)
                
                # Process watchlist addition
                final_state = await watchlist_agent.process(state)
                
                return final_state.response_message or "Added to your watchlist! 📝"
                
            finally:
                db.close()
                
        except Exception as e:
            logger.error(f"Error handling watchlist addition: {e}")
            return "Sorry, I couldn't add that to your watchlist right now. Please try again! 📝"
    
    async def get_user_watchlist(self, user_id: str) -> str:
        """Get formatted user watchlist."""
        
        try:
            # Create state for watchlist view
            state = AgentState(
                user_id=user_id,
                message="Show my watchlist",
                intent="watchlist_view",
                watchlist_operation="view"
            )
            
            # Set up database session
            db = get_db()
            state.database_session = db
            
            try:
                # Process through watchlist agent
                from agents.watchlist_agent import WatchlistAgent
                watchlist_agent = WatchlistAgent()
                
                final_state = await watchlist_agent.process(state)
                
                return final_state.response_message or "Your watchlist is empty! 📝"
                
            finally:
                db.close()
                
        except Exception as e:
            logger.error(f"Error getting user watchlist: {e}")
            return "Sorry, I couldn't retrieve your watchlist right now. Please try again! 📝"
    
    def get_system_status(self) -> dict:
        """Get system status information."""
        
        return {
            "status": "active",
            "agents": {
                "parser": "QueryParserAgent",
                "retrieval": "RetrievalAgent", 
                "recommendation": "RecommendationAgent",
                "watchlist": "WatchlistAgent",
                "memory": "MemoryAgent"
            },
            "workflow": "LangGraph",
            "version": "1.0.0"
        }