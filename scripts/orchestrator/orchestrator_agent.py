import json
import sys
import time
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

from llm_provider import BaseLLMProvider, LLMProviderError, create_provider
from planner_tools import PlannerToolkit, verify_numerical_integrity


class CampaignOrchestrator:
    """
    Stage 8 Natural-Language Campaign Orchestrator.
    Coordinates brief extraction, validation, Planner execution, grounded explanation,
    follow-up revisions, and token/cost tracking.
    """

    def __init__(
        self,
        config_path: Path = BASE_DIR / "models" / "orchestrator" / "orchestrator_config.json",
        provider: BaseLLMProvider | None = None,
        toolkit: PlannerToolkit | None = None,
    ):
        with open(config_path, "r", encoding="utf-8") as f:
            self.config = json.load(f)
        self.provider = provider or create_provider(
            self.config["default_provider"],
            self.config["default_model"],
            pricing_table=self.config.get("pricing_per_1m_tokens_usd", {}),
        )
        self.toolkit = toolkit or PlannerToolkit()
        self.current_brief: dict[str, Any] | None = None
        self.current_plan: dict[str, Any] | None = None
        self.plan_history: list[dict[str, Any]] = []
        self.usage_log: list[dict[str, Any]] = []

    def _record_usage(self, llm_resps: list[Any], planner_ms: float, total_ms: float) -> dict[str, Any]:
        in_tok = sum(r.input_tokens for r in llm_resps if r.input_tokens is not None) if any(r.input_tokens is not None for r in llm_resps) else None
        out_tok = sum(r.output_tokens for r in llm_resps if r.output_tokens is not None) if any(r.output_tokens is not None for r in llm_resps) else None
        tot_tok = (in_tok + out_tok) if (in_tok is not None and out_tok is not None) else None
        costs = [r.api_cost_usd for r in llm_resps if r.api_cost_usd is not None]
        api_cost = round(sum(costs), 8) if costs else None
        entry = {
            "provider": self.provider.provider_name,
            "model": self.provider.model,
            "input_tokens": in_tok,
            "output_tokens": out_tok,
            "total_tokens": tot_tok,
            "api_cost_usd": api_cost,
            "llm_requests": len(llm_resps),
            "planner_time_ms": round(planner_ms, 2),
            "total_response_time_ms": round(total_ms, 2),
        }
        self.usage_log.append(entry)
        return entry

    def _build_grounded_explanation(self, plan: dict[str, Any], brief: dict[str, Any], comparison: dict[str, Any] | None = None) -> str:
        if not plan.get("feasible"):
            return (
                f"Campaign plan could not be generated: {plan.get('status_reason')}. "
                f"No creators were allocated and no funds were committed. Human approval is required before any spending."
            )

        m = plan["summary_metrics"]
        lines = [
            f"### Campaign Plan Recommendation ({brief.get('campaign_name', 'Campaign')})",
            f"- **Objective & Brief**: {brief['campaign_objective']} | Topics: {', '.join(brief['topics'])} | Geography: {brief.get('target_geography', 'India')}",
            f"- **Budget Allocated**: INR {int(round(plan['total_expenditure'])):,} spent of INR {int(round(plan['total_budget'])):,} (Remaining: INR {int(round(plan['remaining_budget'])):,}).",
            f"- **Predicted Campaign Reach (Not Guaranteed)**: {m['total_expected_views']:,.0f} expected views across {m['selected_count']} creators ({m['total_posts']} posts), 80% prediction interval [{m['total_low_80_views']:,.0f}, {m['total_high_80_views']:,.0f}].",
            "",
            "**Selected Creators & Agent Evidence:**",
        ]
        for a in plan["selected_creators"]:
            td = a.get("trend_diagnostics", {})
            top_t = ", ".join(f"{t['topic_name']} ({t['predicted_growth']}x)" for t in td.get("matched_topics", [])[:2]) or "No matched topic (neutral 1.0x)"
            lines.append(
                f"- **{a['creator_name']}** ({a['domain']}, {a['subscribers']:,} subs): {a['posts_bought']} post(s) @ INR {a['price_per_post']:,}/post = INR {a['total_cost']:,} | "
                f"Predicted {a['expected_views']:,.0f} views/post [80% CI: {a['low_80_views']:,.0f}–{a['high_80_views']:,.0f}] | "
                f"Trust: {a['trust_score']:.1f}/100 ({a['trust_category']}) | Trend: {a['trend_boost']} ({top_t})."
            )
            if a.get("trust_score", 100) < 60:
                lines.append(f"  - *Agent Disagreement / Risk Note*: Strong reach vs. moderate trust ({a['trust_score']:.1f}/100; {a.get('anomalies', [])}).")

        if plan.get("sample_rejected_reasons"):
            lines.append("")
            lines.append("**Rejected / Filtered Creators (Sample):**")
            for r in plan["sample_rejected_reasons"][:3]:
                lines.append(f"- {r.get('creator_name')}: {r.get('reason')}")

        if comparison:
            lines.append("")
            lines.append(
                f"**Revision Summary ({comparison['label_a']} -> {comparison['label_b']})**: "
                f"Expenditure delta INR {comparison['expenditure_delta']:+,.0f} | "
                f"Expected views delta {comparison['expected_views_delta']:+,.0f} | "
                f"Added: {comparison['added_creators'] or 'None'} | Removed: {comparison['removed_creators'] or 'None'}."
            )

        lines.extend([
            "",
            "**Uncertainties & Improvement Triggers:**",
            *[f"- {u}" for u in plan.get("uncertainties_and_change_triggers", [])],
            "- *Disclaimer*: All view figures are model-based predictions, not guaranteed results. **Human approval is required before any spending or creator booking.**",
        ])
        return "\n".join(lines)

    def handle_request(self, user_message: str, prediction_date: str | None = None) -> dict[str, Any]:
        t0 = time.perf_counter()
        pred_date = prediction_date or self.config["default_prediction_date"]
        llm_resps = []

        # Route follow-up if an active plan exists and message looks like a modification/query
        is_followup = self.current_plan is not None and any(
            kw in user_message.lower()
            for kw in ["increase", "decrease", "budget", "remove", "low trust", "focus", "avoid", "reduce", "compare", "explain", "why", "replace", "without trend"]
        )

        if is_followup and self.current_brief is not None:
            sys_p = (
                "MODE: FOLLOWUP. Return strict JSON with keys: "
                "{action: 'revise'|'compare_no_trend'|'explain_creator', "
                "modifications: {budget: number|null, topics: list[str]|null, avoid_add: list[str]|null, "
                "min_trust_score: number|null, exclude_creators: list[str]|null, max_creators: int|null}, "
                "creator_query: string|null}. Do not invent numbers."
            )
            r_ext = self.provider.generate_json(sys_p, user_message)
            llm_resps.append(r_ext)
            parsed = r_ext.parsed_json or {}
            action = parsed.get("action", "revise")

            if action == "compare_no_trend":
                t_p0 = time.perf_counter()
                no_trend_plan = self.toolkit.generate_campaign_plan(self.current_brief, prediction_date=pred_date, use_trend_scout=False)
                planner_ms = (time.perf_counter() - t_p0) * 1000.0
                comp = self.toolkit.compare_campaign_plans(self.current_plan, no_trend_plan, "Full Planner", "No Trend Scout")
                draft = (
                    f"Comparison (Full Planner vs No Trend Scout): Expenditure INR {comp['expenditure_a']:,.0f} vs INR {comp['expenditure_b']:,.0f} "
                    f"(delta INR {comp['expenditure_delta']:+,.0f}); Expected views delta {comp['expected_views_delta']:+,.0f}; "
                    f"Added={comp['added_creators']}, Removed={comp['removed_creators']}. "
                    f"Predictions are not guaranteed; human approval is required before spending."
                )
                r_exp = self.provider.generate_text("Format grounded comparison.", draft)
                llm_resps.append(r_exp)
                usage = self._record_usage(llm_resps, planner_ms, (time.perf_counter() - t0) * 1000.0)
                return {"status": "compared", "comparison": comp, "response": r_exp.content, "usage": usage}

            if action == "explain_creator":
                ev = self.toolkit.get_creator_evidence(self.current_plan, parsed.get("creator_query", ""))
                draft = json.dumps(ev, indent=2) + "\nNote: Figures are model predictions, not guaranteed. Human approval required."
                r_exp = self.provider.generate_text("Explain creator evidence.", draft)
                llm_resps.append(r_exp)
                usage = self._record_usage(llm_resps, 0.0, (time.perf_counter() - t0) * 1000.0)
                return {"status": "explained", "evidence": ev, "response": r_exp.content, "usage": usage}

            t_p0 = time.perf_counter()
            rev = self.toolkit.revise_campaign_plan(self.current_brief, parsed.get("modifications", {}), prediction_date=pred_date, previous_plan=self.current_plan)
            planner_ms = (time.perf_counter() - t_p0) * 1000.0
            if not rev["revised"]:
                usage = self._record_usage(llm_resps, planner_ms, (time.perf_counter() - t0) * 1000.0)
                return {"status": "clarification_needed", "response": rev["validation"]["clarification_question"], "validation": rev["validation"], "usage": usage}

            self.current_brief = rev["updated_brief"]
            self.current_plan = rev["new_plan"]
            self.plan_history.append(self.current_plan)
            draft = self._build_grounded_explanation(self.current_plan, self.current_brief, rev["comparison"])
            r_exp = self.provider.generate_text("Explain revised plan.", draft)
            llm_resps.append(r_exp)
            integrity = verify_numerical_integrity(r_exp.content, self.current_plan)
            usage = self._record_usage(llm_resps, planner_ms, (time.perf_counter() - t0) * 1000.0)
            return {"status": "revised", "brief": self.current_brief, "plan": self.current_plan, "comparison": rev["comparison"], "response": r_exp.content, "integrity": integrity, "usage": usage}

        # Initial campaign request
        sys_p = (
            "MODE: EXTRACT. Extract strict JSON with keys: "
            "{campaign_name: string|null, campaign_objective: string|null, campaign_brief: string, "
            "domain: string|null, topics: list[string], target_audience: string|null, "
            "target_geography: string|null, language: string|null, budget: number|null, "
            "currency: string|null, start_date: string|null, end_date: string|null, "
            "avoid: list[string], risk_preference: 'balanced'|'conservative'|'aggressive'}. "
            "Never invent budget or campaign_objective if missing; set them to null."
        )
        r_ext = self.provider.generate_json(sys_p, user_message)
        llm_resps.append(r_ext)
        val = self.toolkit.validate_campaign_brief(r_ext.parsed_json or {})
        if not val["valid"]:
            usage = self._record_usage(llm_resps, 0.0, (time.perf_counter() - t0) * 1000.0)
            return {
                "status": "clarification_needed",
                "response": val["clarification_question"],
                "validation": val,
                "usage": usage,
            }

        self.current_brief = val["validated_brief"]
        t_p0 = time.perf_counter()
        self.current_plan = self.toolkit.generate_campaign_plan(self.current_brief, prediction_date=pred_date)
        planner_ms = (time.perf_counter() - t_p0) * 1000.0
        self.plan_history.append(self.current_plan)

        draft = self._build_grounded_explanation(self.current_plan, self.current_brief)
        r_exp = self.provider.generate_text("Explain campaign plan using only Planner facts.", draft)
        llm_resps.append(r_exp)
        integrity = verify_numerical_integrity(r_exp.content, self.current_plan)
        usage = self._record_usage(llm_resps, planner_ms, (time.perf_counter() - t0) * 1000.0)
        return {
            "status": "planned",
            "brief": self.current_brief,
            "plan": self.current_plan,
            "response": r_exp.content,
            "integrity": integrity,
            "usage": usage,
        }
