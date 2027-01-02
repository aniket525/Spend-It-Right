"""Unified Unseen Creator Discovery Engine.

Coordinates:
  Query Generation -> Internal + External Discovery (TTL cached) -> Validation
  -> Deduplication / EXISTING vs UNSEEN Classification -> Cold-Start Prediction
  -> Unified Ranking -> Budget-Aware Combination Planning.
"""

from __future__ import annotations

import hashlib
import json
import time
from typing import Any

from .deduplicator import CreatorDeduplicator
from .providers import DiscoveryProviderError, InternalDatasetProvider, YouTubeDataAPIProvider
from .query_generator import generate_discovery_queries
from .ranker import score_and_rank_creators
from .validator_and_predictor import validate_and_predict_creator


class UnseenCreatorDiscoveryEngine:
    """Orchestrates campaign-aware creator discovery without modifying frozen datasets or models."""

    def __init__(
        self,
        internal_provider: InternalDatasetProvider,
        external_provider: Any | None = None,
        cache_ttl_sec: int = 900,
    ):
        self.internal_provider = internal_provider
        self.external_provider = external_provider if external_provider is not None else YouTubeDataAPIProvider()
        self.cache_ttl_sec = cache_ttl_sec
        self._cache: dict[str, tuple[float, list[dict[str, Any]]]] = {}

    def _query_hash(self, campaign_input: dict[str, Any], queries: list[str]) -> str:
        payload = json.dumps({
            "domain": campaign_input.get("domain", ""),
            "subdomain": campaign_input.get("subdomain", ""),
            "topics": sorted(str(t).lower() for t in (campaign_input.get("topics") or [])),
            "location": campaign_input.get("target_location", "India"),
            "queries": queries,
        }, sort_keys=True)
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def discover_for_campaign(
        self,
        campaign_input: dict[str, Any],
        include_external: bool = True,
        refresh: bool = False,
        max_external_per_query: int = 5,
        min_relevance: float = 0.25,
        min_subscribers: int = 4000,
        ranking_weights: dict[str, float] | None = None,
    ) -> dict[str, Any]:
        queries = generate_discovery_queries(campaign_input)
        q_hash = self._query_hash(campaign_input, queries)

        internal_all = self.internal_provider.get_all_internal()
        dedup = CreatorDeduplicator(internal_all)

        external_raw: list[dict[str, Any]] = []
        provider_status = "ok"
        provider_error = ""
        cache_hit = False

        if include_external:
            now = time.time()
            cached = self._cache.get(q_hash)
            if cached and (not refresh) and (now - cached[0] < self.cache_ttl_sec):
                external_raw = cached[1]
                cache_hit = True
            else:
                try:
                    region = "IN" if "india" in str(campaign_input.get("target_location", "India")).lower() else "US"
                    external_raw = self.external_provider.discover(
                        queries=queries,
                        max_results_per_query=max_external_per_query,
                        region_code=region,
                        domain_hint=str(campaign_input.get("domain") or ""),
                    )
                    self._cache[q_hash] = (now, external_raw)
                except DiscoveryProviderError as exc:
                    provider_status = "degraded"
                    provider_error = str(exc)
                except Exception as exc:
                    provider_status = "degraded"
                    provider_error = f"External discovery unavailable: {type(exc).__name__}"

        merged, duplicates_removed = dedup.deduplicate_and_classify(internal_all, external_raw)

        evaluated = [validate_and_predict_creator(c, campaign_input, min_subscribers=min_subscribers) for c in merged]
        ranked_all = score_and_rank_creators(evaluated, weights=ranking_weights, min_relevance=0.0)
        relevant = [c for c in ranked_all if max(c["domain_relevance_score"], c["topic_relevance_score"]) >= min_relevance and c["validation_status"] != "rejected"]

        existing_disc = sum(1 for c in relevant if c["classification"] == "existing")
        unseen_disc = sum(1 for c in relevant if c["classification"] == "unseen")
        validated_cnt = sum(1 for c in relevant if c["validation_status"] == "validated")
        incomplete_cnt = sum(1 for c in relevant if c["validation_status"] == "incomplete")
        suspicious_cnt = sum(1 for c in relevant if c["validation_status"] == "suspicious")
        below_min_cnt = sum(1 for c in relevant if c.get("below_minimum_audience_threshold"))
        rejected_cnt = sum(1 for c in ranked_all if c["validation_status"] == "rejected")

        status_msg = ""
        if not relevant:
            status_msg = "No suitable creators found matching the campaign domain and topics."
        elif provider_status == "degraded":
            status_msg = f"External discovery degraded ({provider_error}); showing validated internal matches only."

        return {
            "query_hash": q_hash,
            "campaign_name": campaign_input.get("campaign_name", ""),
            "domain": campaign_input.get("domain", ""),
            "queries": queries,
            "provider": getattr(self.external_provider, "name", "external") if include_external else "internal_only",
            "provider_status": provider_status,
            "provider_error": provider_error,
            "cache_hit": cache_hit,
            "message": status_msg,
            "summary": {
                "existing_discovered": existing_disc,
                "unseen_discovered": unseen_disc,
                "total_relevant": len(relevant),
                "validated_count": validated_cnt,
                "incomplete_count": incomplete_cnt,
                "suspicious_count": suspicious_cnt,
                "below_min_audience_count": below_min_cnt,
                "min_subscribers_threshold": int(min_subscribers),
                "rejected_count": rejected_cnt,
                "duplicates_removed": duplicates_removed,
            },
            "creators": relevant,
        }

    def build_budget_aware_plan(
        self,
        creators: list[dict[str, Any]],
        budget_inr: float,
        min_creators: int = 4,
        target_posts: int = 12,
        max_posts_per_creator: int = 3,
        allow_below_min: bool = False,
        objective: str = "balanced",
        target_reach: float | None = None,
    ) -> dict[str, Any]:
        """Budget-aware planner combining EXISTING and UNSEEN creators.

        Objectives:
          - "balanced" (default): preserves existing unified_rank_score/cost heuristic.
          - "reach_aware": scores eligible creators on predicted views per INR,
            predicted reach contribution, relevance, smoothed engagement quality,
            and audience suitability — without blindly picking highest subscribers.

        Never exceeds budget_inr, excludes suspicious and below_minimum_audience_threshold
        creators by default (unless allow_below_min=True), and never inflates predicted reach.
        """
        if budget_inr <= 0:
            raise ValueError("Budget must be > 0.")
        if objective not in ("balanced", "reach_aware"):
            raise ValueError(f"Unsupported objective '{objective}'. Expected 'balanced' or 'reach_aware'.")

        eligible = [
            c for c in creators
            if c.get("validation_status") in ("validated", "incomplete")
            and (allow_below_min or not c.get("below_minimum_audience_threshold", False))
            and c.get("estimated_cost_inr") is not None
            and float(c["estimated_cost_inr"]) > 0
            and max(float(c.get("domain_relevance_score") or 0), float(c.get("topic_relevance_score") or 0)) >= 0.25
        ]

        if not eligible:
            return {
                "feasible": False,
                "objective": objective,
                "status_reason": "No suitable creators found for budget-aware planning.",
                "budget_inr": float(budget_inr),
                "total_estimated_cost_inr": 0.0,
                "remaining_budget_inr": float(budget_inr),
                "target_posts": int(target_posts),
                "allocated_posts": 0,
                "target_reach": float(target_reach) if target_reach is not None else None,
                "target_reach_met": False if target_reach is not None else None,
                "cost_per_predicted_view": None,
                "selected_creators": [],
                "cost_disclaimer": "Estimated costs are benchmark heuristics, not confirmed creator quotations.",
            }

        def _score_creator(c: dict[str, Any]) -> float:
            cost = float(c["estimated_cost_inr"])
            if objective == "balanced":
                return float(c.get("unified_rank_score") or 0.0) / max(1.0, (cost / 50_000.0) ** 0.35)

            # reach_aware: multi-factor score balancing efficiency, reach, relevance & engagement
            import math
            pv = c.get("predicted_views")
            pv_val = float(pv) if (pv is not None and float(pv) > 0) else 0.0
            vpi = (pv_val / cost) if cost > 0 else 0.0
            # Log-scaled efficiency (views per INR) & reach magnitude
            eff_s = min(1.0, math.log10(1.0 + vpi * 20.0) / 2.2) if vpi > 0 else 0.0
            reach_s = min(1.0, math.log10(max(1.0, pv_val)) / 6.0) if pv_val > 0 else 0.0
            rel_s = min(1.0, max(float(c.get("domain_relevance_score") or 0), float(c.get("topic_relevance_score") or 0)))
            er = c.get("smoothed_engagement_rate_pct") if c.get("smoothed_engagement_rate_pct") is not None else c.get("engagement_rate_pct")
            eng_s = min(1.0, max(0.0, float(er)) / 8.0) if er is not None else 0.15
            # Audience suitability: view-to-subscriber ratio rewards active engaged audiences, not dead big channels
            subs = float(c.get("subscribers") or 0.0)
            suit_s = min(1.0, (pv_val / subs) / 0.25) if (subs > 0 and pv_val > 0) else 0.10

            return 0.42 * eff_s + 0.22 * reach_s + 0.16 * rel_s + 0.12 * eng_s + 0.08 * suit_s

        scored = sorted(eligible, key=_score_creator, reverse=True)

        selected: dict[str, dict[str, Any]] = {}
        spent = 0.0
        total_posts = 0

        # Pass 1: diversify up to min_creators (1 post each)
        for c in scored:
            if len(selected) >= min_creators:
                break
            cost = float(c["estimated_cost_inr"])
            if spent + cost <= budget_inr + 1e-6:
                item = dict(c)
                item["posts_allocated"] = 1
                item["allocated_estimated_cost_inr"] = cost
                selected[c["identity_key"]] = item
                spent += cost
                total_posts += 1

        # Pass 2: fill additional posts up to target_posts & max_posts_per_creator within budget
        while total_posts < target_posts:
            added_any = False
            for c in scored:
                if total_posts >= target_posts:
                    break
                key = c["identity_key"]
                cost = float(c["estimated_cost_inr"])
                if spent + cost > budget_inr + 1e-6:
                    continue
                if key in selected:
                    if selected[key]["posts_allocated"] >= max_posts_per_creator:
                        continue
                    selected[key]["posts_allocated"] += 1
                    selected[key]["allocated_estimated_cost_inr"] += cost
                else:
                    item = dict(c)
                    item["posts_allocated"] = 1
                    item["allocated_estimated_cost_inr"] = cost
                    selected[key] = item
                spent += cost
                total_posts += 1
                added_any = True
            if not added_any:
                break

        allocs = list(selected.values())
        est_reach = sum(float(a["predicted_views"]) * int(a["posts_allocated"]) for a in allocs if a.get("predicted_views") is not None)
        cpv = (spent / est_reach) if est_reach > 0 else None
        target_reach_met = (est_reach >= float(target_reach)) if target_reach is not None else None

        warnings: list[str] = []
        if len(allocs) < min_creators:
            warnings.append(f"Budget/pool allowed only {len(allocs)} creators (requested minimum {min_creators}).")
        if total_posts < target_posts:
            warnings.append(f"Allocated {total_posts} of {target_posts} target posts within budget INR {budget_inr:,.0f}.")
        if target_reach is not None and not target_reach_met:
            shortfall = float(target_reach) - est_reach
            warnings.append(
                f"Target reach INR-constrained shortfall: predicted {est_reach:,.0f} vs target {float(target_reach):,.0f} "
                f"(shortfall {shortfall:,.0f}). Reach is NOT inflated."
            )

        feasible = (
            (len(allocs) >= min(min_creators, len(eligible)))
            and (spent <= budget_inr + 1e-6)
            and (True if target_reach is None else bool(target_reach_met))
        )
        unseen_cnt = sum(1 for a in allocs if a.get("classification") == "unseen")
        existing_cnt = sum(1 for a in allocs if a.get("classification") == "existing")

        return {
            "feasible": feasible,
            "objective": objective,
            "status_reason": "Budget-aware plan generated." if not warnings else " ".join(warnings),
            "budget_inr": float(budget_inr),
            "total_estimated_cost_inr": round(spent, 2),
            "remaining_budget_inr": round(budget_inr - spent, 2),
            "target_posts": int(target_posts),
            "allocated_posts": int(total_posts),
            "target_reach": float(target_reach) if target_reach is not None else None,
            "target_reach_met": target_reach_met,
            "cost_per_predicted_view": round(cpv, 4) if cpv is not None else None,
            "existing_creators_count": existing_cnt,
            "unseen_creators_count": unseen_cnt,
            "estimated_total_reach": round(est_reach, 2) if est_reach > 0 else None,
            "video_content_pct": 100.0 if total_posts > 0 else 0.0,
            "warnings": warnings,
            "cost_disclaimer": "Estimated costs are benchmark heuristics, not confirmed creator quotations.",
            "selected_creators": allocs,
        }
