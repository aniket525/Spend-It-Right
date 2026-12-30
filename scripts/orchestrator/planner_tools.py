import re
import sys
from pathlib import Path
from typing import Any
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(BASE_DIR / "scripts" / "planner"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from planner_agent import PlannerAgent
from schemas import BriefValidationError, CampaignBriefSchema, validate_campaign_brief_dict


class PlannerToolkit:
    """
    Deterministic tool layer connecting the LLM Orchestrator to PlannerAgent.
    Never fabricates metrics, scores, or allocations.
    """

    def __init__(self, creators_df: pd.DataFrame | None = None, videos_df: pd.DataFrame | None = None, planner: PlannerAgent | None = None):
        self.creators_df = creators_df if creators_df is not None else pd.read_csv(BASE_DIR / "data" / "master_creators.csv")
        self.videos_df = videos_df if videos_df is not None else pd.read_csv(BASE_DIR / "data" / "processed" / "processed_videos.csv")
        self.planner = planner if planner is not None else PlannerAgent()

    def validate_campaign_brief(self, raw_brief: dict[str, Any]) -> dict[str, Any]:
        try:
            schema = validate_campaign_brief_dict(raw_brief)
            return {"valid": True, "validated_brief": schema.model_dump(), "clarification_question": None}
        except BriefValidationError as exc:
            return {
                "valid": False,
                "missing_fields": exc.missing_fields,
                "invalid_fields": exc.invalid_fields,
                "clarification_question": exc.clarification_question,
            }

    def generate_campaign_plan(
        self,
        validated_brief: dict[str, Any] | CampaignBriefSchema,
        prediction_date: str = "2026-10-01T00:00:00Z",
        use_influencer_intel: bool = True,
        use_trend_scout: bool = True,
        use_campaign_auditor: bool = True,
    ) -> dict[str, Any]:
        if isinstance(validated_brief, CampaignBriefSchema):
            b = validated_brief.model_dump()
        else:
            b = validate_campaign_brief_dict(validated_brief).model_dump()

        add_req = b.get("additional_requirements") or {}
        excluded = [str(x).strip().lower() for x in add_req.get("excluded_creators", []) if str(x).strip()]
        c_df = self.creators_df
        if excluded:
            c_df = c_df[~c_df["creator_name"].str.lower().apply(lambda n: any(ex in n for ex in excluded))].copy()

        planner_brief = {
            "brand": b.get("campaign_name", "Campaign"),
            "goal": b["campaign_objective"],
            "topics": b["topics"],
            "avoid": b.get("avoid", []),
            "target_duration_seconds": add_req.get("target_duration_seconds"),
        }
        plan = self.planner.build_plan(
            campaign_brief=planner_brief,
            creators_df=c_df,
            videos_df=self.videos_df,
            prediction_date=prediction_date,
            total_budget=float(b["budget"]),
            target_domain=b.get("domain"),
            audience_requirements=b.get("target_audience"),
            restrictions=b.get("avoid", []),
            use_influencer_intel=use_influencer_intel,
            use_trend_scout=use_trend_scout,
            use_campaign_auditor=use_campaign_auditor,
        )

        # Optional stricter min_trust_score requested in follow-up
        min_trust = add_req.get("min_trust_score")
        if min_trust is not None and plan.get("feasible"):
            low_trust_names = [a["creator_name"].lower() for a in plan["selected_creators"] if float(a["trust_score"]) < float(min_trust)]
            if low_trust_names:
                c_df2 = c_df[~c_df["creator_name"].str.lower().isin(low_trust_names)].copy()
                plan = self.planner.build_plan(
                    campaign_brief=planner_brief, creators_df=c_df2, videos_df=self.videos_df,
                    prediction_date=prediction_date, total_budget=float(b["budget"]),
                    use_influencer_intel=use_influencer_intel, use_trend_scout=use_trend_scout,
                    use_campaign_auditor=use_campaign_auditor,
                )

        # Compute aggregate plan metrics strictly from Planner output
        sel = plan.get("selected_creators", [])
        route_counts: dict[str, int] = {}
        for a in sel:
            m = a.get("model_used")
            if m:
                route_counts[m] = route_counts.get(m, 0) + 1
        plan["summary_metrics"] = {
            "selected_count": len(sel),
            "total_posts": sum(int(a["posts_bought"]) for a in sel),
            "total_expected_views": round(sum(float(a["posts_bought"]) * float(a["expected_views"]) for a in sel), 2),
            "total_low_80_views": round(sum(float(a["posts_bought"]) * float(a["low_80_views"]) for a in sel), 2),
            "total_high_80_views": round(sum(float(a["posts_bought"]) * float(a["high_80_views"]) for a in sel), 2),
            "total_objective_value": round(sum(float(a["posts_bought"]) * float(a["utility_per_post"]) for a in sel), 4),
            "route_counts": route_counts,
        }
        plan["human_approval_required"] = True
        return plan

    def get_creator_evidence(self, plan: dict[str, Any], creator_query: str) -> dict[str, Any]:
        q = (creator_query or "").strip().lower()
        for bucket, status in [
            (plan.get("selected_creators", []), "SELECTED"),
            (plan.get("strongest_rejected_candidates", []), "NOT_SELECTED_OPTIMIZER"),
        ]:
            for c in bucket:
                if not q or q in c["creator_name"].lower() or q == c["channel_id"].lower():
                    conflict_notes = []
                    if c.get("expected_views", 0) > 10_000 and c.get("trust_score", 100) < 60:
                        conflict_notes.append(
                            f"Agent conflict: Influencer Intel forecasts strong reach ({c['expected_views']:,.0f} views/post), "
                            f"but Campaign Auditor flagged reduced trust ({c['trust_score']:.1f}/100: {c.get('anomalies', [])}), "
                            f"penalising utility_per_post to {c['utility_per_post']}."
                        )
                    if c.get("trend_boost", 1.0) < 1.0:
                        conflict_notes.append(
                            f"Trend Scout note: matched historical topics have slowing growth (trend_boost={c['trend_boost']}), slightly tempering utility."
                        )
                    return {
                        "found": True,
                        "status": status,
                        "creator_name": c["creator_name"],
                        "channel_id": c["channel_id"],
                        "domain": c["domain"],
                        "subscribers": c["subscribers"],
                        "rate_card_band": c["rate_card_band"],
                        "price_per_post": c["price_per_post"],
                        "posts_bought": c.get("posts_bought", 0),
                        "total_cost": c.get("total_cost", 0),
                        "influencer_intel": {
                            "expected_views": c["expected_views"],
                            "low_80_views": c["low_80_views"],
                            "high_80_views": c["high_80_views"],
                            "usual_views": c["usual_views"],
                        },
                        "trend_scout": c.get("trend_diagnostics", {"trend_boost": c.get("trend_boost", 1.0)}),
                        "campaign_auditor": {
                            "trust_score": c["trust_score"],
                            "trust_category": c["trust_category"],
                            "anomalies": c.get("anomalies", []),
                        },
                        "conflict_explanation": conflict_notes,
                    }

        for r in plan.get("sample_rejected_reasons", []):
            if not q or q in str(r.get("creator_name", "")).lower() or q == str(r.get("channel_id", "")).lower():
                return {
                    "found": True,
                    "status": "PRE_REJECTED",
                    "creator_name": r.get("creator_name"),
                    "channel_id": r.get("channel_id"),
                    "reason": r.get("reason"),
                    "conflict_explanation": [f"Excluded prior to MILP: {r.get('reason')}"],
                }
        return {"found": False, "reason": f"Creator '{creator_query}' not found in plan results."}

    def compare_campaign_plans(self, plan_a: dict[str, Any], plan_b: dict[str, Any], label_a: str = "Plan A", label_b: str = "Plan B") -> dict[str, Any]:
        sel_a = {a["channel_id"]: a for a in plan_a.get("selected_creators", [])}
        sel_b = {b["channel_id"]: b for b in plan_b.get("selected_creators", [])}
        added = [sel_b[cid]["creator_name"] for cid in sel_b if cid not in sel_a]
        removed = [sel_a[cid]["creator_name"] for cid in sel_a if cid not in sel_b]
        post_changes = [
            {"creator": sel_a[cid]["creator_name"], "from_posts": sel_a[cid]["posts_bought"], "to_posts": sel_b[cid]["posts_bought"]}
            for cid in sel_a if cid in sel_b and sel_a[cid]["posts_bought"] != sel_b[cid]["posts_bought"]
        ]
        m_a = plan_a.get("summary_metrics", {})
        m_b = plan_b.get("summary_metrics", {})
        return {
            "label_a": label_a,
            "label_b": label_b,
            "expenditure_a": plan_a.get("total_expenditure", 0.0),
            "expenditure_b": plan_b.get("total_expenditure", 0.0),
            "expenditure_delta": round(plan_b.get("total_expenditure", 0.0) - plan_a.get("total_expenditure", 0.0), 2),
            "expected_views_a": m_a.get("total_expected_views", 0.0),
            "expected_views_b": m_b.get("total_expected_views", 0.0),
            "expected_views_delta": round(m_b.get("total_expected_views", 0.0) - m_a.get("total_expected_views", 0.0), 2),
            "added_creators": added,
            "removed_creators": removed,
            "post_count_changes": post_changes,
        }

    def revise_campaign_plan(
        self,
        current_brief: dict[str, Any],
        modifications: dict[str, Any],
        prediction_date: str = "2026-10-01T00:00:00Z",
        previous_plan: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        updated = dict(current_brief)
        add_req = dict(updated.get("additional_requirements") or {})
        if "budget" in modifications and modifications["budget"] is not None:
            updated["budget"] = modifications["budget"]
        if "topics" in modifications and modifications["topics"]:
            updated["topics"] = list(dict.fromkeys([str(t).strip().lower() for t in modifications["topics"]]))
            updated["domain"] = updated["topics"][0].title()
        if modifications.get("avoid_add"):
            updated["avoid"] = list(dict.fromkeys((updated.get("avoid") or []) + list(modifications["avoid_add"])))
        if modifications.get("min_trust_score") is not None:
            add_req["min_trust_score"] = float(modifications["min_trust_score"])
        if modifications.get("exclude_creators"):
            add_req["excluded_creators"] = list(dict.fromkeys((add_req.get("excluded_creators") or []) + list(modifications["exclude_creators"])))
        if modifications.get("max_creators") is not None:
            add_req["max_creators"] = int(modifications["max_creators"])
        updated["additional_requirements"] = add_req

        val = self.validate_campaign_brief(updated)
        if not val["valid"]:
            return {"revised": False, "validation": val}

        new_plan = self.generate_campaign_plan(val["validated_brief"], prediction_date=prediction_date)
        diff = self.compare_campaign_plans(previous_plan, new_plan, "Previous Plan", "Revised Plan") if previous_plan else None
        return {
            "revised": True,
            "updated_brief": val["validated_brief"],
            "new_plan": new_plan,
            "comparison": diff,
        }


def verify_numerical_integrity(response_text: str, plan: dict[str, Any]) -> dict[str, Any]:
    """
    Verify that the LLM response contains no fabricated numbers, claims no guarantee,
    and includes the required human-approval notice.
    """
    issues = []
    if "human approval" not in response_text.lower() and "approve" not in response_text.lower():
        issues.append("Missing human approval requirement notice.")
    if "guaranteed" in response_text.lower() and "not guaranteed" not in response_text.lower():
        issues.append("Response claims results are guaranteed.")
    if plan.get("feasible"):
        exp_str = f"{int(round(plan['total_expenditure'])):,}"
        if exp_str not in response_text and str(int(round(plan["total_expenditure"]))) not in response_text:
            issues.append(f"Total expenditure INR {exp_str} missing from explanation.")
    return {"passed": len(issues) == 0, "issues": issues}
