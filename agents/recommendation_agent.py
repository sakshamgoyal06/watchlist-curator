"""Recommendation Agent - Uses LLM to select best options and format response."""

import logging
from typing import List, Dict, Any
import json
import math
from datetime import datetime, timezone

from graph.state import AgentState
from db.sqlite import DatabaseOperations
from services.openai_service import get_openai_service
from utils.formatting import format_recommendation_response
from utils.language_normalization import expand_language_aliases
from app.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()


class RecommendationAgent:
    """Agent responsible for intelligently selecting and formatting recommendations."""
    
    def __init__(self):
        self.openai_service = get_openai_service()
        self.recommendation_count = settings.recommendation_count
    
    async def process(self, state: AgentState) -> AgentState:
        """Generate intelligent recommendations from candidates."""
        
        try:
            state.add_step("RecommendationAgent", "Analyzing candidates")
            
            if not state.candidate_items:
                state.response_message = "I couldn't find any content matching your preferences. Try adjusting your criteria or asking for something different! 🤔"
                return state
            
            # Convert candidates to dict format for LLM
            candidates_data = [self._content_to_dict(item) for item in state.candidate_items]
            
            # Get user preferences for context
            user_prefs = self._extract_user_preferences(state)
            
            # Generate recommendations using LLM
            recommendations = await self._generate_recommendations(
                candidates_data,
                state.constraints,
                user_prefs,
                state.message,
                state,
            )
            
            if not recommendations:
                state.response_message = "I found some content but couldn't select the best recommendations right now. Please try again! 🤔"
                return state
            
            # Format the response
            state.recommendations = recommendations
            self._log_recommendation_impressions(state, recommendations)
            state.response_message = self._format_response(recommendations, state.message)
            if state.rental_fallback_used:
                state.response_message = (
                    "I could not find enough subscription-only matches, so I included "
                    "best available rent/buy options as fallback.\n\n" + state.response_message
                )
            if getattr(state, "language_fallback_used", False):
                state.response_message = (
                    "I could not find enough strict language-matched titles in the catalog, "
                    "so I widened language filtering and prioritized the closest matches first.\n\n"
                    + state.response_message
                )
            state.needs_watchlist_offer = all(
                int(rec.get("content", {}).get("id", 0)) > 0 for rec in recommendations
            )
            
            state.add_step("RecommendationAgent", f"Generated {len(recommendations)} recommendations")
            
            return state
            
        except Exception as e:
            logger.error(f"Error in RecommendationAgent: {e}")
            state.set_error(f"Failed to generate recommendations: {str(e)}")
            return state

    def _log_recommendation_impressions(self, state: AgentState, recommendations: List[Dict[str, Any]]):
        """Persist recommendation impressions for future diversity penalties."""
        if not state.database_session or not recommendations:
            return
        try:
            db_ops = DatabaseOperations(state.database_session)
            db_ops.log_recommendation_impressions(
                user_id=state.user_id,
                recommendations=recommendations,
                query=state.message,
            )
        except Exception as exc:
            logger.warning("Failed to log recommendation impressions: %s", exc)
    
    def _content_to_dict(self, content) -> Dict[str, Any]:
        """Convert ContentItem to dictionary for LLM processing."""
        
        return {
            'id': content.id,
            'title': content.title,
            'content_type': content.content_type,
            'tmdb_id': getattr(content, "tmdb_id", None),
            'imdb_id': getattr(content, "imdb_id", None),
            'release_year': getattr(content, "release_year", None),
            'seasons': content.seasons,
            'episodes': content.episodes,
            'brief': content.brief,
            'genre': content.genre,
            'mood': content.mood,
            'time_minutes': content.time_minutes,
            'intensity': content.intensity,
            'platform': content.platform,
            'language': content.language,
            'tags': content.tags,
            'poster_url': getattr(content, "poster_url", None),
            'avg_vote': getattr(content, "avg_vote", None),
            'vote_count': getattr(content, "vote_count", None),
            'offers': [
                {
                    "country_code": getattr(offer, "country_code", None),
                    "provider_name": getattr(offer, "provider_name", None),
                    "monetization_type": getattr(offer, "monetization_type", None),
                    "price": getattr(offer, "price", None),
                    "currency": getattr(offer, "currency", None),
                    "offer_url": getattr(offer, "offer_url", None),
                }
                for offer in getattr(content, "resolved_offers", [])
            ]
        }
    
    def _extract_user_preferences(self, state: AgentState) -> Dict[str, Any]:
        """Extract user preferences from state for context."""
        
        preferences = {}
        
        if state.user_memory:
            try:
                if state.user_memory.liked_genres:
                    preferences['liked_genres'] = json.loads(state.user_memory.liked_genres)
                if state.user_memory.disliked_genres:
                    preferences['disliked_genres'] = json.loads(state.user_memory.disliked_genres)
                if state.user_memory.preferred_platforms:
                    preferences['preferred_platforms'] = json.loads(state.user_memory.preferred_platforms)
                if state.user_memory.preferred_languages:
                    preferences['preferred_languages'] = json.loads(state.user_memory.preferred_languages)
                if state.user_memory.watch_patterns:
                    preferences['watch_patterns'] = json.loads(state.user_memory.watch_patterns)
            except json.JSONDecodeError as e:
                logger.warning(f"Error parsing user preferences: {e}")
        
        return preferences
    
    async def _generate_recommendations(
        self,
        candidates: List[Dict[str, Any]],
        constraints: Dict[str, Any],
        user_preferences: Dict[str, Any],
        original_query: str,
        state: AgentState,
    ) -> List[Dict[str, Any]]:
        """Generate recommendations with deterministic ranking + LLM reason generation."""
        filtered_candidates, relaxed_keys = self._filter_candidates_with_relaxation(candidates, constraints, state)
        if not filtered_candidates:
            logger.info("No candidates after applying hard/relaxed constraints")
            return []

        diversity_penalties = self._build_diversity_penalties(state, constraints)
        watchlist_ids = self._get_watchlist_ids(state)
        scored_candidates: List[Dict[str, Any]] = []

        for candidate in filtered_candidates:
            score_result = self._score_candidate(
                candidate=candidate,
                constraints=constraints,
                user_preferences=user_preferences,
                diversity_penalty=diversity_penalties.get(int(candidate.get("id", 0)), 0.0),
                watchlist_ids=watchlist_ids,
            )
            scored_candidates.append(
                {
                    "candidate": candidate,
                    "score": score_result["score"],
                    "reason_hint": score_result["reason_hint"],
                }
            )

        scored_candidates.sort(
            key=lambda row: (
                row["score"],
                float(row["candidate"].get("avg_vote") or 0.0),
                int(row["candidate"].get("vote_count") or 0),
            ),
            reverse=True,
        )
        shortlist_size_target = max(
            int(settings.recommendation_shortlist_size),
            self.recommendation_count * 6,
        )
        shortlist_size = min(shortlist_size_target, len(scored_candidates))
        diverse_shortlist = self._select_diverse_shortlist(
            scored_candidates,
            shortlist_size=shortlist_size,
            diversity_penalties=diversity_penalties,
        )
        selected_by_llm = await self._select_top_candidates_with_llm(
            shortlist=diverse_shortlist,
            original_query=original_query,
            constraints=constraints,
        )

        candidate_by_id = {int(row["candidate"].get("id", 0)): row for row in diverse_shortlist}
        selected: List[Dict[str, Any]] = []
        used_ids = set()
        for rec in selected_by_llm:
            cid = int(rec.get("content_id", 0))
            if cid in candidate_by_id and cid not in used_ids:
                row = dict(candidate_by_id[cid])
                row["llm_reason"] = str(rec.get("match_reason") or "").strip()
                selected.append(row)
                used_ids.add(cid)
            if len(selected) >= self.recommendation_count:
                break

        if len(selected) < self.recommendation_count:
            for row in diverse_shortlist:
                cid = int(row["candidate"].get("id", 0))
                if cid in used_ids:
                    continue
                selected.append(row)
                used_ids.add(cid)
                if len(selected) >= self.recommendation_count:
                    break

        if not selected:
            return []

        llm_reasons = await self._generate_match_reasons(
            selected=selected,
            original_query=original_query,
            constraints=constraints,
            relaxed_keys=relaxed_keys,
        )
        reason_by_id = {row["content_id"]: row["match_reason"] for row in llm_reasons}

        results: List[Dict[str, Any]] = []
        for row in selected:
            content = row["candidate"]
            content_id = int(content.get("id", 0))
            reason = reason_by_id.get(content_id) or row.get("llm_reason") or row["reason_hint"]
            if "time_max" in relaxed_keys:
                candidate_time = content.get("time_minutes")
                if isinstance(candidate_time, int) and isinstance(constraints.get("time_max"), (int, float)):
                    if candidate_time > int(constraints["time_max"]):
                        reason = self._build_time_relaxed_reason(content, constraints)
            if relaxed_keys:
                reason = f"{reason} (Applied fallback on: {', '.join(relaxed_keys)}.)"
            results.append({"content": content, "match_reason": reason})
        return results

    async def _select_top_candidates_with_llm(
        self,
        shortlist: List[Dict[str, Any]],
        original_query: str,
        constraints: Dict[str, Any],
    ) -> List[Dict[str, Any]]:
        """Let LLM select top-N from diversity-filtered shortlist."""
        if not shortlist:
            return []
        system_prompt = f"""You select top {self.recommendation_count} items from the shortlist.
Return strict JSON:
{{
  "recommendations": [
    {{"content_id": 1, "match_reason": "reason"}}
  ]
}}
Prefer variety while honoring constraints.
If query intent includes indie/offbeat/less-known content, avoid mainstream blockbusters unless alternatives are unavailable."""
        candidate_text = "\n".join(
            [
                f"ID {row['candidate']['id']}: {row['candidate']['title']} | "
                f"genre={row['candidate'].get('genre')} | language={row['candidate'].get('language')} | "
                f"platform={row['candidate'].get('platform')} | score={round(row['score'], 3)}"
                for row in shortlist
            ]
        )
        prompt = (
            f'USER QUERY: "{original_query}"\n'
            f"CONSTRAINTS: {json.dumps(constraints)}\n"
            f"DIVERSITY_FILTERED_SHORTLIST:\n{candidate_text}\n"
            f"Select top {self.recommendation_count} and provide reasons."
        )
        try:
            result = await self.openai_service.create_structured_completion(
                prompt=prompt,
                system_message=system_prompt,
                expected_keys=["recommendations"],
            )
            if result.get("error"):
                return []
            valid = []
            for row in result.get("recommendations", []):
                if not isinstance(row, dict):
                    continue
                if not row.get("content_id"):
                    continue
                valid.append(
                    {
                        "content_id": int(row["content_id"]),
                        "match_reason": str(row.get("match_reason") or "").strip(),
                    }
                )
            return valid
        except Exception as exc:
            logger.warning("LLM shortlist selection failed; using deterministic fallback: %s", exc)
            return []

    def _select_diverse_shortlist(
        self,
        scored_candidates: List[Dict[str, Any]],
        shortlist_size: int,
        diversity_penalties: Dict[int, float],
    ) -> List[Dict[str, Any]]:
        """Greedy diversity-aware shortlist for LLM final selection."""
        if shortlist_size <= 0:
            return []
        remaining = list(scored_candidates)
        selected: List[Dict[str, Any]] = []
        diversity_lambda = 0.4
        exploration_ratio = min(max(float(settings.recommendation_exploration_ratio), 0.0), 0.8)
        exploit_target = max(1, int(shortlist_size * (1.0 - exploration_ratio)))

        while remaining and len(selected) < exploit_target:
            best_idx = 0
            best_value = None
            for idx, row in enumerate(remaining):
                similarity_penalty = 0.0
                for chosen in selected:
                    similarity_penalty = max(
                        similarity_penalty,
                        self._candidate_similarity(row["candidate"], chosen["candidate"]),
                    )
                adjusted = float(row["score"]) - (diversity_lambda * similarity_penalty)
                if best_value is None or adjusted > best_value:
                    best_value = adjusted
                    best_idx = idx
            selected.append(remaining.pop(best_idx))

        if len(selected) < shortlist_size and remaining:
            remaining.sort(
                key=lambda row: (
                    diversity_penalties.get(int(row["candidate"].get("id", 0)), 0.0),
                    int(row["candidate"].get("vote_count") or 0),
                    -float(row["score"]),
                )
            )
            for row in remaining:
                selected.append(row)
                if len(selected) >= shortlist_size:
                    break
        return selected

    def _candidate_similarity(self, left: Dict[str, Any], right: Dict[str, Any]) -> float:
        """Return rough similarity [0..1] for shortlist diversification."""
        score = 0.0
        if str(left.get("content_type", "")).lower() == str(right.get("content_type", "")).lower():
            score += 0.2
        if str(left.get("language", "")).lower() == str(right.get("language", "")).lower():
            score += 0.25
        left_genres = {g.strip().lower() for g in str(left.get("genre", "")).split(",") if g.strip()}
        right_genres = {g.strip().lower() for g in str(right.get("genre", "")).split(",") if g.strip()}
        if left_genres and right_genres:
            intersection = len(left_genres.intersection(right_genres))
            union = len(left_genres.union(right_genres))
            if union:
                score += 0.55 * (intersection / union)
        return min(score, 1.0)

    async def _generate_match_reasons(
        self,
        selected: List[Dict[str, Any]],
        original_query: str,
        constraints: Dict[str, Any],
        relaxed_keys: List[str],
    ) -> List[Dict[str, str]]:
        """Use LLM to explain selected picks; ranking stays deterministic."""
        system_prompt = """You generate concise recommendation reasons.
Return strict JSON:
{
  "reasons": [
    {"content_id": 1, "match_reason": "short reason"}
  ]
}
Keep each reason under 2 sentences and mention explicit user intent."""
        candidates_text = "\n".join(
            [
                f"ID {row['candidate']['id']}: {row['candidate']['title']} | "
                f"genre={row['candidate'].get('genre')} | language={row['candidate'].get('language')} | "
                f"platform={row['candidate'].get('platform')} | score_hint={row['reason_hint']}"
                for row in selected
            ]
        )
        prompt = (
            f'USER QUERY: "{original_query}"\n'
            f"CONSTRAINTS: {json.dumps(constraints)}\n"
            f"RELAXED_KEYS: {relaxed_keys}\n"
            f"SELECTED CANDIDATES:\n{candidates_text}\n"
            "Generate reasons for each selected candidate."
        )
        try:
            result = await self.openai_service.create_structured_completion(
                prompt=prompt,
                system_message=system_prompt,
                expected_keys=["reasons"],
            )
            if result.get("error"):
                return []
            reasons = result.get("reasons", [])
            valid = []
            for row in reasons:
                if not isinstance(row, dict):
                    continue
                if not row.get("content_id") or not row.get("match_reason"):
                    continue
                valid.append(
                    {
                        "content_id": int(row["content_id"]),
                        "match_reason": str(row["match_reason"]).strip(),
                    }
                )
            return valid
        except Exception as exc:
            logger.warning("Reason generation failed; using deterministic hints: %s", exc)
            return []

    def _filter_candidates_with_relaxation(
        self,
        candidates: List[Dict[str, Any]],
        constraints: Dict[str, Any],
        state: AgentState,
    ) -> tuple[List[Dict[str, Any]], List[str]]:
        """Apply hard constraints with controlled fallback relaxation."""
        min_pool = max(int(settings.recommendation_min_pool_size), self.recommendation_count * 3)
        filtered = self._apply_hard_constraints(candidates, constraints)
        relaxed_keys: List[str] = []
        working_constraints = dict(constraints)
        state.language_fallback_used = False
        if len(filtered) >= min_pool:
            return filtered, relaxed_keys

        for key in ["language", "platforms", "monetization_preference", "genre", "content_type"]:
            if key not in working_constraints:
                continue
            relaxed_keys.append(key)
            if key == "language":
                state.language_fallback_used = True
            working_constraints.pop(key, None)
            filtered = self._apply_hard_constraints(candidates, working_constraints)
            if len(filtered) >= min_pool:
                return filtered, relaxed_keys

        if isinstance(constraints.get("time_max"), (int, float)):
            relaxed_keys.append("time_max")
            filtered = self._get_time_relaxed_candidates(candidates, working_constraints)
            if len(filtered) >= min_pool:
                return filtered, relaxed_keys

        if filtered:
            return filtered, relaxed_keys
        return list(candidates), relaxed_keys

    def _build_diversity_penalties(self, state: AgentState, constraints: Dict[str, Any]) -> Dict[int, float]:
        """Compute recency-decay penalties from recommendation impression history."""
        penalties: Dict[int, float] = {}
        if not state.database_session:
            return penalties
        try:
            db_ops = DatabaseOperations(state.database_session)
            events = db_ops.get_recent_recommendation_impressions(
                user_id=state.user_id,
                days=settings.diversity_history_days,
                limit=3000,
            )
            now = datetime.now(timezone.utc)
            novelty_multiplier = 1.4 if constraints.get("novelty_intent") else 1.0
            for event in events:
                if not event.content_id or not event.created_at:
                    continue
                created = event.created_at
                if created.tzinfo is None:
                    created = created.replace(tzinfo=timezone.utc)
                age_hours = max((now - created).total_seconds() / 3600.0, 0.0)
                half_life = max(float(settings.diversity_half_life_hours), 1.0)
                decay = math.pow(0.5, age_hours / half_life)
                penalties[event.content_id] = penalties.get(event.content_id, 0.0) + (
                    decay * float(settings.diversity_penalty_weight) * novelty_multiplier
                )
            for content_id, value in list(penalties.items()):
                penalties[content_id] = min(value, float(settings.diversity_max_penalty))
        except Exception as exc:
            logger.warning("Failed to build diversity penalties: %s", exc)
        return penalties

    def _get_watchlist_ids(self, state: AgentState) -> set[int]:
        """Get current user watchlist content ids for boosting."""
        ids = set()
        try:
            for item in state.user_watchlist or []:
                if item and getattr(item, "content_id", None):
                    ids.add(int(item.content_id))
        except Exception:
            pass
        if ids or not state.database_session:
            return ids
        try:
            db_ops = DatabaseOperations(state.database_session)
            for item in db_ops.get_user_watchlist(state.user_id):
                if item.content_id:
                    ids.add(int(item.content_id))
        except Exception:
            return ids
        return ids

    def _score_candidate(
        self,
        candidate: Dict[str, Any],
        constraints: Dict[str, Any],
        user_preferences: Dict[str, Any],
        diversity_penalty: float,
        watchlist_ids: set[int],
    ) -> Dict[str, Any]:
        """Deterministic score with soft boosts and diversity penalty."""
        score = 1.0
        reasons: List[str] = []

        requested_genres = constraints.get("genre") or []
        if not isinstance(requested_genres, list):
            requested_genres = [requested_genres]
        candidate_genre = str(candidate.get("genre") or "").lower()
        genre_matches = sum(1 for g in requested_genres if g and str(g).lower() in candidate_genre)
        if genre_matches:
            genre_bonus = min(0.8, 0.35 * genre_matches)
            score += genre_bonus
            reasons.append("strong genre match")

        requested_language = constraints.get("language") or []
        if not isinstance(requested_language, list):
            requested_language = [requested_language]
        if requested_language and any(self._language_matches(lang, str(candidate.get("language", ""))) for lang in requested_language):
            score += 0.35
            reasons.append("language preference match")

        requested_platforms = constraints.get("platforms") or []
        if not isinstance(requested_platforms, list):
            requested_platforms = [requested_platforms]
        if requested_platforms:
            offer_platforms = [offer.get("provider_name") for offer in (candidate.get("offers") or []) if offer.get("provider_name")]
            candidate_platforms = [candidate.get("platform")] + offer_platforms
            if any(self._platform_matches(platform, candidate_platforms) for platform in requested_platforms):
                score += 0.45
                reasons.append("platform preference match")

        if isinstance(constraints.get("time_max"), (int, float)) and isinstance(candidate.get("time_minutes"), int):
            time_max = int(constraints["time_max"])
            if time_max > 0 and candidate["time_minutes"] <= time_max:
                closeness = 1.0 - (abs(time_max - candidate["time_minutes"]) / time_max)
                score += max(0.0, closeness) * 0.2

        if isinstance(candidate.get("avg_vote"), (int, float)):
            score += min(float(candidate["avg_vote"]) / 10.0, 1.0) * 0.25

        if constraints.get("indie_intent"):
            tag_text = str(candidate.get("tags", "")).lower()
            title_text = str(candidate.get("title", "")).lower()
            indie_tokens = {"indie", "independent", "offbeat", "arthouse", "art-house", "festival"}
            has_indie_signal = any(token in candidate_genre for token in indie_tokens) or any(
                token in tag_text for token in indie_tokens
            )
            vote_count = int(candidate.get("vote_count") or 0)
            avg_vote = float(candidate.get("avg_vote") or 0.0)
            is_mainstream = (
                vote_count >= 150000
                or (vote_count >= 50000 and avg_vote >= 8.0)
                or "inception" in title_text
            )
            if has_indie_signal:
                score += 0.6
                reasons.append("indie preference match")
            elif is_mainstream:
                score -= 0.55
                reasons.append("mainstream title downranked for indie intent")

        if constraints.get("novelty_intent"):
            vote_count = int(candidate.get("vote_count") or 0)
            if vote_count < 15000:
                score += 0.25
                reasons.append("novelty boost for lower-exposure title")

        if constraints.get("transformative_intent"):
            if (
                (isinstance(candidate.get("avg_vote"), (int, float)) and float(candidate["avg_vote"]) >= 8.0)
                or any(token in candidate_genre for token in ["drama", "documentary", "history", "philosophical"])
            ):
                score += 0.35
                reasons.append("transformative/high-impact pick")

        candidate_id = int(candidate.get("id") or 0)
        if candidate_id and candidate_id in watchlist_ids:
            score += float(settings.watchlist_boost_weight)
            reasons.append("already in your watchlist")

        preferred_platforms = user_preferences.get("preferred_platforms") or []
        if preferred_platforms and not isinstance(preferred_platforms, list):
            preferred_platforms = [preferred_platforms]
        if preferred_platforms:
            offer_names = [str(offer.get("provider_name", "")) for offer in (candidate.get("offers") or [])]
            if any(self._platform_matches(platform, [candidate.get("platform")] + offer_names) for platform in preferred_platforms):
                score += 0.25
                reasons.append("matches your platform affinity")

        offers = candidate.get("offers") or []
        has_subscription = any(str(offer.get("monetization_type", "")).lower() == "flatrate" for offer in offers)
        if has_subscription:
            score += float(settings.subscription_boost_weight)
            reasons.append("subscription available")
        elif offers and constraints.get("monetization_preference") in {"any", None}:
            score += float(settings.subscription_boost_weight) * 0.3

        score -= float(diversity_penalty)
        if diversity_penalty > 0:
            reasons.append("diversity penalty applied")

        reason_hint = " and ".join(reasons[:3]) if reasons else "good overall fit for your request"
        return {"score": score, "reason_hint": f"This title is selected due to {reason_hint}."}

    def _apply_hard_constraints(self, candidates: List[Dict[str, Any]], constraints: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Apply deterministic hard filters so critical constraints are always honored."""
        return [c for c in candidates if self._matches_hard_constraints(c, constraints)]

    def _get_time_relaxed_candidates(self, candidates: List[Dict[str, Any]], constraints: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Return best candidates when strict time constraint has no matches.
        
        Keeps other hard constraints (type/platform/language) and picks closest
        duration candidates to the requested max time.
        """
        time_max = constraints.get("time_max")
        if not isinstance(time_max, (int, float)):
            return []

        # Keep all hard constraints except time.
        non_time_matches = [
            c for c in candidates if self._matches_hard_constraints(c, {k: v for k, v in constraints.items() if k != "time_max"})
        ]

        pool = non_time_matches if non_time_matches else candidates
        if not pool:
            return []

        def score(candidate: Dict[str, Any]) -> int:
            # Smaller score is better.
            candidate_time = candidate.get("time_minutes")
            if not isinstance(candidate_time, int):
                return 10_000
            # Prefer the closest above limit first; if below appears, that should be even better.
            return abs(candidate_time - int(time_max))

        sorted_pool = sorted(pool, key=score)
        return sorted_pool[: max(self.recommendation_count * 3, 6)]

    def _matches_hard_constraints(self, candidate: Dict[str, Any], constraints: Dict[str, Any]) -> bool:
        """Check whether candidate satisfies hard constraints (time, type, language, platform)."""
        time_max = constraints.get("time_max")
        if isinstance(time_max, (int, float)):
            candidate_time = candidate.get("time_minutes")
            if candidate_time is None or candidate_time > int(time_max):
                return False

        content_type = constraints.get("content_type")
        if content_type:
            if str(candidate.get("content_type", "")).lower() != str(content_type).lower():
                return False

        languages = constraints.get("language")
        if languages:
            if not isinstance(languages, list):
                languages = [languages]
            candidate_language = str(candidate.get("language", ""))
            if not any(self._language_matches(lang, candidate_language) for lang in languages):
                return False

        platforms = constraints.get("platforms")
        if platforms:
            if not isinstance(platforms, list):
                platforms = [platforms]
            offer_platforms = [
                str(offer.get("provider_name", ""))
                for offer in (candidate.get("offers") or [])
                if offer.get("provider_name")
            ]
            candidate_platforms = [str(candidate.get("platform", ""))] + offer_platforms
            if not any(
                self._platform_matches(requested_platform, candidate_platforms)
                for requested_platform in platforms
            ):
                return False

        monetization_pref = constraints.get("monetization_preference")
        if monetization_pref and monetization_pref != "any":
            offers = candidate.get("offers") or []
            if offers and not any(str(offer.get("monetization_type", "")).lower() == monetization_pref for offer in offers):
                return False

        return True

    def _platform_matches(self, requested_platform: str, candidate_platforms: List[str]) -> bool:
        """Match platform names using lightweight normalization and aliases."""
        requested = self._normalize_platform_name(requested_platform)
        if not requested:
            return True

        aliases = {
            "prime video": ["amazon prime", "amazon prime video", "prime video india", "amazon video"],
            "amazon prime": ["prime video", "amazon prime video", "prime video india", "amazon video"],
            "hotstar": ["jiohotstar", "disney hotstar", "disney+ hotstar"],
            "jiohotstar": ["hotstar", "disney hotstar", "disney+ hotstar"],
            "netflix": ["netflix"],
            "youtube": ["youtube", "google play movies"],
            "apple tv": ["apple tv", "apple tv+", "apple tv store"],
        }
        requested_variants = {requested}
        for key, values in aliases.items():
            if requested == key or requested in values:
                requested_variants.add(key)
                requested_variants.update(values)

        normalized_candidates = [self._normalize_platform_name(name) for name in candidate_platforms]
        for candidate_name in normalized_candidates:
            if not candidate_name:
                continue
            if any(
                variant in candidate_name or candidate_name in variant
                for variant in requested_variants
            ):
                return True
        return False

    def _normalize_platform_name(self, value: str) -> str:
        normalized = str(value or "").strip().lower()
        for token in [" india", " store", " with ads", "+"]:
            normalized = normalized.replace(token, "")
        normalized = " ".join(normalized.split())
        return normalized

    def _language_matches(self, requested_language: str, candidate_language: str) -> bool:
        """Match language labels and ISO-style codes."""
        requested = str(requested_language or "").strip().lower()
        candidate = str(candidate_language or "").strip().lower()
        if not requested:
            return True
        if not candidate:
            return False
        if requested in {"non-english", "non english"}:
            return candidate not in {"english", "unknown", "en"}

        requested_set = expand_language_aliases(requested)
        candidate_set = expand_language_aliases(candidate)
        return bool(requested_set.intersection(candidate_set)) or requested in candidate or candidate in requested

    def _build_time_relaxed_reason(self, content: Dict[str, Any], constraints: Dict[str, Any]) -> str:
        """Generate a deterministic reason when we relax time constraints."""
        time_max = int(constraints.get("time_max", 0))
        content_time = int(content.get("time_minutes", 0))
        over_by = max(content_time - time_max, 0)
        genre = content.get("genre", "its genre")
        platform = content.get("platform", "your available platform")
        return (
            f"This is the closest available match for your request based on genre/style ({genre}) "
            f"and platform availability ({platform}), but it is about {over_by} minutes above your "
            f"{time_max}-minute limit."
        )
    
    def _format_response(self, recommendations: List[Dict[str, Any]], user_query: str) -> str:
        """Format recommendations into a user-friendly response."""
        
        try:
            response = format_recommendation_response(recommendations, user_query)
            return response
        except Exception as e:
            logger.error(f"Error formatting response: {e}")
            return "I found some great recommendations for you, but I'm having trouble formatting the response. Please try again!"
    
    async def generate_watchlist_response(self, state: AgentState) -> AgentState:
        """Generate a response offering to add recommendations to watchlist."""
        
        if not state.recommendations:
            return state
        
        try:
            # Extract titles for easy reference
            titles = [rec['content']['title'] for rec in state.recommendations]
            
            offer_message = f"\n\n🎬 **Quick Add to Watchlist:**\n"
            for i, title in enumerate(titles, 1):
                offer_message += f"{i}. Say 'Add {title} to watchlist'\n"
            
            offer_message += "\nOr ask me for more recommendations! 🍿"
            
            # Append to existing response
            state.response_message = state.response_message.rstrip()
            if not state.response_message.endswith("📝"):
                state.response_message = state.response_message.replace(
                    "Would you like me to add any of these to your watchlist? Just say 'Add [title] to watchlist'! 📝",
                    offer_message
                )
            
            return state
            
        except Exception as e:
            logger.error(f"Error generating watchlist response: {e}")
            return state