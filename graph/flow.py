"""LangGraph workflow definition for the Movie Recommendation Agent."""

import logging
from typing import Dict, Any
from langgraph.graph import StateGraph, END

from graph.state import AgentState
from agents.parser_agent import QueryParserAgent
from agents.retrieval_agent import RetrievalAgent
from agents.recommendation_agent import RecommendationAgent
from agents.watchlist_agent import WatchlistAgent
from agents.memory_agent import MemoryAgent

logger = logging.getLogger(__name__)


class MovieRecommendationFlow:
    """LangGraph workflow for movie recommendation agent."""
    
    def __init__(self):
        self.parser_agent = QueryParserAgent()
        self.retrieval_agent = RetrievalAgent()
        self.recommendation_agent = RecommendationAgent()
        self.watchlist_agent = WatchlistAgent()
        self.memory_agent = MemoryAgent()
        
        self.graph = self._build_graph()
    
    def _build_graph(self):
        """Build the LangGraph workflow."""
        
        # Create the graph
        workflow = StateGraph(AgentState)
        
        # Add nodes
        workflow.add_node("load_context", self._load_context)
        workflow.add_node("parse_query", self._parse_query)
        workflow.add_node("route_intent", self._route_intent)
        workflow.add_node("retrieve_candidates", self._retrieve_candidates)
        workflow.add_node("generate_recommendations", self._generate_recommendations)
        workflow.add_node("handle_watchlist", self._handle_watchlist)
        workflow.add_node("update_memory", self._update_memory)
        workflow.add_node("finalize_response", self._finalize_response)
        
        # Define the workflow edges
        workflow.set_entry_point("load_context")
        
        workflow.add_edge("load_context", "parse_query")
        workflow.add_edge("parse_query", "route_intent")
        
        # Conditional routing based on intent
        workflow.add_conditional_edges(
            "route_intent",
            self._should_route_to_recommendations,
            {
                "recommendations": "retrieve_candidates",
                "watchlist": "handle_watchlist",
                "end": "finalize_response"
            }
        )
        
        # Recommendation flow
        workflow.add_edge("retrieve_candidates", "generate_recommendations")
        workflow.add_edge("generate_recommendations", "update_memory")
        
        # Watchlist flow
        workflow.add_edge("handle_watchlist", "update_memory")
        
        # Final steps
        workflow.add_edge("update_memory", "finalize_response")
        workflow.add_edge("finalize_response", END)
        
        return workflow.compile()
    
    async def _load_context(self, state: AgentState) -> AgentState:
        """Load user context and memory."""
        logger.info(f"Loading context for user {state.user_id}")
        return await self.memory_agent.load_user_context(state)
    
    async def _parse_query(self, state: AgentState) -> AgentState:
        """Parse the user's query to extract intent and constraints."""
        logger.info(f"Parsing query: {state.message}")
        return await self.parser_agent.process(state)
    
    async def _route_intent(self, state: AgentState) -> AgentState:
        """Route based on detected intent."""
        logger.info(f"Routing intent: {state.intent}")
        state.add_step("Router", f"Intent: {state.intent}")
        return state
    
    def _should_route_to_recommendations(self, state: AgentState) -> str:
        """Determine routing based on intent."""
        
        if state.error_message:
            return "end"
        
        if state.should_route_to_recommendations():
            return "recommendations"
        elif state.should_route_to_watchlist():
            return "watchlist"
        else:
            # Handle general conversation or unclear intent
            if state.intent == "general":
                state.response_message = self._generate_general_response(state.message)
            else:
                state.response_message = "I'm not sure how to help with that. You can ask me for movie recommendations or manage your watchlist! 🎬"
            return "end"
    
    async def _retrieve_candidates(self, state: AgentState) -> AgentState:
        """Retrieve content candidates from the database."""
        logger.info(f"Retrieving candidates with constraints: {state.get_constraint_summary()}")
        return await self.retrieval_agent.process(state)
    
    async def _generate_recommendations(self, state: AgentState) -> AgentState:
        """Generate intelligent recommendations."""
        logger.info(f"Generating recommendations from {len(state.candidate_items)} candidates")
        return await self.recommendation_agent.process(state)
    
    async def _handle_watchlist(self, state: AgentState) -> AgentState:
        """Handle watchlist operations."""
        logger.info(f"Handling watchlist operation: {state.watchlist_operation}")
        return await self.watchlist_agent.process(state)
    
    async def _update_memory(self, state: AgentState) -> AgentState:
        """Update user memory and preferences."""
        logger.info("Updating user memory")
        return await self.memory_agent.process(state)
    
    async def _finalize_response(self, state: AgentState) -> AgentState:
        """Finalize the response before sending."""
        logger.info("Finalizing response")
        
        if not state.response_message and not state.error_message:
            state.response_message = "I processed your request but couldn't generate a proper response. Please try asking in a different way! 🤔"
        
        state.completed = True
        return state
    
    def _generate_general_response(self, message: str) -> str:
        """Generate response for general conversation."""
        
        message_lower = message.lower()
        
        if any(greeting in message_lower for greeting in ['hello', 'hi', 'hey', 'good morning', 'good afternoon', 'good evening']):
            return "Hello! 👋 I'm your movie recommendation assistant. I can help you:\n\n🎬 Find perfect movies and shows for any mood\n📝 Manage your personal watchlist\n🤖 Learn your preferences over time\n\nTry asking: 'I want a funny movie' or 'Show my watchlist'!"
        
        elif any(question in message_lower for question in ['what can you do', 'help', 'how do you work']):
            return "I'm here to help you discover great content! 🍿\n\n**What I can do:**\n• Recommend movies, shows, and videos based on your preferences\n• Manage your personal watchlist\n• Remember what you like over time\n• Consider your mood, available time, and streaming platforms\n\n**Try these commands:**\n• 'Funny movie for tonight'\n• 'Add Inception to my watchlist'\n• 'Show my watchlist'\n• 'Romantic comedy on Netflix'"
        
        elif any(thanks in message_lower for thanks in ['thank', 'thanks', 'appreciate']):
            return "You're welcome! 😊 Happy to help you find something great to watch. Just ask me anytime for recommendations or watchlist help!"
        
        else:
            return "I'm your movie recommendation assistant! 🎬 Ask me for recommendations like 'I want a sci-fi movie' or help with your watchlist. What are you in the mood for today?"
    
    async def run(self, state: AgentState) -> AgentState:
        """Run the complete workflow."""
        
        try:
            logger.info(f"Starting workflow for user {state.user_id}")
            
            # Run the graph
            final_state = await self.graph.ainvoke(state)

            # LangGraph can return a dict depending on version/config.
            # Normalize to AgentState so downstream code can rely on attributes.
            if isinstance(final_state, dict):
                normalized_state = state
                for key, value in final_state.items():
                    if hasattr(normalized_state, key):
                        setattr(normalized_state, key, value)
                final_state = normalized_state
            
            logger.info(f"Workflow completed: {final_state.get_processing_summary()}")
            
            return final_state
            
        except Exception as e:
            logger.error(f"Error running workflow: {e}")
            state.set_error(f"An error occurred while processing your request: {str(e)}")
            return state