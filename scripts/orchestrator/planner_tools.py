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

        max_creators = add_req.get("max_creators")
        exact_creators = add_req.get("exact_creators")
        max_posts = add_req.get("max_posts_per_creator")
        min_trust = add_req.get("min_trust_score")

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
            max_creators=max_creators,
            exact_creators=exact_creators,
            max_posts_per_creator=max_posts,
            min_trust_score=min_trust,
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
            "applied_limits": plan.get("applied_limits"),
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
        if modifications.get("max_posts_per_creator") is not None:
            add_req["max_posts_per_creator"] = int(modifications["max_posts_per_creator"])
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


_ONES = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
    "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
    "seventeen": 17, "eighteen": 18, "nineteen": 19,
}
_TENS = {
    "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
}
_SCALES = {
    "hundred": 100, "thousand": 1_000, "lakh": 100_000, "lakhs": 100_000, "lac": 100_000,
    "million": 1_000_000, "crore": 10_000_000, "crores": 10_000_000, "billion": 1_000_000_000,
}
_NUM_WORDS = set(_ONES) | set(_TENS) | set(_SCALES)
_METRIC_AFTER_WORDS = {
    "view", "views", "impression", "impressions", "reach", "eyeball", "eyeballs",
    "post", "posts", "creator", "creators", "trust", "score", "rating", "percent",
    "rupee", "rupees", "inr", "rs", "subscriber", "subscribers", "subs",
}


def _words_to_number(tokens: list[str]) -> float | None:
    total = 0.0
    current = 0.0
    seen = False
    for tok in tokens:
        t = tok.lower()
        if t == "and":
            continue
        if t in _ONES:
            current += _ONES[t]
            seen = True
        elif t in _TENS:
            current += _TENS[t]
            seen = True
        elif t == "hundred":
            current = (current if current > 0 else 1.0) * 100.0
            seen = True
        elif t in _SCALES:
            scale = _SCALES[t]
            current = (current if current > 0 else 1.0) * scale
            total += current
            current = 0.0
            seen = True
        else:
            return None
    if not seen:
        return None
    return total + current


def _replace_written_numbers(text: str) -> str:
    """
    Normalize written-out English cardinal number phrases (e.g., 'one billion views',
    'fifty thousand rupees', 'nine posts') into digit strings so they cannot bypass
    numerical integrity verification. Preserves normal prose like 'one of the best'.
    """
    # Normalize hyphenated tens like "ninety-nine" -> "ninety nine"
    s = re.sub(
        r"\b(twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)-(one|two|three|four|five|six|seven|eight|nine)\b",
        r"\1 \2",
        text,
        flags=re.IGNORECASE,
    )
    # Handle digit + scale word already handled later, but convert pure word sequences
    # Match sequences of number words (allowing 'and' between them)
    word_alt = "|".join(sorted(_NUM_WORDS, key=len, reverse=True))
    pattern = re.compile(rf"\b((?:{word_alt})(?:(?:\s+and)?\s+(?:{word_alt}))*)\b", flags=re.IGNORECASE)

    def _repl(match: re.Match[str]) -> str:
        raw_phrase = match.group(1)
        toks = raw_phrase.split()
        # Preserve unit suffix scale words immediately preceded by digits (e.g., "9.84 lakh", "10 million")
        before_txt = s[:match.start()].rstrip()
        if before_txt and before_txt[-1].isdigit() and toks[0].lower() in _SCALES:
            return raw_phrase
        after_txt = s[match.end():match.end() + 24].lstrip().lower()
        first_after = re.match(r"([a-z]+)", after_txt)
        next_word = first_after.group(1) if first_after else ""
        # Avoid converting lone "one" in prose ("one of the creators") unless followed by metric/scale
        if len(toks) == 1 and toks[0].lower() == "one" and next_word not in _METRIC_AFTER_WORDS:
            return raw_phrase
        # Avoid converting lone "zero" in prose ("zero risk") unless followed by metric/scale or standalone claim
        if len(toks) == 1 and toks[0].lower() == "zero" and next_word not in _METRIC_AFTER_WORDS:
            return raw_phrase
        val = _words_to_number(toks)
        if val is None:
            return raw_phrase
        # Convert phrases >= 10 OR any phrase directly preceding a metric noun
        if val >= 10 or next_word in _METRIC_AFTER_WORDS:
            return f"{int(round(val)):,}" if abs(val - round(val)) < 1e-9 else f"{val:g}"
        return raw_phrase

    return pattern.sub(_repl, s)


def _unit_multiplier(unit: str | None) -> float:
    u = (unit or "").strip().lower()
    if u in {"k", "thousand"}:
        return 1_000.0
    if u in {"l", "lac", "lakh", "lakhs"}:
        return 100_000.0
    if u in {"m", "mn", "million"}:
        return 1_000_000.0
    if u in {"cr", "crore", "crores"}:
        return 10_000_000.0
    if u in {"b", "bn", "billion"}:
        return 1_000_000_000.0
    return 1.0


def _parse_num_token(raw_num: str, unit: str | None = None) -> float | None:
    cleaned = raw_num.replace(",", "").strip()
    if not cleaned:
        return None
    try:
        return float(cleaned) * _unit_multiplier(unit)
    except ValueError:
        return None


def _matches_any(val: float, candidates: list[float], rel_tol: float = 0.005, abs_tol: float = 1.0) -> bool:
    for c in candidates:
        if abs(val - c) <= max(abs_tol, abs(c) * rel_tol):
            return True
    return False


def _recompute_plan_diff(plan_a: dict[str, Any], plan_b: dict[str, Any]) -> dict[str, Any]:
    sel_a = {a["channel_id"]: a for a in plan_a.get("selected_creators", [])}
    sel_b = {b["channel_id"]: b for b in plan_b.get("selected_creators", [])}
    added = [sel_b[cid]["creator_name"] for cid in sel_b if cid not in sel_a]
    removed = [sel_a[cid]["creator_name"] for cid in sel_a if cid not in sel_b]
    post_changes = [
        {"creator": sel_a[cid]["creator_name"], "from_posts": sel_a[cid]["posts_bought"], "to_posts": sel_b[cid]["posts_bought"]}
        for cid in sel_a if cid in sel_b and sel_a[cid]["posts_bought"] != sel_b[cid]["posts_bought"]
    ]
    exp_a = float(plan_a.get("total_expenditure", 0.0))
    exp_b = float(plan_b.get("total_expenditure", 0.0))
    ma = plan_a.get("summary_metrics") or {}
    mb = plan_b.get("summary_metrics") or {}
    ev_a = float(ma.get("total_expected_views", sum(int(a.get("posts_bought", 0)) * float(a.get("expected_views", 0.0)) for a in sel_a.values())))
    ev_b = float(mb.get("total_expected_views", sum(int(b.get("posts_bought", 0)) * float(b.get("expected_views", 0.0)) for b in sel_b.values())))
    return {
        "expenditure_a": exp_a,
        "expenditure_b": exp_b,
        "expenditure_delta": round(exp_b - exp_a, 2),
        "expected_views_a": ev_a,
        "expected_views_b": ev_b,
        "expected_views_delta": round(ev_b - ev_a, 2),
        "added_creators": added,
        "removed_creators": removed,
        "post_count_changes": post_changes,
    }


def _build_verified_number_registry(
    plan: dict[str, Any],
    comparison: dict[str, Any] | None = None,
    previous_plan: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Build structured, type-separated traceability registry distinguishing:
      1. Direct agent/plan numbers (per-category & per-creator)
      2. Deterministically calculated aggregates/ratios
      3. Authoritative plan-diff comparisons (ONLY trusted when recomputed from previous_plan!)
    """
    direct_all: list[float] = []
    calculated_all: list[float] = []
    currency_vals: list[float] = []
    view_vals: list[float] = []
    trust_vals: list[float] = []
    creator_count_vals: list[float] = []
    post_count_vals: list[float] = []
    pct_vals: list[float] = []
    sub_vals: list[float] = []
    trend_vals: list[float] = []
    interval_pairs: list[tuple[float, float]] = []
    by_creator: dict[str, dict[str, Any]] = {}
    unverified_comparison_warning: str | None = None

    def _add(target: list[float], v: Any):
        if v is None or isinstance(v, bool):
            return
        try:
            fv = float(v)
        except (TypeError, ValueError):
            return
        if fv == fv and abs(fv) < float("inf"):
            target.append(fv)
            direct_all.append(fv)

    # Campaign-level direct values
    for key in ("total_budget", "total_expenditure", "remaining_budget"):
        _add(currency_vals, plan.get(key))
    for key in ("eligible_candidates_count", "pre_rejected_count"):
        _add(creator_count_vals, plan.get(key))
    limits = plan.get("applied_limits") or {}
    if limits.get("min_creators") is not None:
        _add(creator_count_vals, limits["min_creators"])
    if limits.get("max_creators") is not None:
        _add(creator_count_vals, limits["max_creators"])
    if limits.get("max_posts_per_creator") is not None:
        _add(post_count_vals, limits["max_posts_per_creator"])
    if limits.get("max_budget_share_per_creator") is not None:
        pct_vals.append(float(limits["max_budget_share_per_creator"]) * 100.0)
    if limits.get("effective_min_trust_score") is not None:
        _add([], limits["effective_min_trust_score"])

    # Summary metrics
    m = plan.get("summary_metrics") or {}
    if m.get("selected_count") is not None:
        _add(creator_count_vals, m["selected_count"])
    if m.get("total_posts") is not None:
        _add(post_count_vals, m["total_posts"])
    if m.get("total_objective_value") is not None:
        _add([], m["total_objective_value"])
    for key in ("total_expected_views", "total_low_80_views", "total_high_80_views"):
        _add(view_vals, m.get(key))
    if m.get("total_low_80_views") is not None and m.get("total_high_80_views") is not None:
        interval_pairs.append((float(m["total_low_80_views"]), float(m["total_high_80_views"])))

    # Creator-level verified agent outputs (selected + strongest rejected)
    all_creators = list(plan.get("selected_creators") or []) + list(plan.get("strongest_rejected_candidates") or [])
    for c in all_creators:
        cname = str(c.get("creator_name", "")).strip()
        c_views: list[float] = []
        c_prices: list[float] = []
        c_trust: list[float] = []
        c_posts: list[float] = []
        c_subs: list[float] = []
        c_intervals: list[tuple[float, float]] = []

        for key in ("price_per_post", "total_cost", "estimated_price_inr", "benchmark_price_inr", "price_range_low_inr", "price_range_high_inr"):
            if key in c and c[key] is not None:
                _add(currency_vals, c[key])
                c_prices.append(float(c[key]))
        for key in ("usual_views", "expected_views", "low_80_views", "high_80_views", "total_expected_views", "total_low_80_views", "total_high_80_views", "risk_adjusted_views", "median_views"):
            if key in c and c[key] is not None:
                _add(view_vals, c[key])
                c_views.append(float(c[key]))
        if c.get("low_80_views") is not None and c.get("high_80_views") is not None:
            pair = (float(c["low_80_views"]), float(c["high_80_views"]))
            interval_pairs.append(pair)
            c_intervals.append(pair)
        if c.get("total_low_80_views") is not None and c.get("total_high_80_views") is not None:
            pair = (float(c["total_low_80_views"]), float(c["total_high_80_views"]))
            interval_pairs.append(pair)
            c_intervals.append(pair)
        if c.get("trust_score") is not None:
            _add(trust_vals, c["trust_score"])
            c_trust.append(float(c["trust_score"]))
        if c.get("posts_bought") is not None:
            _add(post_count_vals, c["posts_bought"])
            c_posts.append(float(c["posts_bought"]))
        if c.get("eligible_previous_post_count") is not None:
            _add(post_count_vals, c["eligible_previous_post_count"])
            c_posts.append(float(c["eligible_previous_post_count"]))
        if c.get("subscribers") is not None:
            _add(sub_vals, c["subscribers"])
            c_subs.append(float(c["subscribers"]))
        if c.get("trend_boost") is not None:
            _add(trend_vals, c["trend_boost"])
        if c.get("engagement_rate_pct") is not None:
            _add(pct_vals, c["engagement_rate_pct"])
        for key in ("utility_per_post", "predicted_result", "low_80", "high_80"):
            if key in c and c[key] is not None:
                _add([], c[key])
        td = c.get("trend_diagnostics") or {}
        if td.get("matched_growth") is not None:
            _add(trend_vals, td["matched_growth"])
        for mt in td.get("matched_topics") or []:
            _add(post_count_vals, mt.get("hit_count"))
            _add(trend_vals, mt.get("predicted_growth"))

        # Creator-specific deterministic calculations
        if c.get("posts_bought") and c.get("expected_views") is not None:
            calc_ev = float(c["posts_bought"]) * float(c["expected_views"])
            calculated_all.append(calc_ev)
            view_vals.append(calc_ev)
            c_views.append(calc_ev)
        if c.get("posts_bought") and c.get("price_per_post") is not None:
            calc_cost = float(c["posts_bought"]) * float(c["price_per_post"])
            calculated_all.append(calc_cost)
            currency_vals.append(calc_cost)
            c_prices.append(calc_cost)
        if c.get("total_cost") and plan.get("total_budget"):
            pct = (float(c["total_cost"]) / float(plan["total_budget"])) * 100.0
            calculated_all.append(pct)
            pct_vals.append(pct)

        if cname:
            by_creator[cname.lower()] = {
                "display_name": cname,
                "views": c_views,
                "prices": c_prices,
                "trust": c_trust,
                "posts": c_posts,
                "subs": c_subs,
                "intervals": c_intervals,
            }

    # Grounded post counts quoted verbatim inside sample_rejected_reasons (e.g., "Only 0 posts in prev 28d (need >= 3)")
    for rr in plan.get("sample_rejected_reasons") or []:
        r_txt = str(rr.get("reason", ""))
        for pm in re.finditer(r"\b(\d+)\s+posts?\b", r_txt, flags=re.IGNORECASE):
            _add(post_count_vals, int(pm.group(1)))

    # Campaign-level deterministic calculations
    budget = float(plan.get("total_budget") or 0.0)
    spent = float(plan.get("total_expenditure") or 0.0)
    remaining = float(plan.get("remaining_budget") if plan.get("remaining_budget") is not None else (budget - spent))
    calculated_all.append(budget - spent)
    currency_vals.append(budget - spent)
    if budget > 0:
        u_pct = (spent / budget) * 100.0
        r_pct = (remaining / budget) * 100.0
        calculated_all.extend([u_pct, r_pct])
        pct_vals.extend([u_pct, r_pct])
    sel = plan.get("selected_creators") or []
    calc_posts = sum(int(a.get("posts_bought", 0)) for a in sel)
    calc_ev_sum = sum(int(a.get("posts_bought", 0)) * float(a.get("expected_views", 0.0)) for a in sel)
    calc_lo_sum = sum(int(a.get("posts_bought", 0)) * float(a.get("low_80_views", 0.0)) for a in sel)
    calc_hi_sum = sum(int(a.get("posts_bought", 0)) * float(a.get("high_80_views", 0.0)) for a in sel)
    creator_count_vals.append(float(len(sel)))
    post_count_vals.append(float(calc_posts))
    calculated_all.extend([float(len(sel)), float(calc_posts), calc_ev_sum, calc_lo_sum, calc_hi_sum])
    view_vals.extend([calc_ev_sum, calc_lo_sum, calc_hi_sum])
    if calc_lo_sum > 0 or calc_hi_sum > 0:
        interval_pairs.append((calc_lo_sum, calc_hi_sum))
    if spent > 0 and calc_ev_sum > 0:
        cpv = spent / calc_ev_sum
        calculated_all.extend([cpv, calc_ev_sum / spent, (spent / calc_ev_sum) * 1000.0])
        currency_vals.extend([cpv, (spent / calc_ev_sum) * 1000.0])

    # Authoritative plan comparison: recompute ONLY from (previous_plan, plan)!
    # Never trust unverified caller-supplied comparison= numbers without previous_plan!
    if isinstance(previous_plan, dict):
        auth_diff = _recompute_plan_diff(previous_plan, plan)
        for key in ("expenditure_a", "expenditure_b", "expenditure_delta"):
            _add(currency_vals, abs(float(auth_diff[key])))
        for key in ("expected_views_a", "expected_views_b", "expected_views_delta"):
            _add(view_vals, abs(float(auth_diff[key])))
        for pc in auth_diff.get("post_count_changes") or []:
            _add(post_count_vals, pc.get("from_posts"))
            _add(post_count_vals, pc.get("to_posts"))
        creator_count_vals.extend([float(len(auth_diff["added_creators"])), float(len(auth_diff["removed_creators"]))])
        # Also include previous_plan's creator counts / total posts / budget
        prev_sel = previous_plan.get("selected_creators") or []
        creator_count_vals.append(float(len(prev_sel)))
        post_count_vals.append(float(sum(int(a.get("posts_bought", 0)) for a in prev_sel)))
        if previous_plan.get("total_budget") is not None:
            _add(currency_vals, previous_plan["total_budget"])
    elif isinstance(comparison, dict):
        unverified_comparison_warning = "Unverified comparison dict provided without previous_plan; comparison values ignored."

    # Strictly typed general fallback pool (NO flat rule_constants pollution!)
    # General uncontextualized values must match direct or calculated outputs of this plan
    all_allowed = list(direct_all) + list(calculated_all)

    return {
        "direct_all": direct_all,
        "calculated_all": calculated_all,
        "all_allowed": all_allowed,
        "currency_vals": currency_vals,
        "view_vals": view_vals,
        "trust_vals": trust_vals,
        "creator_count_vals": creator_count_vals,
        "post_count_vals": post_count_vals,
        "pct_vals": pct_vals,
        "sub_vals": sub_vals,
        "trend_vals": trend_vals,
        "interval_pairs": interval_pairs,
        "by_creator": by_creator,
        "unverified_comparison_warning": unverified_comparison_warning,
    }


def _find_all_creator_mentions(text: str, by_creator: dict[str, dict[str, Any]]) -> list[tuple[int, int, dict[str, Any]]]:
    low = text.lower()
    found: list[tuple[int, int, dict[str, Any]]] = []
    occupied: list[tuple[int, int]] = []
    for cname_low in sorted(by_creator.keys(), key=len, reverse=True):
        if not cname_low:
            continue
        start = 0
        while True:
            idx = low.find(cname_low, start)
            if idx == -1:
                break
            end = idx + len(cname_low)
            if not any(not (end <= os_ or idx >= oe) for os_, oe in occupied):
                occupied.append((idx, end))
                found.append((idx, end, by_creator[cname_low]))
            start = end
    found.sort(key=lambda x: x[0])
    return found


def _creator_for_span(span_start: int, mentions: list[tuple[int, int, dict[str, Any]]]) -> dict[str, Any] | None:
    """Bind a numeric claim to the nearest preceding creator mention (or nearest following if none precedes)."""
    if not mentions:
        return None
    if len(mentions) == 1:
        return mentions[0][2]
    preceding = [m for m in mentions if m[0] <= span_start]
    if preceding:
        return max(preceding, key=lambda m: m[1])[2]
    return mentions[0][2]


def _split_clauses(text: str) -> list[str]:
    """Split on newlines, semicolons, sentence-ending periods (never decimals), and contrast connectors."""
    raw_segs = [seg.strip() for seg in re.split(r"[\n;]+|\.(?=\s|$)", text) if seg.strip()]
    out: list[str] = []
    for seg in raw_segs:
        parts = [p.strip() for p in re.split(r"\b(?:while|whereas|but)\b", seg, flags=re.IGNORECASE) if p.strip()]
        out.extend(parts)
    return out


def verify_numerical_integrity(
    response_text: str,
    plan: dict[str, Any],
    comparison: dict[str, Any] | None = None,
    previous_plan: dict[str, Any] | None = None,
    require_expenditure: bool = True,
    campaign_name: str | None = None,
) -> dict[str, Any]:
    """
    Semantically verify that an LLM response contains no fabricated numbers, written-out
    number exploits, alternative trust wording, unit-mismatched metrics (e.g., price disguised
    as impressions), rule-constant collisions, unsupported single-digit counts, same-sentence
    creator swaps, or unverified comparison passthroughs.
    """
    issues: list[str] = []
    verified_numbers: list[dict[str, Any]] = []
    unsupported_numbers: list[dict[str, Any]] = []
    entity_checks: list[dict[str, Any]] = []

    if not isinstance(response_text, str) or not response_text.strip():
        return {
            "passed": False,
            "issues": ["Empty response text."],
            "verified_count": 0,
            "unsupported_numbers": [],
            "entity_checks": [],
        }

    # Normalize written-out cardinal numbers BEFORE any regex checks
    normalized_text = _replace_written_numbers(response_text)

    if "human approval" not in response_text.lower() and "approve" not in response_text.lower():
        issues.append("Missing human approval requirement notice.")
    if "guaranteed" in response_text.lower() and "not guaranteed" not in response_text.lower():
        issues.append("Response claims results are guaranteed.")
    if require_expenditure and plan.get("feasible"):
        exp_val = float(plan["total_expenditure"])
        exp_int = int(round(exp_val))
        exp_str = f"{exp_int:,}"
        exp_found = (exp_str in normalized_text) or (str(exp_int) in normalized_text)
        if not exp_found:
            for cm in re.finditer(r"(?:\b(?:inr|rs\.?)|₹)\s*([+\-]?\d[\d,]*(?:\.\d+)?)\s*(k|m|mn|million|l|lac|lakh|lakhs|cr|crore|crores|b|bn|billion)?\b", normalized_text, flags=re.IGNORECASE):
                cv = _parse_num_token(cm.group(1), cm.group(2))
                if cv is not None and abs(cv - exp_val) <= max(1.0, abs(exp_val) * 0.005):
                    exp_found = True
                    break
        if not exp_found:
            issues.append(f"Total expenditure INR {exp_str} missing from explanation.")

    reg = _build_verified_number_registry(plan, comparison=comparison, previous_plan=previous_plan)
    if reg["unverified_comparison_warning"]:
        issues.append(reg["unverified_comparison_warning"])

    for seg in _split_clauses(normalized_text):
        seg_clean = re.sub(r"\b20\d{2}-\d{2}-\d{2}(?:T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2}))?\b", "", seg)
        seg_clean = re.sub(r"^\s*\d+[.)]\s+", "", seg_clean)
        seg_clean = re.sub(r"\b80%\s*(?:ci|prediction\s+intervals?|view\s+intervals?|view\s+ranges?|confidence\s+intervals?|forecast\s+intervals?|intervals?|ranges?)\b", "", seg_clean, flags=re.IGNORECASE)
        seg_clean = re.sub(r"\b(?:next\s+|prev(?:ious)?\s+|last\s+)?(?:28|7|14)\s*[- ]?days?\b", "", seg_clean, flags=re.IGNORECASE)
        seg_clean = re.sub(r"\b(?:4|8)\s*w\b", "", seg_clean, flags=re.IGNORECASE)
        seg_clean = re.sub(r"\b1\s*M\+", "", seg_clean, flags=re.IGNORECASE)

        mentions = _find_all_creator_mentions(seg_clean, reg["by_creator"])
        consumed_spans: list[tuple[int, int]] = []

        def _is_consumed(s: int, e: int) -> bool:
            return any(not (e <= cs or s >= ce) for cs, ce in consumed_spans)

        # 1a. Trust score / rating / trustworthiness / credibility / authenticity (prefix form)
        trust_pats = [
            r"(?:trust(?:\s*(?:score|rating|level|index|value))?|trustworthiness|credibility(?:\s*(?:score|rating))?|authenticity(?:\s*(?:score|rating))?)\s*(?:of|is|at|was|:|=)?\s*(\d+(?:\.\d+)?)\s*(?:/\s*100|%)?",
            r"(\d+(?:\.\d+)?)\s*/\s*100\s+(?:trust(?:\s*(?:score|rating))?|credibility|authenticity)",
        ]
        for pat in trust_pats:
            for m in re.finditer(pat, seg_clean, flags=re.IGNORECASE):
                if _is_consumed(*m.span()):
                    continue
                val = _parse_num_token(m.group(1))
                if val is None:
                    continue
                consumed_spans.append(m.span())
                ctx = _creator_for_span(m.start(), mentions)
                allowed_trust = ctx["trust"] if (ctx and ctx["trust"]) else reg["trust_vals"]
                if _matches_any(val, allowed_trust, rel_tol=0.005, abs_tol=0.15):
                    verified_numbers.append({"kind": "trust_score", "value": val, "creator": ctx["display_name"] if ctx else None, "source": "agent_output"})
                    entity_checks.append({"kind": "trust_score", "value": val, "creator": ctx["display_name"] if ctx else None, "passed": True})
                else:
                    reason = (
                        f"Unsupported trust score {val:g} for {ctx['display_name']} (expected {allowed_trust})."
                        if ctx else f"Unsupported trust score {val:g} (not in plan creator trust scores)."
                    )
                    issues.append(reason)
                    unsupported_numbers.append({"kind": "trust_score", "value": val, "raw": m.group(0), "reason": reason})
                    entity_checks.append({"kind": "trust_score", "value": val, "creator": ctx["display_name"] if ctx else None, "passed": False})

        # 2. Prediction interval checks: [low - high] or [low, high]
        for m in re.finditer(r"\[\s*(\d[\d,]*(?:\.\d+)?)\s*(k|m|mn|million|l|lac|lakh|lakhs|cr|crore|b|bn|billion)?\s*(?:–|—|-|,|to)\s*(\d[\d,]*(?:\.\d+)?)\s*(k|m|mn|million|l|lac|lakh|lakhs|cr|crore|b|bn|billion)?\s*\]", seg_clean, flags=re.IGNORECASE):
            if _is_consumed(*m.span()):
                continue
            lo = _parse_num_token(m.group(1), m.group(2))
            hi = _parse_num_token(m.group(3), m.group(4))
            if lo is None or hi is None:
                continue
            consumed_spans.append(m.span())
            ctx = _creator_for_span(m.start(), mentions)
            pairs = ctx["intervals"] if (ctx and ctx["intervals"]) else reg["interval_pairs"]
            ok = any(_matches_any(lo, [p[0]], rel_tol=0.01, abs_tol=1.5) and _matches_any(hi, [p[1]], rel_tol=0.01, abs_tol=1.5) for p in pairs)
            if ok:
                verified_numbers.append({"kind": "prediction_interval", "value": [lo, hi], "creator": ctx["display_name"] if ctx else None, "source": "agent_output"})
            else:
                reason = f"Unsupported prediction interval [{lo:,.0f}, {hi:,.0f}]."
                issues.append(reason)
                unsupported_numbers.append({"kind": "prediction_interval", "value": [lo, hi], "raw": m.group(0), "reason": reason})

        # 3. Currency / price / budget claims
        for m in re.finditer(r"(?:\b(?:inr|rs\.?)|₹)\s*([+\-]?\d[\d,]*(?:\.\d+)?)\s*(k|m|mn|million|l|lac|lakh|lakhs|cr|crore|crores|b|bn|billion)?\b", seg_clean, flags=re.IGNORECASE):
            if _is_consumed(*m.span()):
                continue
            val = _parse_num_token(m.group(1), m.group(2))
            if val is None:
                continue
            consumed_spans.append(m.span())
            ctx = _creator_for_span(m.start(), mentions)
            val_abs = abs(val)
            post_tail = seg_clean[m.end():m.end() + 14].lower()
            if ctx and ("/post" in post_tail or "per post" in post_tail) and ctx["prices"]:
                ok = _matches_any(val_abs, ctx["prices"], rel_tol=0.01, abs_tol=1.0)
            else:
                ok = _matches_any(val_abs, reg["currency_vals"], rel_tol=0.01, abs_tol=1.0)
            if ok:
                verified_numbers.append({"kind": "currency_inr", "value": val, "source": "direct_or_calculated_currency"})
            else:
                reason = f"Unsupported INR amount {m.group(0).strip()} (does not match verified budget, cost, or rate card values)."
                issues.append(reason)
                unsupported_numbers.append({"kind": "currency_inr", "value": val, "raw": m.group(0), "reason": reason})

        # 4. Views / impressions / reach claims (checked STRICTLY against view_vals — never prices!)
        view_pats = [
            r"([+\-]?\d[\d,]*(?:\.\d+)?)\s*(k|m|mn|million|l|lac|lakh|lakhs|cr|crore|crores|b|bn|billion)?\s+(?:expected\s+|predicted\s+|realized\s+|usual\s+|total\s+|estimated\s+|average\s+)?(?:views?|impressions?|reach|eyeballs?)\b",
            r"(?:views?|impressions?|reach)\s*(?:of|is|at|:|=)\s*([+\-]?\d[\d,]*(?:\.\d+)?)\s*(k|m|mn|million|l|lac|lakh|lakhs|cr|crore|crores|b|bn|billion)?\b",
        ]
        for pat in view_pats:
            for m in re.finditer(pat, seg_clean, flags=re.IGNORECASE):
                if _is_consumed(*m.span()):
                    continue
                val = _parse_num_token(m.group(1), m.group(2))
                if val is None:
                    continue
                consumed_spans.append(m.span())
                ctx = _creator_for_span(m.start(), mentions)
                val_abs = abs(val)
                is_campaign_scope = ("total" in m.group(0).lower() or "campaign" in seg_clean.lower() or "delta" in seg_clean.lower())
                allowed_v = ctx["views"] if (ctx and ctx["views"] and not is_campaign_scope) else reg["view_vals"]
                if _matches_any(val_abs, allowed_v, rel_tol=0.01, abs_tol=2.0) or (is_campaign_scope and _matches_any(val_abs, reg["view_vals"], rel_tol=0.01, abs_tol=2.0)):
                    verified_numbers.append({"kind": "views_or_impressions", "value": val, "creator": ctx["display_name"] if ctx else None, "source": "agent_output_or_calculated"})
                else:
                    reason = (
                        f"Unsupported view/impression count {m.group(0).strip()} for {ctx['display_name']}."
                        if ctx else f"Unsupported view/impression count {m.group(0).strip()}."
                    )
                    issues.append(reason)
                    unsupported_numbers.append({"kind": "views_or_impressions", "value": val, "raw": m.group(0), "reason": reason})

        # 5. Creator counts (NEVER authorized by flat rule_constants like 85!)
        for m in re.finditer(r"(\d+(?:\.\d+)?)\s*(?:\([^)]*\)\s*)?creators?\b", seg_clean, flags=re.IGNORECASE):
            if _is_consumed(*m.span()):
                continue
            val = _parse_num_token(m.group(1))
            if val is None:
                continue
            consumed_spans.append(m.span())
            prefix_ctx = seg_clean[max(0, m.start() - 18):m.start()].lower()
            is_rule_phrase = any(kw in prefix_ctx for kw in ("at least", "minimum", "min ", "maximum", "max ", "up to", "no more than"))
            rule_creator_ok = is_rule_phrase and val in {2.0, 4.0}
            if rule_creator_ok or _matches_any(val, reg["creator_count_vals"], rel_tol=0.001, abs_tol=0.01):
                verified_numbers.append({"kind": "creator_count", "value": val, "source": "verified_plan_count"})
            else:
                reason = f"Unsupported creator count '{m.group(0).strip()}' (expected one of {sorted(set(int(x) for x in reg['creator_count_vals']))})."
                issues.append(reason)
                unsupported_numbers.append({"kind": "creator_count", "value": val, "raw": m.group(0), "reason": reason})

        # 6. Post counts (NO single-digit skip — '9 posts' is caught!)
        for m in re.finditer(r"(\d+(?:\.\d+)?)\s*posts?\b", seg_clean, flags=re.IGNORECASE):
            if _is_consumed(*m.span()):
                continue
            val = _parse_num_token(m.group(1))
            if val is None:
                continue
            consumed_spans.append(m.span())
            ctx = _creator_for_span(m.start(), mentions)
            prefix_ctx = seg_clean[max(0, m.start() - 18):m.start()].lower()
            is_rule_phrase = any(kw in prefix_ctx for kw in ("at least", "minimum", "maximum", "max ", "up to", "no more than"))
            rule_post_ok = is_rule_phrase and val in {3.0, 10.0}
            allowed_p = ctx["posts"] if (ctx and ctx["posts"] and "total" not in prefix_ctx and "across" not in prefix_ctx) else reg["post_count_vals"]
            if rule_post_ok or _matches_any(val, allowed_p, rel_tol=0.001, abs_tol=0.01):
                verified_numbers.append({"kind": "post_count", "value": val, "creator": ctx["display_name"] if ctx else None, "source": "verified_plan_count"})
            else:
                reason = (
                    f"Unsupported post count '{m.group(0).strip()}' for {ctx['display_name']} (expected {allowed_p})."
                    if ctx else f"Unsupported post count '{m.group(0).strip()}'."
                )
                issues.append(reason)
                unsupported_numbers.append({"kind": "post_count", "value": val, "raw": m.group(0), "reason": reason})

        # 7. Percentage claims
        for m in re.finditer(r"(\d+(?:\.\d+)?)\s*%", seg_clean):
            if _is_consumed(*m.span()):
                continue
            val = _parse_num_token(m.group(1))
            if val is None:
                continue
            consumed_spans.append(m.span())
            ctx_txt = seg_clean[max(0, m.start() - 20):min(len(seg_clean), m.end() + 20)].lower()
            is_cap_rule = val == 35.0 and any(k in ctx_txt for k in ("share", "cap", "limit", "max", "no more than"))
            if is_cap_rule or _matches_any(val, reg["pct_vals"], rel_tol=0.01, abs_tol=0.2):
                verified_numbers.append({"kind": "percentage", "value": val, "source": "verified_calculated_pct"})
            else:
                reason = f"Unsupported percentage '{m.group(0).strip()}'."
                issues.append(reason)
                unsupported_numbers.append({"kind": "percentage", "value": val, "raw": m.group(0), "reason": reason})

        # 8. Subscribers claims
        for m in re.finditer(r"(\d[\d,]*(?:\.\d+)?)\s*(k|m|mn|million|l|lac|lakh|lakhs|cr|crore)?\s+(?:subs|subscribers|followers)\b", seg_clean, flags=re.IGNORECASE):
            if _is_consumed(*m.span()):
                continue
            val = _parse_num_token(m.group(1), m.group(2))
            if val is None:
                continue
            consumed_spans.append(m.span())
            ctx = _creator_for_span(m.start(), mentions)
            allowed_s = ctx["subs"] if (ctx and ctx["subs"]) else reg["sub_vals"]
            if _matches_any(val, allowed_s, rel_tol=0.01, abs_tol=2.0):
                verified_numbers.append({"kind": "subscribers", "value": val, "creator": ctx["display_name"] if ctx else None, "source": "agent_output"})
            else:
                reason = f"Unsupported subscriber count '{m.group(0).strip()}'."
                issues.append(reason)
                unsupported_numbers.append({"kind": "subscribers", "value": val, "raw": m.group(0), "reason": reason})

        # 9. Any remaining standalone numbers (>= 10 or containing commas/decimals) — NO rule_constants fallback!
        # Mask ONLY the exact literal verified campaign_name (must contain letters and len >= 4) so echoed
        # titles like "EduNext – AI Learning Revolution 2027" do not trigger false positives, while keeping
        # ALL labeled checks (Steps 1–8) and standalone numbers outside the name strictly fail-closed.
        seg_general = seg_clean
        raw_cname = campaign_name if campaign_name is not None else (
            plan.get("campaign_name") or (plan.get("brief") or {}).get("campaign_name")
        )
        if isinstance(raw_cname, str):
            cname_lit = raw_cname.strip()
            if len(cname_lit) >= 4 and re.search(r"[A-Za-z]", cname_lit):
                seg_general = seg_general.replace(cname_lit, " " * len(cname_lit))

        for m in re.finditer(r"(?<![A-Za-z0-9_])(\d[\d,]*(?:\.\d+)?)(?![A-Za-z0-9_])", seg_general):
            if _is_consumed(*m.span()):
                continue
            raw_tok = m.group(1)
            val = _parse_num_token(raw_tok)
            if val is None:
                continue
            if val < 10 and "," not in raw_tok and "." not in raw_tok:
                continue
            if _matches_any(val, reg["all_allowed"], rel_tol=0.01, abs_tol=1.5):
                verified_numbers.append({"kind": "general", "value": val, "source": "verified_registry"})
            else:
                reason = f"Unsupported numeric claim '{raw_tok}' (no matching agent output or verified calculation)."
                issues.append(reason)
                unsupported_numbers.append({"kind": "general", "value": val, "raw": raw_tok, "reason": reason})

    return {
        "passed": len(issues) == 0,
        "issues": issues,
        "verified_count": len(verified_numbers),
        "unsupported_numbers": unsupported_numbers,
        "entity_checks": entity_checks,
    }


def verify_evidence_integrity(response_text: str, evidence: dict[str, Any]) -> dict[str, Any]:
    """Verify explain_creator LLM output strictly against that creator's evidence payload."""
    if not evidence or not evidence.get("found"):
        return {
            "passed": "not found" in (response_text or "").lower() or "human approval" in (response_text or "").lower(),
            "issues": [] if ("not found" in (response_text or "").lower()) else ["Unfounded creator claim when evidence was not found."],
            "verified_count": 0,
            "unsupported_numbers": [],
            "entity_checks": [],
        }
    ii = evidence.get("influencer_intel") or {}
    ca = evidence.get("campaign_auditor") or {}
    ts = evidence.get("trend_scout") or {}
    synth_plan = {
        "feasible": True,
        "total_budget": evidence.get("total_cost") or 0.0,
        "total_expenditure": evidence.get("total_cost") or 0.0,
        "remaining_budget": 0.0,
        "summary_metrics": {"selected_count": 1 if evidence.get("status") == "SELECTED" else 0, "total_posts": evidence.get("posts_bought", 0)},
        "selected_creators": [{
            "creator_name": evidence.get("creator_name", ""),
            "channel_id": evidence.get("channel_id", ""),
            "subscribers": evidence.get("subscribers"),
            "price_per_post": evidence.get("price_per_post"),
            "total_cost": evidence.get("total_cost"),
            "posts_bought": evidence.get("posts_bought", 0),
            "usual_views": ii.get("usual_views"),
            "expected_views": ii.get("expected_views"),
            "low_80_views": ii.get("low_80_views"),
            "high_80_views": ii.get("high_80_views"),
            "trust_score": ca.get("trust_score"),
            "trend_boost": ts.get("trend_boost", 1.0),
            "trend_diagnostics": ts,
        }],
        "strongest_rejected_candidates": [],
    }
    return verify_numerical_integrity(response_text, synth_plan, require_expenditure=False)
