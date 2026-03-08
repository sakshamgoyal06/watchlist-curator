import pytest

from agents.recommendation_agent import RecommendationAgent
from graph.state import AgentState


class DeterministicRecommendationAgent(RecommendationAgent):
    async def _generate_match_reasons(self, selected, original_query, constraints, relaxed_keys):
        return []

    def _build_diversity_penalties(self, state, constraints):
        return {}

    def _get_watchlist_ids(self, state):
        return set()


def test_score_candidate_applies_watchlist_boost_and_diversity_penalty():
    agent = RecommendationAgent()
    candidate = {
        "id": 101,
        "title": "Sample",
        "genre": "Drama, Crime",
        "language": "English",
        "platform": "Unknown",
        "offers": [{"provider_name": "Netflix", "monetization_type": "flatrate"}],
        "avg_vote": 8.5,
        "time_minutes": 110,
    }
    constraints = {"genre": ["drama"], "language": ["english"], "monetization_preference": "flatrate"}
    prefs = {"preferred_platforms": ["Netflix"]}

    baseline = agent._score_candidate(candidate, constraints, prefs, diversity_penalty=0.0, watchlist_ids=set())
    boosted = agent._score_candidate(candidate, constraints, prefs, diversity_penalty=0.0, watchlist_ids={101})
    penalized = agent._score_candidate(candidate, constraints, prefs, diversity_penalty=1.0, watchlist_ids=set())

    assert boosted["score"] > baseline["score"]
    assert penalized["score"] < baseline["score"]


@pytest.mark.asyncio
async def test_deterministic_ranking_prefers_non_penalized_candidate():
    agent = DeterministicRecommendationAgent()
    state = AgentState(user_id="u1", message="recommend anything")

    candidates = [
        {
            "id": 1,
            "title": "Repeat Hit",
            "content_type": "movie",
            "genre": "Drama",
            "mood": "neutral",
            "time_minutes": 100,
            "intensity": "light",
            "platform": "Unknown",
            "language": "English",
            "avg_vote": 9.0,
            "vote_count": 10000,
            "offers": [{"provider_name": "Netflix", "monetization_type": "flatrate"}],
        },
        {
            "id": 2,
            "title": "Fresh Pick",
            "content_type": "movie",
            "genre": "Drama",
            "mood": "neutral",
            "time_minutes": 105,
            "intensity": "light",
            "platform": "Unknown",
            "language": "English",
            "avg_vote": 8.4,
            "vote_count": 5000,
            "offers": [{"provider_name": "Netflix", "monetization_type": "flatrate"}],
        },
    ]

    # Apply a manual diversity penalty by monkeypatching the scorer entry path.
    original_builder = agent._build_diversity_penalties
    agent._build_diversity_penalties = lambda _state, _constraints: {1: 1.5, 2: 0.0}
    try:
        recommendations = await agent._generate_recommendations(
            candidates=candidates,
            constraints={"monetization_preference": "flatrate"},
            user_preferences={},
            original_query="recommend anything",
            state=state,
        )
    finally:
        agent._build_diversity_penalties = original_builder

    assert recommendations
    assert recommendations[0]["content"]["title"] == "Fresh Pick"


@pytest.mark.asyncio
async def test_language_constraint_relaxes_when_pool_is_empty():
    agent = DeterministicRecommendationAgent()
    state = AgentState(user_id="u1", message="recommend hindi movies")
    candidates = [
        {
            "id": 10,
            "title": "English Movie",
            "content_type": "movie",
            "genre": "Drama",
            "mood": "neutral",
            "time_minutes": 100,
            "intensity": "light",
            "platform": "Unknown",
            "language": "English",
            "avg_vote": 7.0,
            "vote_count": 1200,
            "offers": [],
        }
    ]
    recommendations = await agent._generate_recommendations(
        candidates=candidates,
        constraints={"language": ["Hindi"], "monetization_preference": "any"},
        user_preferences={},
        original_query=state.message,
        state=state,
    )
    assert recommendations
    assert state.language_fallback_used is True


def test_indie_intent_downranks_mainstream_blockbuster():
    agent = RecommendationAgent()
    constraints = {"indie_intent": True, "monetization_preference": "any"}

    mainstream = {
        "id": 1,
        "title": "Inception",
        "genre": "Action, Sci-Fi",
        "language": "English",
        "platform": "Unknown",
        "tags": "",
        "offers": [],
        "avg_vote": 8.8,
        "vote_count": 2000000,
        "time_minutes": 140,
    }
    indie = {
        "id": 2,
        "title": "Indie Gem",
        "genre": "Drama, Indie",
        "language": "English",
        "platform": "Unknown",
        "tags": "offbeat, indie",
        "offers": [],
        "avg_vote": 7.2,
        "vote_count": 4000,
        "time_minutes": 102,
    }

    mainstream_score = agent._score_candidate(
        mainstream,
        constraints,
        {},
        diversity_penalty=0.0,
        watchlist_ids=set(),
    )["score"]
    indie_score = agent._score_candidate(
        indie,
        constraints,
        {},
        diversity_penalty=0.0,
        watchlist_ids=set(),
    )["score"]
    assert indie_score > mainstream_score
