"""Guarded web discovery fallback for missing availability data."""

from __future__ import annotations

from typing import List, Dict
from urllib.parse import quote, urlparse
import re
import requests
import logging

logger = logging.getLogger(__name__)


class DiscoveryFallbackAgent:
    """Searches trusted domains when catalog/provider APIs have low coverage."""

    WHITELISTED_DOMAINS = {
        "netflix.com",
        "primevideo.com",
        "amazon.in",
        "hotstar.com",
        "jiohotstar.com",
        "tv.apple.com",
        "youtube.com",
        "youtu.be",
        "justwatch.com",
    }

    PROVIDER_HINTS = {
        "netflix.com": ("Netflix", "flatrate"),
        "primevideo.com": ("Amazon Prime Video", "flatrate"),
        "amazon.in": ("Amazon", "rent"),
        "hotstar.com": ("Disney+ Hotstar", "flatrate"),
        "jiohotstar.com": ("Disney+ Hotstar", "flatrate"),
        "tv.apple.com": ("Apple TV", "rent"),
        "youtube.com": ("YouTube", "rent"),
        "youtu.be": ("YouTube", "rent"),
        "justwatch.com": ("JustWatch", "aggregator"),
    }

    def search_links(self, title: str, country_code: str = "IN", max_results: int = 5) -> List[Dict[str, str]]:
        """Search and filter links for a title using strict domain controls."""
        query = quote(f"{title} watch online {country_code} rent buy streaming")
        url = f"https://duckduckgo.com/html/?q={query}"
        response = requests.get(url, timeout=12, headers={"User-Agent": "Mozilla/5.0"})
        response.raise_for_status()

        hrefs = re.findall(r'href="(https?://[^"]+)"', response.text)
        candidates: List[Dict[str, str]] = []
        seen = set()
        for href in hrefs:
            parsed = urlparse(href)
            domain = parsed.netloc.lower().replace("www.", "")
            if not any(domain.endswith(allowed) for allowed in self.WHITELISTED_DOMAINS):
                continue

            key = (domain, href)
            if key in seen:
                continue
            seen.add(key)

            provider, monetization = self._provider_from_domain(domain)
            confidence = self._confidence_score(title, href, domain)
            candidates.append(
                {
                    "provider_name": provider,
                    "monetization_type": monetization,
                    "offer_url": href,
                    "source": "web_fallback",
                    "confidence": f"{confidence:.2f}",
                    "country_code": country_code.upper(),
                }
            )

        candidates.sort(key=lambda c: float(c["confidence"]), reverse=True)
        return candidates[:max_results]

    def _provider_from_domain(self, domain: str) -> tuple[str, str]:
        for key, value in self.PROVIDER_HINTS.items():
            if domain.endswith(key):
                return value
        return "Unknown", "aggregator"

    def _confidence_score(self, title: str, href: str, domain: str) -> float:
        title_tokens = [t for t in re.split(r"\W+", title.lower()) if t]
        href_l = href.lower()
        overlap = sum(1 for token in title_tokens if token in href_l)
        token_score = min(overlap / max(len(title_tokens), 1), 1.0)
        domain_score = 0.8 if any(domain.endswith(d) for d in self.WHITELISTED_DOMAINS) else 0.0
        return (0.6 * token_score) + (0.4 * domain_score)
