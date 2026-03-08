# Watchlist Curator: Final Architecture

## 1) System overview

Watchlist Curator is a WhatsApp-first recommendation assistant built on a modular agent pipeline.
It combines:

- LLM-based query understanding,
- deterministic retrieval and ranking,
- long-term feedback memory,
- large-scale catalog ingestion and enrichment,
- provider availability + fallback link discovery,
- full chat transcript logging for observability.

The current working state is optimized for high catalog scale and stable first-cut recommendation quality.

## 2) High-level runtime flow

```mermaid
flowchart TD
    inbound[WhatsAppWebhookInbound] --> orchestrator[MovieRecommendationOrchestrator]
    orchestrator --> parser[QueryParserAgent]
    parser --> retrieval[RetrievalAgent]
    retrieval --> ranker[RecommendationAgentDeterministicScorer]
    ranker --> response[ResponseFormatterAndWatchlistOffer]
    response --> outbound[TwilioOutboundMessage]

    ranker --> recLog[RecommendationImpressionLog]
    inbound --> chatLog[ChatTranscriptLog]
    response --> chatLog
    recLog --> memory[UserMemoryAndFeedback]
    memory --> ranker
```

## 3) Data platform and schema

```mermaid
flowchart LR
    content[content_items] --> offers[content_offers]
    content --> reviews[content_reviews]
    users[user_memory] --> watchlist[user_watchlist]
    users --> feedback[user_feedback_events]
    users --> transcripts[chat_transcripts]
    feedback --> rankerUse[RankingDiversityAndPreferenceUse]
```

### Core tables

- `content_items`: canonical title node (`tmdb_id`, `imdb_id`, metadata, language, vote data, `content_origin`).
- `content_offers`: provider offers (`provider_name`, `monetization_type`, price/currency, offer link, active status).
- `content_reviews`: normalized review snippets and source metadata.
- `user_feedback_events`: accepted/removed/watched/recommended/rated style events for personalization and diversity control.
- `chat_transcripts`: full inbound/outbound message logs for debugging and quality analysis.

## 4) Agents and module responsibilities

### `agents/parser_agent.py`
- Detects intent (`recommendation`, watchlist actions, general).
- Extracts constraints (genre, language, platform, content type, time, monetization).
- Uses hybrid normalization:
  - explicit language extraction from raw text,
  - genre cleanup and alias handling,
  - novelty flags (`indie_intent`, `novelty_intent`, `transformative_intent`),
  - monetization parsing hardened with boundary-aware regex.

### `agents/retrieval_agent.py`
- Fetches candidates from DB with constraints.
- Pulls active offers for each candidate.
- Uses language relaxation fallback when strict language matching under-produces due to sparse metadata.
- Uses web fallback discovery only when internal catalog is insufficient.

### `agents/recommendation_agent.py`
- Main deterministic scorer and selector.
- Pipeline:
  - hard-constraint filtering with controlled relaxation,
  - diversity penalty with recency decay from impression history,
  - boosts for watchlist affinity and subscription availability,
  - indie/novelty-aware ranking behavior,
  - LLM used for shortlist selection support and explanation generation (not pure ranking authority).
- Logs recommendation impressions for future diversity balancing.

### `agents/memory_agent.py`
- Updates user preference vectors from interaction + explicit feedback.
- Derives watch patterns such as platform affinity and monetization tolerance.

### `agents/watchlist_agent.py`
- Handles add/remove/mark watched flows and logs explicit feedback events.

### `agents/discovery_fallback_agent.py`
- Guarded web-search fallback with provider-domain whitelist and confidence scoring.

### `agents/orchestrator.py`
- Creates runtime `AgentState`, injects DB session, executes agent flow graph.

## 5) Services and integrations

### Provider services
- `services/metadata_provider.py`: TMDB + Apple + YouTube metadata adapters.
- `services/availability_provider.py`: TMDB watch-provider offers and optional partner provider path.
- `services/ratings_provider.py`: ratings/reviews integration path (OMDb fallback + licensed route support).
- `services/catalog_sync_service.py`: per-title synchronized metadata/offers/reviews updates.

### Scale services
- `services/tmdb_export_ingestion_service.py`: bulk import from TMDB export dumps, checkpointed and resumable.
- `services/metadata_enrichment_service.py`: high-throughput enrichment for minimally populated rows.
  - Parallel fetch workers,
  - retry/backoff,
  - prioritized enrichment slices for key languages/platforms.

### Interface services
- `services/openai_service.py`: structured completion wrapper.
- `services/twilio_service.py`: outbound WhatsApp sending.

## 6) API and routes

- `app/main.py`: app bootstrap, DB init, router wiring.
- `routes/whatsapp.py`:
  - inbound Twilio webhook handler,
  - outbound message orchestration,
  - transcript logging,
  - debug transcript endpoint in debug mode.

## 7) Ranking and personalization model

```mermaid
flowchart TD
    constraints[ParsedConstraints] --> hardFilter[HardConstraintFilter]
    hardFilter --> relax[ControlledRelaxation]
    relax --> baseScore[BaseRelevanceScoring]
    history[RecentRecommendationHistory] --> diversity[DiversityDecayPenalty]
    watchlist[WatchlistAndFeedback] --> boosts[WatchlistAndSubscriptionBoosts]
    baseScore --> final[FinalScore]
    diversity --> final
    boosts --> final
    final --> shortlist[DiverseShortlist]
    shortlist --> llmReason[LLMReasoningLayer]
    llmReason --> topN[TopNRecommendations]
```

Key behavior:

- No permanent bans on repeated titles; repetition decays over time.
- Subscription-available and watchlist-aligned titles can still rank high.
- Novelty/indie intent actively reduces blockbuster dominance.

## 8) Configuration surface

`app/config.py` centralizes runtime tuning:

- retrieval/ranking knobs (`MAX_CANDIDATES`, diversity parameters, shortlist/exploration),
- integration keys (`TMDB`, `OMDB`, `YOUTUBE`, `OPENAI`, `TWILIO`),
- bulk ingestion and enrichment controls,
- enrichment prioritization (`METADATA_ENRICH_PRIORITY_LANGUAGES`, `METADATA_ENRICH_PRIORITY_PLATFORMS`).

Environment template is documented in `.env.example`.

## 9) Operational notes

- Current catalog is large-scale (`movie_bot.db`) with mixed enrichment depth.
- Metadata enrichment should continue in background; core recommendation pipeline is functional without blocking.
- WhatsApp responsiveness depends on Twilio quota and webhook uptime.

## 10) Final-state file map (primary)

- `agents/`
- `services/`
- `db/`
- `graph/`
- `routes/`
- `utils/`
- `app/`
- `bulk_ingest.py`
- `enrich_metadata.py`
- `tests/`

This is the consolidated final working architecture after cleanup and stabilization.

