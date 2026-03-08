from agents.discovery_fallback_agent import DiscoveryFallbackAgent


class _MockResponse:
    def __init__(self, text: str):
        self.text = text

    def raise_for_status(self):
        return None


def test_web_fallback_filters_to_whitelisted_domains(monkeypatch):
    html = """
    <a href="https://www.netflix.com/title/12345">Netflix</a>
    <a href="https://malicious.example.com/fake">Bad</a>
    <a href="https://www.justwatch.com/in/movie/sample">JustWatch</a>
    """

    def _mock_get(*args, **kwargs):
        return _MockResponse(html)

    monkeypatch.setattr("agents.discovery_fallback_agent.requests.get", _mock_get)
    agent = DiscoveryFallbackAgent()
    results = agent.search_links("Sample", country_code="IN", max_results=10)

    assert len(results) == 2
    assert all(
        ("netflix.com" in r["offer_url"] or "justwatch.com" in r["offer_url"])
        for r in results
    )
    assert all(float(r["confidence"]) >= 0.3 for r in results)
