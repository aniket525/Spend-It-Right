import json
import os
import sys
import threading
import time
from typing import Any
import numpy as np
import pandas as pd

from backend.config import BASE_DIR, DEFAULT_PREDICTION_DATE, FASHION_KEYWORDS, GEMINI_MODEL, INFLUENCER_INTEL_V2_ENABLED, LLM_PROVIDER_DEFAULT

sys.path.insert(0, str(BASE_DIR / "scripts"))
sys.path.insert(0, str(BASE_DIR / "scripts" / "planner"))
sys.path.insert(0, str(BASE_DIR / "scripts" / "trend_scout"))
sys.path.insert(0, str(BASE_DIR / "scripts" / "campaign_auditor"))
sys.path.insert(0, str(BASE_DIR / "scripts" / "orchestrator"))

from llm_provider import LLMProviderError, create_provider
from orchestrator_agent import CampaignOrchestrator
from planner_agent import PlannerAgent
from planner_tools import PlannerToolkit, verify_numerical_integrity
from pricing_estimator import estimate_creator_pricing
from rate_card import get_rate_card_price


class AIServiceManager:
    """Thread-safe lazy loader for PlannerToolkit, creator pricing, Fashion mapping, and CampaignOrchestrator."""

    def __init__(self):
        self._lock = threading.Lock()
        self._toolkit: PlannerToolkit | None = None
        self._creators_cache: list[dict[str, Any]] | None = None
        self._creator_stats_cache: dict[str, dict[str, Any]] | None = None
        self._fashion_cids: set[str] | None = None
        self._orch_cfg: dict[str, Any] | None = None

    def _ensure_loaded(self):
        if self._toolkit is not None:
            return
        with self._lock:
            if self._toolkit is None:
                planner = PlannerAgent(use_v2_router=INFLUENCER_INTEL_V2_ENABLED)
                self._toolkit = PlannerToolkit(planner=planner)
                with open(BASE_DIR / "models" / "orchestrator" / "orchestrator_config.json", "r", encoding="utf-8") as f:
                    self._orch_cfg = json.load(f)

    def _ensure_stats_cache(self):
        self._ensure_loaded()
        if self._creator_stats_cache is not None and self._fashion_cids is not None:
            return
        vdf = self._toolkit.videos_df  # type: ignore[union-attr]
        stats: dict[str, dict[str, Any]] = {}
        fashion_hits: set[str] = set()
        kw_pattern = "|".join(rf"\b{k}\b" for k in FASHION_KEYWORDS)
        titles_lower = vdf["title"].fillna("").astype(str).str.lower()
        fashion_mask = titles_lower.str.contains(kw_pattern, regex=True)
        for cid in vdf.loc[fashion_mask, "channel_id"].astype(str).str.strip().unique():
            fashion_hits.add(cid)

        for cid, grp in vdf.groupby(vdf["channel_id"].astype(str).str.strip()):
            views = pd.to_numeric(grp["views"], errors="coerce").dropna().tolist()
            er_vals = []
            if "engagement_rate" in grp.columns:
                er_vals = pd.to_numeric(grp["engagement_rate"], errors="coerce").dropna().tolist()
            elif "likes" in grp.columns and "comments" in grp.columns:
                v_num = pd.to_numeric(grp["views"], errors="coerce")
                l_num = pd.to_numeric(grp["likes"], errors="coerce")
                c_num = pd.to_numeric(grp["comments"], errors="coerce")
                valid = (v_num > 0) & l_num.notna() & c_num.notna()
                if valid.any():
                    er_vals = (((l_num[valid] + c_num[valid]) / v_num[valid]) * 100.0).tolist()
            stats[cid] = {
                "views": views,
                "engagement_rate": float(np.median(er_vals)) if er_vals else None,
            }
        self._creator_stats_cache = stats
        self._fashion_cids = fashion_hits

    def get_toolkit(self) -> PlannerToolkit:
        self._ensure_loaded()
        return self._toolkit  # type: ignore[return-value]

    def attach_pricing_to_creator(self, c: dict[str, Any]) -> dict[str, Any]:
        self._ensure_stats_cache()
        cid = str(c["channel_id"]).strip()
        st = self._creator_stats_cache.get(cid, {})  # type: ignore[union-attr]
        pricing = estimate_creator_pricing(
            subscribers=int(c["subscribers"]),
            domain=str(c.get("domain", "")),
            historical_views=st.get("views", []),
            usual_views=c.get("usual_views"),
            engagement_rate=st.get("engagement_rate"),
            low_80_views=c.get("low_80_views"),
            high_80_views=c.get("high_80_views"),
        )
        enriched = dict(c)
        enriched["estimated_price_inr"] = pricing["estimated_price_inr"]
        enriched["benchmark_price_inr"] = pricing["benchmark_price_inr"]
        enriched["price_range_low_inr"] = pricing["price_range_low_inr"]
        enriched["price_range_high_inr"] = pricing["price_range_high_inr"]
        enriched["pricing_confidence"] = pricing["pricing_confidence"]
        enriched["pricing_explanation"] = pricing["pricing_explanation"]
        enriched["pricing_disclaimer"] = pricing["disclaimer"]
        enriched["engagement_rate_pct"] = pricing["engagement_rate_pct"]
        enriched["median_views"] = pricing["median_views"]
        return enriched

    def get_creators_directory(
        self,
        domain: str | None = None,
        search: str | None = None,
        page: int = 1,
        page_size: int = 24,
    ) -> dict[str, Any]:
        self._ensure_stats_cache()
        if self._creators_cache is None:
            df = self._toolkit.creators_df  # type: ignore[union-attr]
            rows = []
            for _, r in df.iterrows():
                cid = str(r["channel_id"]).strip()
                subs = int(r["subscribers"])
                band, price = get_rate_card_price(subs)
                dom = str(r["domain"])
                st = self._creator_stats_cache.get(cid, {})  # type: ignore[union-attr]
                pricing = estimate_creator_pricing(
                    subscribers=subs,
                    domain=dom,
                    historical_views=st.get("views", []),
                    engagement_rate=st.get("engagement_rate"),
                )
                rows.append({
                    "channel_id": cid,
                    "creator_name": str(r["creator_name"]),
                    "domain": dom,
                    "subscribers": subs,
                    "handle": str(r.get("handle", "")),
                    "channel_url": str(r.get("channel_url", f"https://www.youtube.com/channel/{cid}")),
                    "rate_card_band": band,
                    "price_per_post": price,
                    "benchmark_price_inr": price,
                    "estimated_price_inr": pricing["estimated_price_inr"],
                    "price_range_low_inr": pricing["price_range_low_inr"],
                    "price_range_high_inr": pricing["price_range_high_inr"],
                    "pricing_confidence": pricing["pricing_confidence"],
                    "pricing_explanation": pricing["pricing_explanation"],
                    "median_views": pricing["median_views"],
                    "engagement_rate_pct": pricing["engagement_rate_pct"],
                    "fashion_relevant": cid in (self._fashion_cids or set()),
                })
            self._creators_cache = sorted(rows, key=lambda x: x["subscribers"], reverse=True)

        items = self._creators_cache
        coverage_note = None
        if domain and domain.lower() != "all":
            if domain.lower() == "fashion":
                items = [c for c in items if c["fashion_relevant"]]
                coverage_note = (
                    f"No creators carry a primary 'Fashion' domain label in the dataset. "
                    f"Showing {len(items)} verified creators whose historical YouTube titles match Fashion keywords."
                )
            else:
                items = [c for c in items if c["domain"].lower() == domain.lower()]
        if search:
            q = search.strip().lower()
            items = [c for c in items if q in c["creator_name"].lower() or q in c["domain"].lower()]

        total = len(items)
        safe_page_size = max(1, page_size)
        total_pages = max(1, (total + safe_page_size - 1) // safe_page_size)
        safe_page = max(1, min(page, total_pages))
        start = (safe_page - 1) * safe_page_size
        return {
            "creators": items[start:start + safe_page_size],
            "total": total,
            "page": safe_page,
            "page_size": safe_page_size,
            "total_pages": total_pages,
            "domain_coverage_note": coverage_note,
        }

    def get_dataset_overview(self) -> dict[str, Any]:
        self._ensure_stats_cache()
        cdf = self._toolkit.creators_df  # type: ignore[union-attr]
        vdf = self._toolkit.videos_df  # type: ignore[union-attr]
        domain_counts = cdf["domain"].value_counts().to_dict()
        available_domains = sorted(list(domain_counts.keys()) + ["Fashion"])
        return {
            "total_creators": int(len(cdf)),
            "total_videos": int(len(vdf)),
            "domains": domain_counts,
            "fashion_keyword_matched_creators": len(self._fashion_cids or set()),
            "available_domains": available_domains,
            "prediction_date": DEFAULT_PREDICTION_DATE,
            "llm_default_provider": LLM_PROVIDER_DEFAULT,
            "gemini_model": GEMINI_MODEL,
        }

    def _build_orchestrator(self, provider_override: str | None = None) -> CampaignOrchestrator:
        self._ensure_loaded()
        pricing = self._orch_cfg.get("pricing_per_1m_tokens_usd", {}) if self._orch_cfg else {}
        choice = (provider_override or LLM_PROVIDER_DEFAULT).lower()
        if choice == "gemini" and os.getenv("GEMINI_API_KEY"):
            prov = create_provider("gemini", GEMINI_MODEL, pricing_table=pricing)
        else:
            prov = create_provider("mock", "mock-deterministic-v1", pricing_table=pricing)
        return CampaignOrchestrator(provider=prov, toolkit=self._toolkit)

    def generate_plan_for_campaign(self, campaign_dict: dict[str, Any], provider_override: str | None = None) -> dict[str, Any]:
        t0 = time.perf_counter()
        toolkit = self.get_toolkit()
        topics = list(campaign_dict["topics"])
        coverage_note = None
        if str(campaign_dict.get("domain", "")).lower() == "fashion":
            coverage_note = (
                "Fashion coverage note: No creators have a primary 'Fashion' label; "
                "eligibility evaluates all verified creators with Fashion/style/outfit/beauty/lifestyle content."
            )
            for kw in ["fashion", "style", "outfit", "beauty"]:
                if kw not in topics:
                    topics.append(kw)

        brief = {
            "campaign_name": campaign_dict["campaign_name"],
            "campaign_objective": campaign_dict["objective"],
            "campaign_brief": campaign_dict.get("description") or campaign_dict.get("brand_description") or campaign_dict["objective"],
            "domain": campaign_dict["domain"],
            "topics": topics,
            "target_audience": campaign_dict.get("target_audience"),
            "target_geography": campaign_dict.get("target_location", "India"),
            "budget": float(campaign_dict["budget_inr"]),
            "currency": "INR",
            "avoid": campaign_dict.get("avoid", []),
            "additional_requirements": {
                "max_creators": campaign_dict.get("max_creators"),
                "exact_creators": int(campaign_dict["max_creators"]) if campaign_dict.get("max_creators") is not None else None,
                "max_posts_per_creator": campaign_dict.get("max_posts_per_creator", 3),
                "min_trust_score": campaign_dict.get("min_trust_score"),
            },
        }
        t_p0 = time.perf_counter()
        plan = toolkit.generate_campaign_plan(brief, prediction_date=DEFAULT_PREDICTION_DATE)
        planner_ms = round((time.perf_counter() - t_p0) * 1000.0, 2)

        # Attach authoritative campaign-context fingerprint & creator availability recommendation
        from scripts.planner.availability_recommendation import (
            build_creator_availability_recommendation,
            compute_campaign_context_fingerprint,
        )
        sm = plan.setdefault("summary_metrics", {})
        sm["campaign_context_fingerprint"] = compute_campaign_context_fingerprint(campaign_dict)
        sm["campaign_id"] = campaign_dict.get("id")
        elig_cnt = int(
            plan.get("eligible_candidates_count")
            if plan.get("eligible_candidates_count") is not None
            else (sm.get("eligible_candidates_count") if sm.get("eligible_candidates_count") is not None else len(plan.get("selected_creators", [])))
        )
        rej_attr = sm.get("rejection_attribution") or {}
        top_excl = []
        for lbl, key in [
            ("recency/coverage cutoff", "recency_rejected_count"),
            ("insufficient history", "history_rejected_count"),
            ("topic/niche mismatch", "topic_rejected_count"),
            ("auditor/trust check", "auditor_rejected_count"),
        ]:
            v_cnt = rej_attr.get(key)
            if v_cnt:
                top_excl.append(f"{v_cnt} excluded for {lbl}")
        total_eval = int(len(toolkit.creators_df)) if hasattr(toolkit, "creators_df") else elig_cnt
        rel_cnt = max(elig_cnt, total_eval - int(rej_attr.get("topic_rejected_count") or 0))
        sm["creator_availability_recommendation"] = build_creator_availability_recommendation(
            requested_creators=campaign_dict.get("max_creators"),
            eligible_count=elig_cnt,
            total_evaluated=total_eval,
            relevant_count=rel_cnt,
            selected_count=len(plan.get("selected_creators", [])),
            top_exclusion_reasons=top_excl,
        )
        sm["authoritative_eligible_count"] = elig_cnt

        # Attach individual creator pricing estimates alongside untouched official challenge rate card
        plan["selected_creators"] = [self.attach_pricing_to_creator(c) for c in plan.get("selected_creators", [])]
        plan["strongest_rejected_candidates"] = [self.attach_pricing_to_creator(c) for c in plan.get("strongest_rejected_candidates", [])]

        orch = self._build_orchestrator(provider_override=provider_override)
        orch.current_brief = brief
        orch.current_plan = plan
        draft = orch._build_grounded_explanation(plan, brief)

        llm_t0 = time.perf_counter()
        fallback_note = None
        fallback_used = False
        llm_resps: list[Any] = []
        try:
            final_explanation, integrity = orch._generate_verified_text(
                "Explain this validated campaign plan concisely using only the provided Planner numbers.",
                draft,
                lambda txt: verify_numerical_integrity(txt, plan, campaign_name=campaign_dict.get("campaign_name")),
                llm_resps,
            )
            resp = llm_resps[-1]
            if integrity.get("safe_fallback_used"):
                fallback_used = True
                fallback_note = (
                    f"LLM response failed numerical integrity validation ({integrity.get('blocked_issues', [])}); "
                    f"blocked unsupported claims and returned verified grounded explanation."
                )
        except LLMProviderError as exc:
            fallback_used = True
            fallback_note = f"Configured model ({GEMINI_MODEL}) unavailable ({exc}); fell back explicitly to grounded deterministic explanation."
            mock_prov = create_provider("mock", "mock-deterministic-v1", pricing_table=self._orch_cfg.get("pricing_per_1m_tokens_usd", {}))
            resp = mock_prov.generate_text("Format grounded explanation.", draft)
            final_explanation = resp.content
            integrity = verify_numerical_integrity(final_explanation, plan, campaign_name=campaign_dict.get("campaign_name"))
            integrity["safe_fallback_used"] = True
        llm_ms = round((time.perf_counter() - llm_t0) * 1000.0, 2)

        sel = plan.get("selected_creators", [])
        disagreements = []
        for c in sel:
            if c.get("trust_score", 100) < 70:
                disagreements.append(
                    f"{c['creator_name']}: Influencer Intel predicts {c['expected_views']:,.0f} views/post, "
                    f"but Campaign Auditor flagged moderate trust ({c['trust_score']:.1f}/100); Planner penalised utility accordingly."
                )
            elif c.get("trend_boost", 1.0) < 0.92:
                disagreements.append(
                    f"{c['creator_name']}: Strong creator reach despite cooling niche growth (trend_boost={c['trend_boost']})."
                )
        for r in plan.get("sample_rejected_reasons", [])[:5]:
            if "trust" in str(r.get("reason", "")).lower() or "unsuitable" in str(r.get("reason", "")).lower():
                disagreements.append(f"Rejected {r.get('creator_name')}: {r.get('reason')}")

        trend_sample = toolkit.planner.trend_agent.predict(DEFAULT_PREDICTION_DATE, top_k=5)
        agent_insights = {
            "trend_scout": {
                "horizon": "4 weeks",
                "eligible_topics_count": trend_sample["eligible_topic_count"],
                "top_growing_topics": trend_sample["top_10_topics"][:5],
            },
            "influencer_intel": {
                "target": "log((views+1)/(usual_views+1)) with calibrated 80% prediction intervals",
                "v2_router_enabled": INFLUENCER_INTEL_V2_ENABLED,
                "route_counts": plan.get("summary_metrics", {}).get("route_counts", {}),
                "total_expected_views": plan.get("summary_metrics", {}).get("total_expected_views", 0),
                "interval_80": [
                    plan.get("summary_metrics", {}).get("total_low_80_views", 0),
                    plan.get("summary_metrics", {}).get("total_high_80_views", 0),
                ],
            },
            "campaign_auditor": {
                "pre_rejected_count": plan.get("pre_rejected_count", 0),
                "recency_rejected_count": plan.get("recency_rejected_count", 0),
                "history_rejected_count": plan.get("history_rejected_count", 0),
                "topic_rejected_count": plan.get("topic_rejected_count", 0),
                "auditor_rejected_count": plan.get("auditor_rejected_count", 0),
                "final_eligible_count": plan.get("final_eligible_count", plan.get("eligible_candidates_count", 0)),
                "low_trust_threshold": 35.0,
            },
            "pricing_policy": "Official IITG 5-tier challenge benchmark used in MILP; individual commercial estimates displayed alongside.",
            "domain_coverage_note": coverage_note,
            "disagreements_and_resolutions": disagreements,
            "fallback_note": fallback_note,
        }

        total_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        timings = {
            "planner_time_ms": planner_ms,
            "llm_time_ms": llm_ms,
            "total_plan_time_ms": total_ms,
        }
        llm_usage = {
            "provider": resp.provider,
            "model": resp.model,
            "fallback_used": fallback_used,
            "input_tokens": resp.input_tokens,
            "output_tokens": resp.output_tokens,
            "total_tokens": resp.total_tokens,
            "api_cost_usd": resp.api_cost_usd,
        }
        return {
            "plan": plan,
            "explanation": final_explanation,
            "agent_insights": agent_insights,
            "timings": timings,
            "llm_usage": llm_usage,
            "integrity": integrity,
        }

    def run_followup(self, campaign_dict: dict[str, Any], current_plan_dict: dict[str, Any], message: str, provider_override: str | None = None) -> dict[str, Any]:
        t0 = time.perf_counter()
        base_brief = {
            "campaign_name": campaign_dict["campaign_name"],
            "campaign_objective": campaign_dict["objective"],
            "campaign_brief": campaign_dict.get("description") or campaign_dict["objective"],
            "domain": campaign_dict["domain"],
            "topics": campaign_dict["topics"],
            "target_geography": campaign_dict.get("target_location", "India"),
            "budget": float(campaign_dict["budget_inr"]),
            "currency": "INR",
            "avoid": campaign_dict.get("avoid", []),
            "additional_requirements": {
                "max_creators": campaign_dict.get("max_creators"),
                "exact_creators": int(campaign_dict["max_creators"]) if campaign_dict.get("max_creators") is not None else None,
                "max_posts_per_creator": campaign_dict.get("max_posts_per_creator", 3),
                "min_trust_score": campaign_dict.get("min_trust_score"),
            },
        }
        orch = self._build_orchestrator(provider_override=provider_override)
        orch.current_brief = dict(base_brief)
        orch.current_plan = current_plan_dict
        fallback_used = False
        try:
            res = orch.handle_request(message, prediction_date=DEFAULT_PREDICTION_DATE)
        except LLMProviderError:
            fallback_used = True
            orch = self._build_orchestrator(provider_override="mock")
            orch.current_brief = dict(base_brief)
            orch.current_plan = current_plan_dict
            res = orch.handle_request(message, prediction_date=DEFAULT_PREDICTION_DATE)
        if res.get("plan"):
            res["plan"]["selected_creators"] = [self.attach_pricing_to_creator(c) for c in res["plan"].get("selected_creators", [])]
            res["plan"]["strongest_rejected_candidates"] = [self.attach_pricing_to_creator(c) for c in res["plan"].get("strongest_rejected_candidates", [])]
        if "usage" in res:
            res["usage"]["fallback_used"] = fallback_used
        res["total_time_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
        return res


ai_service = AIServiceManager()
