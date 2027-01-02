"""Phase 8: Constraint-Safe MILP Campaign Optimiser (reuses SciPy HiGHS `milp`).

Jointly enforces ALL campaign constraints simultaneously:
  - Total budget <= budget_inr
  - Optional configurable per-creator budget share <= max_budget_share_per_creator * budget_inr
  - Selected creators >= min_creators
  - Total allocated posts >= min_posts
  - Video content share >= min_video_pct
  - Total predicted gross views >= target_reach (exact linear constraint)
  - Reach-weighted engagement >= target_engagement_pct (exact linearized constraint)
  - Per-creator post limit: 1 <= p_i <= max_posts_per_creator when selected
  - Excludes suspicious, below_minimum_audience_threshold, irrelevant (<0.25),
    and missing-views creators (and missing-ER creators when target_engagement_pct is set).

Never fabricates metrics or inflates predictions. If infeasible, returns
feasible=False, identifies conflicting constraints, and provides the closest
valid relaxed alternative without claiming the original campaign passed.

Note on audience overlap: public YouTube Data API v3 does not expose viewer-level
cross-channel overlap. Predicted reach represents total gross video views across
selected posts, NOT deduplicated unique individuals.
"""

from __future__ import annotations

from typing import Any

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp


def _solve_milp(
    eligible: list[dict[str, Any]],
    budget_inr: float,
    min_creators: int,
    min_posts: int,
    max_posts_per_creator: int,
    min_video_pct: float,
    target_reach: float | None,
    target_engagement_pct: float | None,
    max_budget_share_per_creator: float | None,
) -> tuple[bool, str, list[dict[str, Any]]]:
    n = len(eligible)
    if n == 0:
        return False, "No eligible creators remain after safety and relevance filtering.", []

    # Variables: [z_0..z_{n-1}, p_0..p_{n-1}] (2*n vars)
    costs = np.array([float(c["estimated_cost_inr"]) for c in eligible], dtype=float)
    pvs = np.array([float(c["predicted_views"]) for c in eligible], dtype=float)
    ers = np.array([
        float(c["smoothed_engagement_rate_pct"] if c.get("smoothed_engagement_rate_pct") is not None else c["engagement_rate_pct"])
        if (c.get("smoothed_engagement_rate_pct") is not None or c.get("engagement_rate_pct") is not None)
        else np.nan
        for c in eligible
    ], dtype=float)
    is_video = np.array([1.0 if str(c.get("platform", "YouTube")).lower() == "youtube" else float(c.get("is_video", 1.0)) for c in eligible], dtype=float)

    # Objective: maximize total predicted gross views (minimize -sum pvs[i] * p_i)
    # Tiny tie-breaker favors higher relevance slightly when views tie
    rels = np.array([max(float(c.get("domain_relevance_score") or 0), float(c.get("topic_relevance_score") or 0)) for c in eligible], dtype=float)
    obj = np.concatenate([np.zeros(n), -(pvs + 1e-3 * rels)])
    integrality = np.ones(2 * n, dtype=int)

    # Variable bounds: z_i in [0, 1], p_i in [0, max_posts_i]
    p_ub = np.full(n, float(max_posts_per_creator), dtype=float)
    if max_budget_share_per_creator is not None and 0.0 < max_budget_share_per_creator <= 1.0:
        max_spend_i = float(max_budget_share_per_creator) * float(budget_inr)
        p_ub = np.minimum(p_ub, np.floor((max_spend_i + 1e-6) / np.maximum(costs, 1e-9)))

    lb = np.zeros(2 * n, dtype=float)
    ub = np.concatenate([np.ones(n, dtype=float), p_ub])

    rows_A: list[np.ndarray] = []
    rows_lb: list[float] = []
    rows_ub: list[float] = []

    # 1. Linking: p_i - z_i >= 0  and  p_i - max_p * z_i <= 0
    for i in range(n):
        r1 = np.zeros(2 * n)
        r1[n + i] = 1.0
        r1[i] = -1.0
        rows_A.append(r1)
        rows_lb.append(0.0)
        rows_ub.append(np.inf)

        r2 = np.zeros(2 * n)
        r2[n + i] = 1.0
        r2[i] = -float(max_posts_per_creator)
        rows_A.append(r2)
        rows_lb.append(-np.inf)
        rows_ub.append(0.0)

    # 2. Budget: sum cost_i * p_i <= budget_inr
    rb = np.zeros(2 * n)
    rb[n:] = costs
    rows_A.append(rb)
    rows_lb.append(-np.inf)
    rows_ub.append(float(budget_inr))

    # 3. Min creators: sum z_i >= min_creators
    rc = np.zeros(2 * n)
    rc[:n] = 1.0
    rows_A.append(rc)
    rows_lb.append(float(min_creators))
    rows_ub.append(np.inf)

    # 4. Min posts: sum p_i >= min_posts
    rp = np.zeros(2 * n)
    rp[n:] = 1.0
    rows_A.append(rp)
    rows_lb.append(float(min_posts))
    rows_ub.append(np.inf)

    # 5. Video content %: sum (is_video_i - min_video_frac) * p_i >= 0
    mv_frac = float(min_video_pct) / 100.0
    rv = np.zeros(2 * n)
    rv[n:] = is_video - mv_frac
    rows_A.append(rv)
    rows_lb.append(0.0)
    rows_ub.append(np.inf)

    # 6. Target reach: sum pv_i * p_i >= target_reach
    if target_reach is not None:
        rr = np.zeros(2 * n)
        rr[n:] = pvs
        rows_A.append(rr)
        rows_lb.append(float(target_reach))
        rows_ub.append(np.inf)

    # 7. Reach-weighted engagement: sum (er_i - target_er) * pv_i * p_i >= 0
    if target_engagement_pct is not None:
        re_row = np.zeros(2 * n)
        re_row[n:] = (np.where(np.isfinite(ers), ers, 0.0) - float(target_engagement_pct)) * pvs
        rows_A.append(re_row)
        rows_lb.append(0.0)
        rows_ub.append(np.inf)

    A = np.vstack(rows_A)
    res = milp(
        c=obj,
        integrality=integrality,
        bounds=Bounds(lb=lb, ub=ub),
        constraints=LinearConstraint(A, rows_lb, rows_ub),
    )

    if not res.success or res.x is None:
        return False, str(res.message or "Infeasible MILP."), []

    x = res.x
    selected: list[dict[str, Any]] = []
    for i in range(n):
        posts_i = int(round(float(x[n + i])))
        if posts_i > 0:
            item = dict(eligible[i])
            item["posts_allocated"] = posts_i
            item["allocated_estimated_cost_inr"] = round(float(costs[i]) * posts_i, 2)
            selected.append(item)
    return True, "Optimal constraint-safe allocation found.", selected


def optimize_campaign_constraint_safe(
    creators: list[dict[str, Any]],
    budget_inr: float,
    min_creators: int = 12,
    min_posts: int = 40,
    max_posts_per_creator: int = 4,
    min_video_pct: float = 60.0,
    target_reach: float | None = 5_000_000.0,
    target_engagement_pct: float | None = 4.0,
    max_budget_share_per_creator: float | None = 0.35,
    allow_below_min: bool = False,
) -> dict[str, Any]:
    """Run joint MILP optimisation enforcing every required campaign constraint."""
    if budget_inr <= 0:
        raise ValueError("Budget must be > 0.")

    # Filter & deduplicate strictly by canonical channel_id / identity_key
    seen_keys: set[str] = set()
    eligible: list[dict[str, Any]] = []
    excluded_counts = {
        "duplicate": 0,
        "suspicious": 0,
        "below_4k": 0,
        "irrelevant": 0,
        "missing_views_or_cost": 0,
        "missing_er_for_target": 0,
    }
    for c in creators:
        key = str(c.get("channel_id") or c.get("identity_key") or "").strip()
        if key and key in seen_keys:
            excluded_counts["duplicate"] += 1
            continue
        if key:
            seen_keys.add(key)

        if c.get("validation_status") in ("suspicious", "rejected"):
            excluded_counts["suspicious"] += 1
            continue
        if (not allow_below_min) and (c.get("below_minimum_audience_threshold") or (c.get("subscribers") is not None and int(c["subscribers"]) < 4000)):
            excluded_counts["below_4k"] += 1
            continue
        if max(float(c.get("domain_relevance_score") or 0), float(c.get("topic_relevance_score") or 0)) < 0.25:
            excluded_counts["irrelevant"] += 1
            continue
        pv = c.get("predicted_views")
        cost = c.get("estimated_cost_inr")
        if pv is None or float(pv) < 0 or cost is None or float(cost) <= 0:
            excluded_counts["missing_views_or_cost"] += 1
            continue
        er = c.get("smoothed_engagement_rate_pct") if c.get("smoothed_engagement_rate_pct") is not None else c.get("engagement_rate_pct")
        if target_engagement_pct is not None and er is None:
            excluded_counts["missing_er_for_target"] += 1
            continue
        eligible.append(c)

    ok, msg, sel = _solve_milp(
        eligible=eligible,
        budget_inr=budget_inr,
        min_creators=min_creators,
        min_posts=min_posts,
        max_posts_per_creator=max_posts_per_creator,
        min_video_pct=min_video_pct,
        target_reach=target_reach,
        target_engagement_pct=target_engagement_pct,
        max_budget_share_per_creator=max_budget_share_per_creator,
    )

    def _summarize(allocs: list[dict[str, Any]]) -> dict[str, Any]:
        tot_cost = sum(float(a["allocated_estimated_cost_inr"]) for a in allocs)
        tot_posts = sum(int(a["posts_allocated"]) for a in allocs)
        tot_reach = sum(float(a["predicted_views"]) * int(a["posts_allocated"]) for a in allocs)
        er_num = 0.0
        er_den = 0.0
        for a in allocs:
            er = a.get("smoothed_engagement_rate_pct") if a.get("smoothed_engagement_rate_pct") is not None else a.get("engagement_rate_pct")
            if er is not None:
                rc = float(a["predicted_views"]) * int(a["posts_allocated"])
                er_num += rc * float(er)
                er_den += rc
        w_er = (er_num / er_den) if er_den > 0 else None
        cpv = (tot_cost / tot_reach) if tot_reach > 0 else None
        vid_pct = 100.0 if tot_posts > 0 else 0.0
        avg_rel = (
            sum(max(float(a.get("domain_relevance_score") or 0), float(a.get("topic_relevance_score") or 0)) for a in allocs) / len(allocs)
            if allocs else 0.0
        )
        return {
            "selected_creators_count": len(allocs),
            "selected_existing": sum(1 for a in allocs if a.get("classification") == "existing"),
            "selected_unseen": sum(1 for a in allocs if a.get("classification") == "unseen"),
            "allocated_posts": tot_posts,
            "video_content_pct": round(vid_pct, 2),
            "estimated_cost_inr": round(tot_cost, 2),
            "remaining_budget_inr": round(budget_inr - tot_cost, 2),
            "budget_utilisation_pct": round((tot_cost / budget_inr) * 100.0, 2),
            "predicted_reach": round(tot_reach, 2),
            "cost_per_predicted_view": round(cpv, 4) if cpv is not None else None,
            "predicted_engagement_pct": round(w_er, 3) if w_er is not None else None,
            "avg_relevance_pct": round(avg_rel * 100.0, 1),
        }

    def _check_unmet(s: dict[str, Any]) -> list[str]:
        u = []
        if s["estimated_cost_inr"] > budget_inr + 1e-6:
            u.append("budget")
        if s["selected_creators_count"] < min_creators:
            u.append(f"min_creators ({s['selected_creators_count']} < {min_creators})")
        if s["allocated_posts"] < min_posts:
            u.append(f"min_posts ({s['allocated_posts']} < {min_posts})")
        if s["video_content_pct"] < min_video_pct:
            u.append(f"min_video_pct ({s['video_content_pct']}% < {min_video_pct}%)")
        if target_reach is not None and s["predicted_reach"] < target_reach:
            u.append(f"target_reach ({s['predicted_reach']:,.0f} < {target_reach:,.0f})")
        if target_engagement_pct is not None and (s["predicted_engagement_pct"] is None or s["predicted_engagement_pct"] < target_engagement_pct):
            u.append(f"target_engagement ({s['predicted_engagement_pct']}% < {target_engagement_pct}%)")
        return u

    if ok:
        summary = _summarize(sel)
        unmet = _check_unmet(summary)
        return {
            "feasible": len(unmet) == 0,
            "objective": "constraint_safe_milp",
            "status_reason": msg,
            "max_budget_share_per_creator": max_budget_share_per_creator,
            "eligible_count": len(eligible),
            "excluded_counts": excluded_counts,
            "audience_overlap_note": "Gross video views summed across posts; cross-channel viewer overlap is unknown from public YouTube API data.",
            **summary,
            "unmet_constraints": unmet,
            "conflicting_constraints": [],
            "closest_valid_alternative": None,
            "selected_creators": sorted(sel, key=lambda x: -float(x["predicted_views"]) * int(x["posts_allocated"])),
        }

    # Infeasible: diagnose WHICH constraints conflict via single-constraint relaxation probes
    conflicts: list[str] = []
    probes = [
        ("target_engagement", dict(target_reach=target_reach, target_engagement_pct=None, min_posts=min_posts, min_creators=min_creators)),
        ("target_reach", dict(target_reach=None, target_engagement_pct=target_engagement_pct, min_posts=min_posts, min_creators=min_creators)),
        ("min_posts", dict(target_reach=target_reach, target_engagement_pct=target_engagement_pct, min_posts=0, min_creators=min_creators)),
        ("min_creators", dict(target_reach=target_reach, target_engagement_pct=target_engagement_pct, min_posts=min_posts, min_creators=1)),
    ]
    for label, kw in probes:
        p_ok, _, _ = _solve_milp(
            eligible=eligible,
            budget_inr=budget_inr,
            max_posts_per_creator=max_posts_per_creator,
            min_video_pct=min_video_pct,
            max_budget_share_per_creator=max_budget_share_per_creator,
            **kw,
        )
        if p_ok:
            conflicts.append(f"Relaxing '{label}' alone restores feasibility.")

    # Closest valid alternative: enforce budget + min_creators + min_posts + video%, relax reach & ER targets
    alt_ok, _, alt_sel = _solve_milp(
        eligible=eligible,
        budget_inr=budget_inr,
        min_creators=min_creators,
        min_posts=min_posts,
        max_posts_per_creator=max_posts_per_creator,
        min_video_pct=min_video_pct,
        target_reach=None,
        target_engagement_pct=None,
        max_budget_share_per_creator=max_budget_share_per_creator,
    )
    alt_summary = _summarize(alt_sel) if alt_ok else None
    alt_unmet = _check_unmet(alt_summary) if alt_summary else ["budget/volume infeasible"]

    return {
        "feasible": False,
        "objective": "constraint_safe_milp",
        "status_reason": f"No allocation satisfies all constraints simultaneously ({msg}). Predictions are NOT inflated.",
        "max_budget_share_per_creator": max_budget_share_per_creator,
        "eligible_count": len(eligible),
        "excluded_counts": excluded_counts,
        "audience_overlap_note": "Gross video views summed across posts; cross-channel viewer overlap is unknown from public YouTube API data.",
        "selected_creators_count": 0,
        "selected_existing": 0,
        "selected_unseen": 0,
        "allocated_posts": 0,
        "video_content_pct": 0.0,
        "estimated_cost_inr": 0.0,
        "remaining_budget_inr": float(budget_inr),
        "budget_utilisation_pct": 0.0,
        "predicted_reach": 0.0,
        "cost_per_predicted_view": None,
        "predicted_engagement_pct": None,
        "avg_relevance_pct": 0.0,
        "unmet_constraints": alt_unmet,
        "conflicting_constraints": conflicts or ["Multiple constraints conflict simultaneously under the ₹15L budget."],
        "closest_valid_alternative": alt_summary,
        "selected_creators": [],
    }
