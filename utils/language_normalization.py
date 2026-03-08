"""Language normalization helpers for ingestion and retrieval."""

from __future__ import annotations

from typing import Optional, Set


_LANGUAGE_ALIASES = {
    "english": {"en", "eng", "english"},
    "hindi": {"hi", "hin", "hindi"},
    "korean": {"ko", "kor", "korean"},
    "spanish": {"es", "spa", "spanish"},
    "french": {"fr", "fra", "french"},
    "japanese": {"ja", "jpn", "japanese"},
    "tamil": {"ta", "tam", "tamil"},
    "telugu": {"te", "tel", "telugu"},
}

_CANONICAL_DISPLAY = {
    "english": "English",
    "hindi": "Hindi",
    "korean": "Korean",
    "spanish": "Spanish",
    "french": "French",
    "japanese": "Japanese",
    "tamil": "Tamil",
    "telugu": "Telugu",
}

_ISO_639_1_TO_CANONICAL = {
    "en": "english",
    "hi": "hindi",
    "ko": "korean",
    "es": "spanish",
    "fr": "french",
    "ja": "japanese",
    "ta": "tamil",
    "te": "telugu",
    "de": "german",
    "it": "italian",
    "ru": "russian",
    "zh": "chinese",
    "ar": "arabic",
    "pt": "portuguese",
    "nl": "dutch",
    "tr": "turkish",
    "sv": "swedish",
    "no": "norwegian",
    "da": "danish",
    "fi": "finnish",
    "pl": "polish",
    "cs": "czech",
    "el": "greek",
    "he": "hebrew",
    "th": "thai",
    "id": "indonesian",
    "vi": "vietnamese",
    "uk": "ukrainian",
}

_CANONICAL_DISPLAY.update(
    {
        "german": "German",
        "italian": "Italian",
        "russian": "Russian",
        "chinese": "Chinese",
        "arabic": "Arabic",
        "portuguese": "Portuguese",
        "dutch": "Dutch",
        "turkish": "Turkish",
        "swedish": "Swedish",
        "norwegian": "Norwegian",
        "danish": "Danish",
        "finnish": "Finnish",
        "polish": "Polish",
        "czech": "Czech",
        "greek": "Greek",
        "hebrew": "Hebrew",
        "thai": "Thai",
        "indonesian": "Indonesian",
        "vietnamese": "Vietnamese",
        "ukrainian": "Ukrainian",
    }
)


def canonical_language_key(value: Optional[str]) -> str:
    """Normalize a language value into a canonical lowercase key."""
    raw = str(value or "").strip().lower()
    if not raw:
        return "unknown"
    if len(raw) == 2 and raw in _ISO_639_1_TO_CANONICAL:
        return _ISO_639_1_TO_CANONICAL[raw]
    for canonical, aliases in _LANGUAGE_ALIASES.items():
        if raw == canonical or raw in aliases:
            return canonical
    return raw


def normalize_language_display(value: Optional[str]) -> str:
    """Normalize language text for storage and display."""
    key = canonical_language_key(value)
    return _CANONICAL_DISPLAY.get(key, key.title() if key != "unknown" else "Unknown")


def expand_language_aliases(value: Optional[str]) -> Set[str]:
    """Return aliases used for fuzzy language matching in queries."""
    key = canonical_language_key(value)
    aliases = set(_LANGUAGE_ALIASES.get(key, {key}))
    aliases.add(key)
    return {alias.lower() for alias in aliases}
