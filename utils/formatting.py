"""Response formatting utilities for the Movie Recommendation Agent."""

from typing import List, Dict, Any, Optional
from db.models import ContentItem, UserWatchlistItem
import json


def format_content_recommendation(
    content: Any,
    match_reason: Optional[str] = None
) -> str:
    """Format a single content item as a recommendation."""

    def _value(obj: Any, key: str, default: Any = None) -> Any:
        if isinstance(obj, dict):
            return obj.get(key, default)
        return getattr(obj, key, default)
    
    # Format duration
    time_minutes = _value(content, "time_minutes")
    if time_minutes:
        hours = time_minutes // 60
        minutes = time_minutes % 60
        if hours > 0:
            duration = f"{hours}h {minutes}m" if minutes > 0 else f"{hours}h"
        else:
            duration = f"{minutes}m"
    else:
        duration = "Duration not specified"
    
    # Format seasons/episodes info
    series_info = ""
    content_type = _value(content, "content_type", "")
    seasons = _value(content, "seasons")
    episodes = _value(content, "episodes")
    if content_type in ["show"] and seasons:
        if episodes:
            series_info = f" ({seasons} seasons, {episodes} episodes)"
        else:
            series_info = f" ({seasons} seasons)"
    
    # Build the formatted recommendation
    title = _value(content, "title", "Unknown title")
    genre = _value(content, "genre", "Unknown")
    mood = _value(content, "mood", "Unknown")
    intensity = _value(content, "intensity", "Unknown")
    platform = _value(content, "platform", "Unknown")
    language = _value(content, "language", "Unknown")
    brief = _value(content, "brief", "No description available")
    avg_vote = _value(content, "avg_vote")
    vote_count = _value(content, "vote_count")
    offers = _value(content, "offers", []) or []

    recommendation = f"🎬 **{title}**{series_info}\n"
    recommendation += f"📺 Type: {str(content_type).title()}\n"
    recommendation += f"🎭 Genre: {genre}\n"
    recommendation += f"🎯 Mood: {mood}\n"
    recommendation += f"⏱️ Time: {duration} ({intensity} watch)\n"
    recommendation += f"📱 Platform: {platform}\n"
    recommendation += f"🗣️ Language: {language}\n"
    if avg_vote is not None:
        votes_text = f" ({vote_count} votes)" if vote_count else ""
        recommendation += f"⭐ IMDb/Rating: {avg_vote}{votes_text}\n"
    recommendation += f"📝 Brief: {brief}\n"

    if offers:
        normalized = []
        for offer in offers[:5]:
            provider = offer.get("provider_name", "Unknown")
            monetization = str(offer.get("monetization_type", "flatrate")).lower()
            link = offer.get("offer_url")
            price = offer.get("price")
            currency = offer.get("currency")
            price_text = f" ({price} {currency})" if price and currency else ""
            normalized.append(
                f"{provider} [{monetization}]{price_text}{' - ' + link if link else ''}"
            )
        recommendation += "🔗 Availability: " + "; ".join(normalized) + "\n"
    
    if match_reason:
        recommendation += f"✨ Why this matches: {match_reason}\n"
    
    return recommendation


def format_recommendation_response(
    recommendations: List[Dict[str, Any]],
    user_query: str
) -> str:
    """Format multiple recommendations into a complete response."""
    
    if not recommendations:
        return "Sorry, I couldn't find any recommendations matching your preferences. Try adjusting your criteria or asking for something different! 🤔"
    
    response = f"Here are my top recommendations for you:\n\n"
    
    for i, rec in enumerate(recommendations, 1):
        content = rec.get('content')
        match_reason = rec.get('match_reason')
        
        if content:
            response += f"**{i}. {format_content_recommendation(content, match_reason)}**\n"
            response += "---\n\n"
    
    # Add watchlist offer
    response += "Would you like me to add any of these to your watchlist? Just say 'Add [title] to watchlist'! 📝"
    
    return response


def format_watchlist_display(watchlist_items: List[UserWatchlistItem]) -> str:
    """Format user's watchlist for display."""
    
    if not watchlist_items:
        return "Your watchlist is empty! 📝\n\nStart adding movies and shows by saying 'Add [title] to watchlist' or ask for recommendations!"
    
    response = f"📝 **Your Watchlist** ({len(watchlist_items)} items)\n\n"
    
    for i, item in enumerate(watchlist_items, 1):
        content = item.content_item
        status_icon = "✅" if item.watched_status else "⏳"
        source_icon = "🤖" if item.added_via == "recommendation" else "👤"
        
        # Format duration
        if content.time_minutes:
            hours = content.time_minutes // 60
            minutes = content.time_minutes % 60
            if hours > 0:
                duration = f"{hours}h {minutes}m" if minutes > 0 else f"{hours}h"
            else:
                duration = f"{minutes}m"
        else:
            duration = "Duration unknown"
        
        response += f"{i}. {status_icon} **{content.title}** {source_icon}\n"
        response += f"   📺 {content.content_type.title()} | {content.genre} | {duration}\n"
        response += f"   📱 {content.platform}\n"
        
        if item.user_rating:
            response += f"   ⭐ Your rating: {item.user_rating}/5\n"
        
        if item.notes:
            response += f"   📄 Notes: {item.notes}\n"
        
        response += f"   📅 Added: {item.date_added.strftime('%b %d, %Y')}\n\n"
    
    response += "💡 **Commands:**\n"
    response += "• 'Mark [title] as watched'\n"
    response += "• 'Remove [title] from watchlist'\n"
    response += "• 'Recommend something from my watchlist'"
    
    return response


def format_watchlist_confirmation(
    content_title: str,
    action: str,
    success: bool = True
) -> str:
    """Format watchlist action confirmation."""
    
    if not success:
        return f"❌ Sorry, I couldn't {action} '{content_title}'. Please check the title and try again."
    
    if action == "add":
        return f"✅ Added '{content_title}' to your watchlist!"
    elif action == "remove":
        return f"✅ Removed '{content_title}' from your watchlist."
    elif action == "mark_watched":
        return f"✅ Marked '{content_title}' as watched!"
    else:
        return f"✅ Updated '{content_title}' in your watchlist."


def format_error_response(error_message: str) -> str:
    """Format error responses in a user-friendly way."""
    
    error_responses = {
        "no_content_found": "🤔 I couldn't find any content matching that title. Could you try a different spelling or give me more details?",
        "already_in_watchlist": "📝 That item is already in your watchlist!",
        "not_in_watchlist": "📝 I don't see that item in your watchlist. Use 'Show my watchlist' to see what's there.",
        "parsing_error": "🤔 I didn't quite understand that. Could you rephrase your request? For example: 'I want a funny movie' or 'Add Inception to watchlist'",
        "api_error": "⚠️ I'm having trouble processing your request right now. Please try again in a moment.",
        "general_error": "😅 Something went wrong on my end. Please try again!"
    }
    
    return error_responses.get(error_message, error_responses["general_error"])


def extract_json_from_text(text: str) -> Optional[Dict[str, Any]]:
    """Extract JSON from text that might contain other content."""
    
    # Try to find JSON in the text
    try:
        # Look for text between curly braces
        start = text.find('{')
        if start == -1:
            return None
        
        # Find the matching closing brace
        brace_count = 0
        end = start
        for i in range(start, len(text)):
            if text[i] == '{':
                brace_count += 1
            elif text[i] == '}':
                brace_count -= 1
                if brace_count == 0:
                    end = i + 1
                    break
        
        if end > start:
            json_str = text[start:end]
            return json.loads(json_str)
    
    except (json.JSONDecodeError, ValueError):
        pass
    
    return None


def format_user_constraints(constraints: Dict[str, Any]) -> str:
    """Format user constraints for display or logging."""
    
    formatted_parts = []
    
    if constraints.get('content_type'):
        formatted_parts.append(f"Type: {constraints['content_type']}")
    
    if constraints.get('genre'):
        genres = constraints['genre'] if isinstance(constraints['genre'], list) else [constraints['genre']]
        formatted_parts.append(f"Genre: {', '.join(genres)}")
    
    if constraints.get('mood'):
        formatted_parts.append(f"Mood: {constraints['mood']}")
    
    if constraints.get('time_max'):
        formatted_parts.append(f"Max time: {constraints['time_max']} mins")
    
    if constraints.get('platforms'):
        platforms = constraints['platforms'] if isinstance(constraints['platforms'], list) else [constraints['platforms']]
        formatted_parts.append(f"Platforms: {', '.join(platforms)}")
    
    if constraints.get('language'):
        languages = constraints['language'] if isinstance(constraints['language'], list) else [constraints['language']]
        formatted_parts.append(f"Languages: {', '.join(languages)}")
    
    if constraints.get('context'):
        formatted_parts.append(f"Context: {constraints['context']}")
    
    return " | ".join(formatted_parts) if formatted_parts else "No specific constraints"