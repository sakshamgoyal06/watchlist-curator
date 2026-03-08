from agents.parser_agent import QueryParserAgent


def test_parser_normalizes_genres_platform_and_intent_flags():
    agent = QueryParserAgent()
    constraints = {
        "genre": ["crime drama", "science fiction"],
        "platforms": ["prime video india"],
        "language": ["english"],
        "monetization_preference": "flatrate",
    }
    message = "I want something completely different, indie and life changing."

    normalized = agent._normalize_constraints(constraints, message)

    assert "crime" in normalized["genre"]
    assert "drama" in normalized["genre"]
    assert "sci-fi" in normalized["genre"]
    assert normalized["platforms"] == ["Amazon Prime Video"]
    assert normalized["language"] == ["English"]
    assert normalized["novelty_intent"] is True
    assert normalized["indie_intent"] is True
    assert normalized["transformative_intent"] is True


def test_parser_infers_non_english_from_query_text():
    agent = QueryParserAgent()
    constraints = {"genre": ["drama"]}
    message = "Suggest a different language movie for me."

    normalized = agent._normalize_constraints(constraints, message)

    assert normalized["language"] == ["Non-English"]


def test_monetization_parser_does_not_false_match_well_known():
    agent = QueryParserAgent()
    preference = agent._extract_monetization_preference(
        "Recommend well known thriller movies with good ratings."
    )
    assert preference == "any"


def test_parser_extracts_hindi_language_from_message_text():
    agent = QueryParserAgent()
    constraints = {"genre": ["drama"]}
    message = "Recommend a good hindi drama."
    normalized = agent._normalize_constraints(constraints, message)
    assert "Hindi" in normalized["language"]
