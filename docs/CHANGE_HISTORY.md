# Change History to Current Final State

## Phase 1: Foundation and ingestion architecture

- Designed official-first catalog strategy:
  - TMDB as primary canonical source,
  - OMDb and other adapters for supplemental ratings/metadata,
  - YouTube metadata path,
  - provider-offer model for monetization visibility.
- Extended schema to support:
  - canonical content IDs and richer metadata fields,
  - normalized offers and reviews,
  - feedback events and chat transcript persistence.
- Added migration-safe schema compatibility logic in SQLite layer.

## Phase 2: Catalog scale-up and pipeline tooling

- Added bulk ingestion from TMDB exports with checkpointing and resumability.
- Added metadata enrichment pipeline to hydrate sparse export rows with full details.
- Introduced batch controls and retry/backoff mechanics.
- Added CLI entry points:
  - `bulk_ingest.py`
  - `enrich_metadata.py`

## Phase 3: Retrieval and availability behavior

- Removed blocking country filter from primary retrieval path to improve recall.
- Added offer-aware monetization logic and rental fallback behavior.
- Added web fallback discovery agent with domain whitelisting and confidence checks.

## Phase 4: Parser and matching quality improvements

- Implemented comprehensive language normalization utility and ingestion-time normalization.
- Improved parser post-processing:
  - genre cleanup and alias normalization,
  - platform normalization,
  - language intent capture,
  - novelty/indie/transformative intent flags.
- Hardened monetization extraction to avoid false positives from substring collisions.

## Phase 5: Recommendation ranking modernization

- Shifted from LLM-only choice to deterministic ranking first, LLM explanation second.
- Added ranking components:
  - hard constraint matching with controlled relaxation,
  - watchlist/subscription boosts,
  - recency-decay diversity penalty from impression history,
  - shortlist diversification before final top-N.
- Increased candidate retrieval pool size and improved title spread.

## Phase 6: Feedback, memory, and observability

- Added explicit feedback signal logging (`accepted`, `removed`, `watched`, `recommended`, etc.).
- Added recommendation impression logging for repeat-rate control.
- Added full WhatsApp inbound/outbound transcript persistence and debug retrieval endpoint.
- Improved diagnostics around real chat sessions and failure analysis.

## Phase 7: Performance and reliability hardening

- Parallelized metadata enrichment fetches with configurable worker count.
- Reduced redundant upstream API calls by consolidating payload fetches.
- Added retry handling for transient TMDB failures (`429`, `5xx`).
- Improved startup and deployment flow for local server + ngrok + Twilio.

## Phase 8: First-cut quality stabilization

- Fixed first-cut issues where:
  - language-specific asks could miss on initial pass due to sparse metadata,
  - indie/less-known asks could still surface blockbuster picks.
- Added:
  - language fallback transparency and stronger language-intent handling,
  - indie intent mainstream downranking and novelty boosts,
  - targeted regression tests for these scenarios.

## Cleanup and final consolidation (current step)

- Removed one-off debugging and temporary benchmark scripts.
- Removed transient cache/checkpoint artifacts from the project tree.
- Removed project plan artifacts.
- Preserved core production modules, ingestion pipelines, settings, and tests as final working state.

## Current final state summary

- Working modular recommendation system with:
  - scalable ingestion/enrichment,
  - offer- and monetization-aware retrieval,
  - deterministic + diversified ranking,
  - feedback-driven personalization,
  - transcript-backed observability.
- Documentation now includes:
  - architecture master document (with diagrams),
  - this change-history master document.

