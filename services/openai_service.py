"""OpenAI service for LLM integration."""

import logging
from typing import Dict, Any, Optional, List
from openai import OpenAI
import json

from app.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()


class OpenAIService:
    """Service for OpenAI API interactions."""
    
    def __init__(self):
        self.client = OpenAI(api_key=settings.openai_api_key)
        self.model = settings.openai_model
        self.temperature = settings.openai_temperature
        self.max_tokens = settings.max_tokens
    
    async def create_completion(
        self,
        prompt: str,
        system_message: Optional[str] = None,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        json_mode: bool = False
    ) -> str:
        """Create a chat completion with OpenAI."""
        
        try:
            messages = []
            
            if system_message:
                messages.append({"role": "system", "content": system_message})
            
            messages.append({"role": "user", "content": prompt})
            
            # Set parameters
            temp = temperature if temperature is not None else self.temperature
            tokens = max_tokens if max_tokens is not None else self.max_tokens
            
            # Prepare request parameters
            request_params = {
                "model": self.model,
                "messages": messages,
                "temperature": temp,
                "max_tokens": tokens
            }
            
            # Add JSON mode if requested (only for newer models)
            if json_mode and "gpt-3.5-turbo" in self.model or "gpt-4" in self.model:
                request_params["response_format"] = {"type": "json_object"}
            
            response = self.client.chat.completions.create(**request_params)
            
            content = response.choices[0].message.content
            
            logger.info(f"OpenAI API call successful. Tokens used: {response.usage.total_tokens}")
            return content
            
        except Exception as e:
            logger.error(f"OpenAI API error: {e}")
            raise
    
    async def create_structured_completion(
        self,
        prompt: str,
        system_message: Optional[str] = None,
        expected_keys: Optional[List[str]] = None
    ) -> Dict[str, Any]:
        """Create a completion expecting JSON response."""
        
        try:
            # Add instruction for JSON format
            json_instruction = "\n\nPlease respond with valid JSON format."
            if expected_keys:
                json_instruction += f" The JSON should include these keys: {', '.join(expected_keys)}"
            
            full_prompt = prompt + json_instruction
            
            response = await self.create_completion(
                prompt=full_prompt,
                system_message=system_message,
                json_mode=True
            )
            
            # Try to parse JSON
            try:
                return json.loads(response)
            except json.JSONDecodeError:
                # If direct parsing fails, try to extract JSON from text
                from utils.formatting import extract_json_from_text
                extracted = extract_json_from_text(response)
                if extracted:
                    return extracted
                else:
                    logger.warning(f"Failed to parse JSON from response: {response}")
                    return {"error": "Failed to parse JSON response", "raw_response": response}
            
        except Exception as e:
            logger.error(f"Error creating structured completion: {e}")
            return {"error": str(e)}
    
    async def analyze_user_intent(
        self,
        user_message: str,
        conversation_history: Optional[List[str]] = None
    ) -> Dict[str, Any]:
        """Analyze user intent and extract structured information."""
        
        system_message = """You are an expert at understanding user intent for movie and TV show recommendations.
        
        Analyze the user's message and determine their intent. Possible intents are:
        1. "recommendation" - User wants movie/show recommendations
        2. "watchlist_add" - User wants to add something to their watchlist
        3. "watchlist_view" - User wants to see their watchlist
        4. "watchlist_manage" - User wants to manage watchlist (mark watched, remove, etc.)
        5. "general" - General conversation or unclear intent
        
        For recommendation intents, also extract preferences like genre, mood, time constraints, platform, language, viewing context.
        
        Return JSON with: intent, confidence (0.0-1.0), extracted_info (dict with relevant details)"""
        
        prompt = f"User message: '{user_message}'"
        
        if conversation_history:
            prompt += f"\n\nRecent conversation context:\n" + "\n".join(conversation_history[-3:])
        
        return await self.create_structured_completion(
            prompt=prompt,
            system_message=system_message,
            expected_keys=["intent", "confidence", "extracted_info"]
        )
    
    async def generate_recommendations(
        self,
        candidates: List[Dict[str, Any]],
        user_constraints: Dict[str, Any],
        user_preferences: Optional[Dict[str, Any]] = None,
        count: int = 3
    ) -> List[Dict[str, Any]]:
        """Generate intelligent recommendations from candidates."""
        
        system_message = f"""You are a movie recommendation expert. Select the best {count} items from the given candidates that match the user's constraints and preferences.
        
        For each recommendation, provide:
        1. The candidate item (by index)
        2. A clear reason why it matches the user's request
        3. A confidence score (0.0-1.0)
        
        Consider user preferences, constraints, and provide personalized explanations."""
        
        candidates_text = "\n".join([
            f"{i}. {item.get('title', 'Unknown')} - {item.get('genre', '')} - {item.get('brief', '')} - {item.get('time_minutes', 0)} mins on {item.get('platform', '')}"
            for i, item in enumerate(candidates)
        ])
        
        constraints_text = json.dumps(user_constraints, indent=2)
        preferences_text = json.dumps(user_preferences or {}, indent=2)
        
        prompt = f"""CANDIDATES:
{candidates_text}

USER CONSTRAINTS:
{constraints_text}

USER PREFERENCES:
{preferences_text}

Select the best {count} recommendations and explain why each matches."""
        
        return await self.create_structured_completion(
            prompt=prompt,
            system_message=system_message,
            expected_keys=["recommendations"]
        )
    
    async def extract_preferences(
        self,
        user_interactions: List[str],
        current_preferences: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """Extract and update user preferences from interaction history."""
        
        system_message = """You are an expert at identifying user preferences from their interactions with a movie recommendation system.
        
        Analyze the interaction history and identify stable preferences worth remembering:
        - Liked/disliked genres
        - Preferred platforms
        - Preferred languages
        - Watch patterns (time preferences, viewing context)
        - Content type preferences (movies vs shows)
        
        Return updated preferences as JSON. Only include confident patterns, not one-off requests."""
        
        interactions_text = "\n".join([f"- {interaction}" for interaction in user_interactions])
        current_text = json.dumps(current_preferences or {}, indent=2)
        
        prompt = f"""INTERACTION HISTORY:
{interactions_text}

CURRENT PREFERENCES:
{current_text}

Extract stable preferences to remember for future recommendations."""
        
        return await self.create_structured_completion(
            prompt=prompt,
            system_message=system_message,
            expected_keys=["liked_genres", "disliked_genres", "preferred_platforms", "preferred_languages", "watch_patterns"]
        )


# Global service instance
openai_service = OpenAIService()


def get_openai_service() -> OpenAIService:
    """Get OpenAI service instance."""
    return openai_service