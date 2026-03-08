"""Provider adapters for country-specific watch availability and monetization."""

from __future__ import annotations

from typing import Dict, Any, List, Optional
import logging
import requests

from app.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()


class AvailabilityProvider:
    """Interface for country/provider offer resolution."""

    def get_offers(self, tmdb_id: Optional[int], imdb_id: Optional[str], country_code: str = "IN", content_type: str = "movie") -> List[Dict[str, Any]]:
        raise NotImplementedError


class TMDBAvailabilityProvider(AvailabilityProvider):
    """TMDB watch-provider adapter."""

    def __init__(self):
        self.api_key = settings.tmdb_api_key
        self.base_url = settings.tmdb_base_url.rstrip("/")

    def get_offers(self, tmdb_id: Optional[int], imdb_id: Optional[str], country_code: str = "IN", content_type: str = "movie") -> List[Dict[str, Any]]:
        if not tmdb_id or not self.api_key:
            return []
        media_type = "tv" if content_type in {"show", "series", "tv"} else "movie"
        response = requests.get(
            f"{self.base_url}/{media_type}/{tmdb_id}/watch/providers",
            params={"api_key": self.api_key},
            timeout=12,
        )
        response.raise_for_status()
        payload = response.json()
        region = (payload.get("results") or {}).get(country_code.upper(), {})
        offers: List[Dict[str, Any]] = []

        for monetization_key in ("flatrate", "rent", "buy", "free", "ads"):
            for entry in region.get(monetization_key, []):
                offers.append(
                    {
                        "country_code": country_code.upper(),
                        "provider_name": entry.get("provider_name", "Unknown"),
                        "provider_id": entry.get("provider_id"),
                        "monetization_type": monetization_key,
                        "quality": None,
                        "price": None,
                        "currency": None,
                        "offer_url": region.get("link"),
                        "source": "tmdb",
                        "confidence": 0.92,
                    }
                )
        return offers


class JustWatchAvailabilityProvider(AvailabilityProvider):
    """Optional JustWatch partner API adapter (requires token/contract)."""

    def __init__(self):
        self.token = settings.justwatch_partner_token
        self.base_url = "https://apis.justwatch.com/contentpartner/v2/content"

    def get_offers(self, tmdb_id: Optional[int], imdb_id: Optional[str], country_code: str = "IN", content_type: str = "movie") -> List[Dict[str, Any]]:
        if not self.token:
            return []

        locale = "en_IN" if country_code.upper() == "IN" else "en_US"
        object_type = "show" if content_type in {"show", "series", "tv"} else "movie"
        query_id = tmdb_id or imdb_id
        id_type = "tmdb" if tmdb_id else "imdb"
        if not query_id:
            return []

        response = requests.get(
            f"{self.base_url}/offers/object_type/{object_type}/id_type/{id_type}/locale/{locale}",
            params={"token": self.token, "id": query_id},
            timeout=12,
        )
        response.raise_for_status()
        payload = response.json()
        offers: List[Dict[str, Any]] = []
        for entry in payload.get("offers", []):
            monetization = str(entry.get("monetization_type", "flatrate")).lower()
            offers.append(
                {
                    "country_code": country_code.upper(),
                    "provider_name": entry.get("package_short_name", "Unknown"),
                    "provider_id": entry.get("package_id"),
                    "monetization_type": monetization,
                    "quality": entry.get("presentation_type"),
                    "price": entry.get("retail_price"),
                    "currency": entry.get("currency"),
                    "offer_url": entry.get("urls", {}).get("standard_web") or payload.get("full_path"),
                    "source": "justwatch",
                    "confidence": 0.97,
                }
            )
        return offers


class CompositeAvailabilityProvider(AvailabilityProvider):
    """Combines TMDB + optional JustWatch partner offers."""

    def __init__(self, providers: Optional[List[AvailabilityProvider]] = None):
        self.providers = providers or [TMDBAvailabilityProvider(), JustWatchAvailabilityProvider()]

    def get_offers(self, tmdb_id: Optional[int], imdb_id: Optional[str], country_code: str = "IN", content_type: str = "movie") -> List[Dict[str, Any]]:
        all_offers: List[Dict[str, Any]] = []
        seen_keys = set()
        for provider in self.providers:
            try:
                offers = provider.get_offers(
                    tmdb_id=tmdb_id,
                    imdb_id=imdb_id,
                    country_code=country_code,
                    content_type=content_type,
                )
                for offer in offers:
                    key = (
                        offer.get("country_code"),
                        str(offer.get("provider_id")),
                        offer.get("provider_name"),
                        offer.get("monetization_type"),
                        offer.get("offer_url"),
                    )
                    if key in seen_keys:
                        continue
                    seen_keys.add(key)
                    all_offers.append(offer)
            except Exception as exc:
                logger.warning("Availability provider %s failed: %s", provider.__class__.__name__, exc)
        return all_offers
