"""Shared state object for LangGraph workflow."""

from typing import Dict, Any, List, Optional, Union
from dataclasses import dataclass, field
from datetime import datetime
from db.models import ContentItem, UserMemory, UserWatchlistItem


@dataclass
class AgentState:
    """Shared state object passed between agents in the workflow."""
    
    # User information
    user_id: str = ""
    user_name: str = ""
    message: str = ""
    
    # Intent analysis
    intent: str = ""  # recommendation, watchlist_add, watchlist_view, etc.
    confidence: float = 0.0
    
    # Parsed constraints from user message
    constraints: Dict[str, Any] = field(default_factory=dict)
    
    # User memory and preferences
    user_memory: Optional[UserMemory] = None
    user_preferences: Dict[str, Any] = field(default_factory=dict)
    
    # Watchlist data
    user_watchlist: List[UserWatchlistItem] = field(default_factory=list)
    watchlist_operation: Optional[str] = None  # add, remove, view, mark_watched
    watchlist_target: Optional[str] = None  # title to operate on
    
    # Content retrieval
    candidate_items: List[ContentItem] = field(default_factory=list)
    search_results: List[ContentItem] = field(default_factory=list)
    rental_fallback_used: bool = False
    availability_country_code: str = "IN"
    
    # Recommendations
    recommendations: List[Dict[str, Any]] = field(default_factory=list)
    selected_content: Optional[ContentItem] = None
    
    # Response generation
    response_message: str = ""
    needs_watchlist_offer: bool = False
    
    # Workflow control
    next_step: str = ""
    error_message: str = ""
    completed: bool = False
    
    # Logging and analytics
    processing_steps: List[str] = field(default_factory=list)
    start_time: datetime = field(default_factory=datetime.now)
    
    # Database context
    database_session: Any = None
    
    def add_step(self, step_name: str, details: str = ""):
        """Add a processing step to the log."""
        step_info = f"{step_name}"
        if details:
            step_info += f": {details}"
        self.processing_steps.append(step_info)
    
    def set_error(self, error: str):
        """Set error state."""
        self.error_message = error
        self.completed = True
        self.add_step("ERROR", error)
    
    def is_recommendation_intent(self) -> bool:
        """Check if the intent is for recommendations."""
        return self.intent == "recommendation"
    
    def is_watchlist_intent(self) -> bool:
        """Check if the intent is watchlist-related."""
        return self.intent.startswith("watchlist")
    
    def has_valid_constraints(self) -> bool:
        """Check if we have usable constraints for recommendations."""
        if not self.constraints:
            return False
        
        # At least one meaningful constraint
        meaningful_keys = [
            'content_type', 'genre', 'mood', 'time_max', 
            'platforms', 'language', 'context', 'monetization_preference'
        ]
        
        return any(
            key in self.constraints and self.constraints[key] 
            for key in meaningful_keys
        )
    
    def get_constraint_summary(self) -> str:
        """Get a human-readable summary of constraints."""
        if not self.constraints:
            return "No specific constraints"
        
        parts = []
        
        if self.constraints.get('content_type'):
            parts.append(f"Type: {self.constraints['content_type']}")
        
        if self.constraints.get('genre'):
            genres = self.constraints['genre']
            if isinstance(genres, list):
                parts.append(f"Genre: {', '.join(genres)}")
            else:
                parts.append(f"Genre: {genres}")
        
        if self.constraints.get('mood'):
            parts.append(f"Mood: {self.constraints['mood']}")
        
        if self.constraints.get('time_max'):
            parts.append(f"Max time: {self.constraints['time_max']} mins")
        
        if self.constraints.get('platforms'):
            platforms = self.constraints['platforms']
            if isinstance(platforms, list):
                parts.append(f"Platform: {', '.join(platforms)}")
            else:
                parts.append(f"Platform: {platforms}")

        if self.constraints.get('country_code'):
            parts.append(f"Country: {self.constraints['country_code']}")

        if self.constraints.get('monetization_preference'):
            parts.append(f"Monetization: {self.constraints['monetization_preference']}")
        
        return " | ".join(parts) if parts else "General preferences"
    
    def get_processing_summary(self) -> str:
        """Get a summary of processing steps for logging."""
        return " → ".join(self.processing_steps)
    
    def should_route_to_recommendations(self) -> bool:
        """Determine if we should route to recommendation flow."""
        return (
            self.is_recommendation_intent() and 
            self.has_valid_constraints() and 
            not self.error_message
        )
    
    def should_route_to_watchlist(self) -> bool:
        """Determine if we should route to watchlist flow."""
        return (
            self.is_watchlist_intent() and 
            not self.error_message
        )
    
    def prepare_for_response(self):
        """Prepare state for final response generation."""
        self.completed = True
        if not self.response_message and not self.error_message:
            self.response_message = "I processed your request but couldn't generate a proper response. Please try again."