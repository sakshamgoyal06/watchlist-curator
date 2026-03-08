"""Query Parser Agent - Extracts structured constraints and intent from user messages."""

import logging
from typing import Dict, Any, Optional, List
import json
import re

from services.openai_service import get_openai_service
from graph.state import AgentState
from app.config import get_settings
from utils.language_normalization import normalize_language_display

logger = logging.getLogger(__name__)
settings = get_settings()


class QueryParserAgent:
    """Agent responsible for parsing user queries and extracting intent and constraints."""
    
    def __init__(self):
        self.openai_service = get_openai_service()
        self._known_genres = {
            "action",
            "adventure",
            "animation",
            "biography",
            "comedy",
            "crime",
            "documentary",
            "drama",
            "family",
            "fantasy",
            "historical",
            "history",
            "horror",
            "indie",
            "music",
            "musical",
            "mystery",
            "philosophical",
            "romance",
            "sci-fi",
            "science fiction",
            "sport",
            "sports",
            "thriller",
            "war",
            "western",
        }
        self._known_language_terms = {
            "english",
            "hindi",
            "korean",
            "spanish",
            "french",
            "japanese",
            "tamil",
            "telugu",
            "german",
            "italian",
            "russian",
            "chinese",
            "arabic",
            "portuguese",
            "dutch",
            "turkish",
            "swedish",
            "norwegian",
            "danish",
            "finnish",
            "polish",
            "czech",
            "greek",
            "hebrew",
            "thai",
            "indonesian",
            "vietnamese",
            "ukrainian",
            "non-english",
            "non english",
            "foreign",
        }
    
    async def process(self, state: AgentState) -> AgentState:
        """Parse user message to extract intent and constraints."""
        
        try:
            state.add_step("QueryParser", "Starting message analysis")
            
            # First, analyze intent
            intent_result = await self._analyze_intent(state.message)
            
            if intent_result.get('error'):
                state.set_error(f"Failed to parse message: {intent_result['error']}")
                return state
            
            # Set intent and confidence
            state.intent = intent_result.get('intent', 'general')
            state.confidence = intent_result.get('confidence', 0.0)
            
            logger.info(f"Detected intent: {state.intent} (confidence: {state.confidence})")
            
            # Extract specific information based on intent
            if state.intent == "recommendation":
                await self._extract_recommendation_constraints(state, intent_result)
            elif state.intent.startswith("watchlist"):
                await self._extract_watchlist_operation(state, intent_result)
            
            state.add_step("QueryParser", f"Intent: {state.intent}, Constraints: {len(state.constraints)} items")
            
            return state
            
        except Exception as e:
            logger.error(f"Error in QueryParserAgent: {e}")
            state.set_error(f"Failed to parse your message: {str(e)}")
            return state
    
    async def _analyze_intent(self, message: str) -> Dict[str, Any]:
        """Analyze user message to determine intent."""
        
        system_prompt = """You are an expert at understanding user intent for a movie/TV recommendation system.

Analyze the user's message and determine their primary intent:

1. "recommendation" - User wants movie/show recommendations
   Examples: "I want a funny movie", "suggest something for tonight", "romantic comedy for date night"

2. "watchlist_add" - User wants to add specific content to their watchlist  
   Examples: "Add Inception to my watchlist", "Add The Office to watchlist", "watchlist Breaking Bad"

3. "watchlist_view" - User wants to see their current watchlist
   Examples: "show my watchlist", "what's in my watchlist", "list my saved movies"

4. "watchlist_manage" - User wants to manage watchlist items
   Examples: "mark Inception as watched", "remove The Office from watchlist", "rate Avengers 5 stars"

5. "general" - General conversation, greetings, or unclear intent
   Examples: "hello", "how are you", "what can you do"

Return JSON with:
- intent: one of the above strings
- confidence: float 0.0-1.0 indicating how confident you are
- extracted_info: dict with any specific details you can extract"""
        
        try:
            result = await self.openai_service.create_structured_completion(
                prompt=f"User message: '{message}'",
                system_message=system_prompt,
                expected_keys=["intent", "confidence", "extracted_info"]
            )
            
            return result
            
        except Exception as e:
            logger.error(f"Error analyzing intent: {e}")
            return {"error": str(e)}
    
    async def _extract_recommendation_constraints(self, state: AgentState, intent_result: Dict[str, Any]):
        """Extract recommendation constraints from the message."""
        
        system_prompt = """Extract movie/TV recommendation constraints from the user's message.

Look for these specific constraints:
- content_type: "movie", "show", "series", or null for any
- genre: list of genres (comedy, drama, action, sci-fi, horror, romance, etc.)
- mood: "light", "heavy", "uplifting", "dark", "intense", "relaxing", etc.
- time_max: maximum duration in minutes (extract from "under 2 hours", "90 minutes", etc.)
- platforms: list of streaming platforms (Netflix, Amazon Prime, Disney+, HBO Max, etc.)
- language: list of languages (English, Spanish, etc.)
- context: "solo", "with_partner", "with_family", "date_night", etc.
- intensity: "light", "heavy" (light = easy watch, heavy = requires attention)
- monetization_preference: "flatrate", "rent", "buy", or "any"

Only include constraints that are explicitly mentioned or strongly implied.
Be conservative - don't guess or make assumptions.

Return JSON with the extracted constraints."""
        
        message_with_context = state.message
        if intent_result.get('extracted_info'):
            message_with_context += f"\n\nPrevious analysis: {json.dumps(intent_result['extracted_info'])}"
        
        try:
            result = await self.openai_service.create_structured_completion(
                prompt=f"User message: '{message_with_context}'",
                system_message=system_prompt,
                expected_keys=[
                    "content_type",
                    "genre",
                    "mood",
                    "time_max",
                    "platforms",
                    "language",
                    "context",
                    "intensity",
                    "monetization_preference",
                ]
            )
            
            # Clean and validate constraints
            constraints = {}
            
            if result.get('content_type'):
                content_type = result['content_type'].lower()
                # Normalize content type variations
                if content_type == 'series':
                    content_type = 'show'
                constraints['content_type'] = content_type
            
            if result.get('genre'):
                genres = result['genre'] if isinstance(result['genre'], list) else [result['genre']]
                constraints['genre'] = [g.lower() for g in genres if g]
            
            if result.get('mood'):
                constraints['mood'] = result['mood'].lower()
            
            parsed_time_max = self._parse_time_max_value(result.get('time_max'))
            if parsed_time_max is not None:
                constraints['time_max'] = parsed_time_max
            
            if result.get('platforms'):
                platforms = result['platforms'] if isinstance(result['platforms'], list) else [result['platforms']]
                constraints['platforms'] = platforms
            
            if result.get('language'):
                languages = result['language'] if isinstance(result['language'], list) else [result['language']]
                constraints['language'] = languages
            
            if result.get('context'):
                constraints['context'] = result['context'].lower()
            
            if result.get('intensity'):
                constraints['intensity'] = result['intensity'].lower()
            
            monetization = result.get("monetization_preference")
            if monetization:
                constraints["monetization_preference"] = str(monetization).lower()
            else:
                constraints["monetization_preference"] = self._extract_monetization_preference(state.message)

            # Hard fallback parser for time constraints from raw message.
            # This guarantees phrases like "under 90 minutes" are captured
            # even if the LLM returns a non-numeric value.
            if 'time_max' not in constraints:
                fallback_time = self._extract_time_limit_from_text(state.message)
                if fallback_time is not None:
                    constraints['time_max'] = fallback_time

            state.constraints = self._normalize_constraints(constraints, state.message)
            
        except Exception as e:
            logger.error(f"Error extracting recommendation constraints: {e}")
            # Set minimal constraints to prevent complete failure
            state.constraints = {
                "content_type": None,
                "genre": ["any"],
                "monetization_preference": settings.preferred_monetization.lower(),
            }

    def _normalize_constraints(self, constraints: Dict[str, Any], message: str) -> Dict[str, Any]:
        """Apply deterministic constraint repair and intent tagging."""
        normalized = dict(constraints)
        lower_message = message.lower()

        fixed_languages = []
        if normalized.get("language"):
            langs = normalized["language"] if isinstance(normalized["language"], list) else [normalized["language"]]
            fixed_languages.extend(self._normalize_language_values(langs))

        explicit_languages = self._extract_explicit_languages(lower_message)
        if explicit_languages:
            fixed_languages.extend(explicit_languages)

        if any(token in lower_message for token in ["different language", "non-english", "foreign language"]):
            fixed_languages.append("Non-English")

        if fixed_languages:
            deduped_languages = []
            seen_languages = set()
            for lang in fixed_languages:
                key = str(lang).strip().lower()
                if not key or key in seen_languages:
                    continue
                seen_languages.add(key)
                deduped_languages.append(lang)
            normalized["language"] = deduped_languages

        if normalized.get("genre"):
            genres = normalized["genre"] if isinstance(normalized["genre"], list) else [normalized["genre"]]
            normalized["genre"] = self._normalize_genres(genres)

        if normalized.get("platforms"):
            platforms = normalized["platforms"] if isinstance(normalized["platforms"], list) else [normalized["platforms"]]
            normalized["platforms"] = [self._normalize_platform_name(p) for p in platforms if p]

        normalized["novelty_intent"] = any(
            token in lower_message
            for token in [
                "something different",
                "completely different",
                "surprise me",
                "opposite of mainstream",
                "underrated",
                "offbeat",
            ]
        )
        normalized["indie_intent"] = any(
            token in lower_message
            for token in [
                "indie",
                "independent",
                "offbeat",
                "art-house",
            ]
        )
        normalized["transformative_intent"] = any(
            token in lower_message
            for token in [
                "life changing",
                "philosophical",
                "masterpiece",
                "watch once",
                "self-reflection",
            ]
        )
        return normalized

    def _normalize_genres(self, genres: List[str]) -> List[str]:
        """Split merged genre phrases and normalize variants."""
        fixed: List[str] = []
        genre_aliases = {
            "sci fi": "sci-fi",
            "science fiction": "sci-fi",
            "romcom": "romance",
            "docu": "documentary",
            "crime drama": "crime,drama",
            "drama crime": "crime,drama",
        }
        for raw in genres:
            if not raw:
                continue
            text = str(raw).strip().lower()
            text = genre_aliases.get(text, text)
            parts = re.split(r"[,/&]| and |\s+\+\s+", text)
            for part in parts:
                token = part.strip().lower()
                if not token:
                    continue
                if token in self._known_language_terms:
                    continue
                if token in genre_aliases:
                    token = genre_aliases[token]
                if token in self._known_genres:
                    fixed.append(token)
                else:
                    words = token.split()
                    matched_words = [
                        word for word in words
                        if word in self._known_genres and word not in self._known_language_terms
                    ]
                    if matched_words:
                        fixed.extend(matched_words)
                    elif len(words) <= 3:
                        # Keep unknown tokens for recall, but avoid noisy long phrases.
                        fixed.append(token)
        # Preserve order and remove duplicates.
        deduped: List[str] = []
        seen = set()
        for g in fixed:
            if g in seen:
                continue
            seen.add(g)
            deduped.append(g)
        return deduped or ["any"]

    def _normalize_platform_name(self, value: str) -> str:
        normalized = str(value).strip().lower()
        if "prime video" in normalized or "amazon prime" in normalized:
            return "Amazon Prime Video"
        if "hotstar" in normalized:
            return "JioHotstar"
        if "netflix" in normalized:
            return "Netflix"
        if "youtube" in normalized:
            return "YouTube"
        if "apple tv" in normalized:
            return "Apple TV"
        return str(value).strip()

    def _extract_monetization_preference(self, message: str) -> str:
        """Infer monetization preference from user text."""
        lower_msg = message.lower()
        rent_patterns = [
            r"\brent\b",
            r"\brental\b",
            r"\brenting\b",
            r"\bpay[-\s]?per[-\s]?view\b",
            r"\bppv\b",
        ]
        buy_patterns = [
            r"\bbuy\b",
            r"\bpurchase\b",
            r"\bpurchased\b",
            r"\bown\b",
            r"\bowned\b",
        ]
        flatrate_patterns = [
            r"\bsubscription\b",
            r"\bincluded\b",
            r"\bincluded with\b",
            r"\bstreaming plan\b",
            r"\bno extra cost\b",
            r"\bfree with\b",
        ]

        rent_hit = any(re.search(pattern, lower_msg) for pattern in rent_patterns)
        buy_hit = any(re.search(pattern, lower_msg) for pattern in buy_patterns)
        flatrate_hit = any(re.search(pattern, lower_msg) for pattern in flatrate_patterns)

        match_count = sum([1 if rent_hit else 0, 1 if buy_hit else 0, 1 if flatrate_hit else 0])
        if match_count > 1:
            return "any"
        if rent_hit:
            return "rent"
        if buy_hit:
            return "buy"
        if flatrate_hit:
            return "flatrate"
        # Keep monetization as a soft preference by default.
        return "any"

    def _normalize_language_values(self, values: List[str]) -> List[str]:
        normalized_values: List[str] = []
        for lang in values:
            if not lang:
                continue
            text = str(lang).strip().lower()
            if text in {"non english", "non-english", "different language", "foreign"}:
                normalized_values.append("Non-English")
            else:
                normalized_values.append(normalize_language_display(lang))
        return normalized_values

    def _extract_explicit_languages(self, lower_message: str) -> List[str]:
        language_patterns = {
            "English": [r"\benglish\b"],
            "Hindi": [r"\bhindi\b", r"\bbollywood\b"],
            "Tamil": [r"\btamil\b", r"\bkollywood\b"],
            "Telugu": [r"\btelugu\b", r"\btollywood\b"],
            "Korean": [r"\bkorean\b", r"\bk[-\s]?drama\b"],
            "Japanese": [r"\bjapanese\b", r"\banime\b"],
            "Spanish": [r"\bspanish\b"],
            "French": [r"\bfrench\b"],
            "Non-English": [r"\bforeign\b", r"\bnon[-\s]?english\b", r"\bdifferent language\b"],
        }
        extracted: List[str] = []
        for language, patterns in language_patterns.items():
            if any(re.search(pattern, lower_message) for pattern in patterns):
                extracted.append(language)
        return extracted

    def _parse_time_max_value(self, value: Any) -> Optional[int]:
        """Parse time_max that may come as int, float, or string."""
        if value is None:
            return None
        if isinstance(value, (int, float)):
            return int(value)
        if isinstance(value, str):
            value_lower = value.lower().strip()
            # Direct number in string, e.g. "90"
            if value_lower.isdigit():
                return int(value_lower)
            # "90 minutes", "under 120 mins"
            minutes_match = re.search(r'(\d+)\s*(?:min|mins|minute|minutes)\b', value_lower)
            if minutes_match:
                return int(minutes_match.group(1))
            # "2 hours", "under 1.5 hours"
            hours_match = re.search(r'(\d+(?:\.\d+)?)\s*(?:hour|hours|hr|hrs)\b', value_lower)
            if hours_match:
                return int(float(hours_match.group(1)) * 60)
        return None

    def _extract_time_limit_from_text(self, message: str) -> Optional[int]:
        """Extract max time in minutes from raw user text."""
        text = message.lower()

        # e.g. "under 90 minutes", "less than 2 hours", "max 120 mins"
        minute_patterns = [
            r'(?:under|below|less than|max(?:imum)?|within)\s+(\d+)\s*(?:min|mins|minute|minutes)\b',
            r'(\d+)\s*(?:min|mins|minute|minutes)\s*(?:or less|max|maximum|under)?\b'
        ]
        for pattern in minute_patterns:
            m = re.search(pattern, text)
            if m:
                return int(m.group(1))

        hour_patterns = [
            r'(?:under|below|less than|max(?:imum)?|within)\s+(\d+(?:\.\d+)?)\s*(?:hour|hours|hr|hrs)\b',
            r'(\d+(?:\.\d+)?)\s*(?:hour|hours|hr|hrs)\s*(?:or less|max|maximum|under)?\b'
        ]
        for pattern in hour_patterns:
            m = re.search(pattern, text)
            if m:
                return int(float(m.group(1)) * 60)

        return None
    
    async def _extract_watchlist_operation(self, state: AgentState, intent_result: Dict[str, Any]):
        """Extract watchlist operation details from the message."""
        
        # Use regex patterns for common watchlist operations
        message_lower = state.message.lower()
        
        # Add to watchlist patterns
        add_patterns = [
            r'add\s+(.+?)\s+to\s+(?:my\s+)?watchlist',
            r'(?:watchlist|save)\s+(.+)',
            r'add\s+(.+)'
        ]
        
        # View watchlist patterns  
        view_patterns = [
            r'show\s+(?:my\s+)?watchlist',
            r'(?:list|view)\s+(?:my\s+)?watchlist',
            r'what\'?s\s+in\s+my\s+watchlist',
            r'my\s+watchlist'
        ]
        
        # Mark as watched patterns
        watched_patterns = [
            r'mark\s+(.+?)\s+as\s+watched',
            r'(?:watched|finished)\s+(.+)',
            r'(.+?)\s+is\s+watched'
        ]
        
        # Remove from watchlist patterns
        remove_patterns = [
            r'remove\s+(.+?)\s+from\s+(?:my\s+)?watchlist',
            r'delete\s+(.+?)\s+from\s+watchlist',
            r'(?:remove|delete)\s+(.+)'
        ]
        
        # Check each pattern type
        for pattern in add_patterns:
            match = re.search(pattern, message_lower)
            if match:
                state.watchlist_operation = "add"
                state.watchlist_target = match.group(1).strip()
                break
        
        if not state.watchlist_operation:
            for pattern in view_patterns:
                if re.search(pattern, message_lower):
                    state.watchlist_operation = "view"
                    break
        
        if not state.watchlist_operation:
            for pattern in watched_patterns:
                match = re.search(pattern, message_lower)
                if match:
                    state.watchlist_operation = "mark_watched"
                    state.watchlist_target = match.group(1).strip()
                    break
        
        if not state.watchlist_operation:
            for pattern in remove_patterns:
                match = re.search(pattern, message_lower)
                if match:
                    state.watchlist_operation = "remove"
                    state.watchlist_target = match.group(1).strip()
                    break
        
        # If no specific operation detected, default based on intent
        if not state.watchlist_operation:
            if state.intent == "watchlist_add":
                state.watchlist_operation = "add"
                # Try to extract title from the full message
                title_match = re.search(r'(?:add|watchlist|save)\s+(.+)', message_lower)
                if title_match:
                    state.watchlist_target = title_match.group(1).strip()
            elif state.intent == "watchlist_view":
                state.watchlist_operation = "view"
            else:
                state.watchlist_operation = "view"  # Default to view
        
        logger.info(f"Watchlist operation: {state.watchlist_operation}, target: {state.watchlist_target}")