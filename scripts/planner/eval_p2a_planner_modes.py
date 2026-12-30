"""P2-A: Isolated Intelligent Planner Objective Mode Evaluation (TUNING ONLY).

Zero production code modified. Zero final_test access.
Evaluates three objective modes under the EXACT SAME hard MILP constraints:
  1. max_views (current production default)
  2. risk_adjusted_portfolio (causal uncertainty-width risk penalty)
  3. engagement_weighted_reach (causal like-rate engagement quality multiplier)

Compares against MostFollowed and PlannerBaseline, and runs single-agent ablations
(no_trend_scout, no_influencer_intel, no_campaign_auditor) for every mode.
"""

import json
import os
import sys
from pathlib import Path
import numpy as np
import pandas as pd

# Strictly keep P2-B Campaign Auditor OFF by default
os.environ["CAMPAIGN_AUDITOR_P2_ENABLED"] = "false"

BASE_DIR = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

from baselines import run_most_followed_baseline, run_planner_baseline
from eligibility import filter_eligible_creators
from evaluate_5date_realized import DEFAULT_BRIEF, SPLIT_DATES, compute_realized_28d, validate_constraints
from optimizer import solve_budget_allocation
from planner_agent import PlannerAgent
from rate_card import get_rate_card_price

OUT_JSON = BASE_DIR / "reports" / "p2" / "p2a_planner_modes_tuning.json"
BUDGET = 1_000_000.0
TUNING_DATES = SPLIT_DATES["tuning"]


def hhi(values: list[float]) -> float:
    arr = np.array([max(0.0, float(v)) for v in values], dtype=float)
    s = float(arr.sum())
    if s <= 0:
        return 0.0
    shares = arr / s
    return float(np.sum(shares * shares))


def gini(values: list[float]) -> float:
    arr = np.sort(np.array([max(0.0, float(v)) for v in values], dtype=float))
    n = len(arr)
    s = float(arr.sum())
    if n == 0 or s <= 0:
        return 0.0
    idx = np.arange(1, n + 1, dtype=float)
    return float((2.0 * np.sum(idx * arr) / (n * s)) - ((n + 1.0) / n))


def concentration_metrics(allocs: list[dict]) -> dict:
    if not allocs:
        return {
            "top2_view_share_pct": 0.0,
            "top5_view_share_pct": 0.0,
            "spend_hhi": 0.0,
            "view_hhi": 0.0,
            "spend_gini": 0.0,
            "view_gini": 0.0,
        }
    costs = [float(a["total_cost"]) for a in allocs]
    exp_vs = [float(a["posts_bought"]) * float(a.get("expected_views", a.get("usual_views", 0.0))) for a in allocs]
    s_v = sum(exp_vs)
    sv = sorted(exp_vs, reverse=True)
    top2 = 100.0 * sum(sv[:2]) / s_v if s_v > 0 else 0.0
    top5 = 100.0 * sum(sv[:5]) / s_v if s_v > 0 else 0.0
    return {
        "top2_view_share_pct": round(top2, 2),
        "top5_view_share_pct": round(top5, 2),
        "spend_hhi": round(hhi(costs), 4),
        "view_hhi": round(hhi(exp_vs), 4),
        "spend_gini": round(gini(costs), 4),
        "view_gini": round(gini(exp_vs), 4),
    }


def attach_causal_engagement(candidates: list[dict], videos_df: pd.DataFrame, pred_dt: pd.Timestamp) -> list[dict]:
    """Compute strictly causal median like-rate from posts <= pred_dt - 7d (latest 10)."""
    v_lag = videos_df[videos_df["published_dt"] <= pred_dt - pd.Timedelta(days=7)]
    enriched = []
    for c in candidates:
        cid = str(c["channel_id"]).strip()
        lag_v = v_lag[v_lag["channel_id"].astype(str).str.strip() == cid].sort_values("published_dt").tail(10)
        vs = pd.to_numeric(lag_v["views"], errors="coerce").values.astype(float)
        ls = pd.to_numeric(lag_v["likes"], errors="coerce").values.astype(float)
        valid = np.isfinite(vs) & np.isfinite(ls) & (vs > 0) & (ls >= 0)
        med_lr = float(np.median(ls[valid] / vs[valid])) if valid.any() else 0.0
        nc = dict(c)
        nc["causal_median_like_rate"] = med_lr
        enriched.append(nc)
    return enriched


def reweight_candidates(candidates: list[dict], mode: str) -> list[dict]:
    out = []
    for c in candidates:
        nc = dict(c)
        base_u = float(c["utility_per_post"])
        exp_v = float(c["expected_views"])
        lo_v = float(c["low_80_views"])
        hi_v = float(c["high_80_views"])
        if mode == "max_views":
            nc["utility_per_post"] = base_u
        elif mode == "risk_adjusted_portfolio":
            # Penalize wide 80% relative prediction intervals (linearized causal risk adjustment)
            rel_width = min(3.0, max(0.0, (hi_v - lo_v) / max(exp_v, 1.0)))
            risk_factor = 1.0 / (1.0 + 0.50 * rel_width)
            nc["utility_per_post"] = float(base_u * risk_factor)
        elif mode == "engagement_weighted_reach":
            # Reward causal organic like-rate quality (capped at 10% to prevent synthetic gaming)
            lr = min(0.10, max(0.0, float(c.get("causal_median_like_rate", 0.0))))
            nc["utility_per_post"] = float(base_u * (1.0 + 10.0 * lr))
        else:
            raise ValueError(mode)
        out.append(nc)
    return out


def build_candidate_pool(planner: PlannerAgent, c_df, v_df, d_str: str, brief: dict, use_intel=True, use_trend=True, use_auditor=True):
    """Extract full candidate pool with exact PlannerAgent utilities (no solver changes)."""
    plan = planner.build_plan(
        brief, c_df, v_df, d_str, BUDGET,
        use_influencer_intel=use_intel,
        use_trend_scout=use_trend,
        use_campaign_auditor=use_auditor,
    )
    # Reconstruct full candidate pool via a high-budget non-truncating call? No — better: merge selected + strongest_rejected isn't enough.
    # Instead, temporarily intercept solve_budget_allocation inside planner_agent module to capture exact candidates passed to MILP.
    import planner_agent as pa_mod
    captured = {}
    orig_solve = pa_mod.solve_budget_allocation

    def _cap_solve(cands, **kwargs):
        captured["candidates"] = [dict(x) for x in cands]
        captured["kwargs"] = dict(kwargs)
        return orig_solve(cands, **kwargs)

    pa_mod.solve_budget_allocation = _cap_solve
    try:
        planner.build_plan(
            brief, c_df, v_df, d_str, BUDGET,
            use_influencer_intel=use_intel,
            use_trend_scout=use_trend,
            use_campaign_auditor=use_auditor,
        )
    finally:
        pa_mod.solve_budget_allocation = orig_solve
    return captured["candidates"], captured["kwargs"]


def run_eval_row(allocs: list[dict], v_df: pd.DataFrame, d_str: str, budget: float) -> dict:
    r = compute_realized_28d(allocs, v_df, d_str, budget)
    r.update(concentration_metrics(allocs))
    r["sum_util"] = round(sum(float(a.get("utility_per_post", 0.0)) * int(a["posts_bought"]) for a in allocs), 2)
    r["alloc_map"] = {str(a["channel_id"]).strip(): int(a["posts_bought"]) for a in allocs}
    return r


def main():
    c_df = pd.read_csv(BASE_DIR / "data" / "master_creators.csv")
    v_df = pd.read_csv(BASE_DIR / "data" / "processed" / "processed_videos.csv")
    v_df["published_dt"] = pd.to_datetime(v_df["published_at"], utc=True, errors="coerce")
    planner = PlannerAgent(use_v2_router=True)
    brief = dict(DEFAULT_BRIEF)

    modes = ["max_views", "risk_adjusted_portfolio", "engagement_weighted_reach"]
    variants = ["full", "no_trend_scout", "no_influencer_intel", "no_campaign_auditor"]

    agg = {}
    for key in ["most_followed", "planner_baseline"] + [f"{m}__{v}" for m in modes for v in variants]:
        agg[key] = {
            "realized": 0.0, "expected": 0.0, "spent": 0.0, "creators": 0, "posts": 0,
            "errors": 0, "top2": [], "top5": [], "spend_hhi": [], "view_hhi": [],
            "spend_gini": [], "view_gini": [], "sum_util": 0.0, "alloc_maps": [],
        }

    for d_str in TUNING_DATES:
        pred_dt = pd.to_datetime(d_str, utc=True)
        # Baselines (identical to evaluate_5date_realized.py)
        elig_df, _ = filter_eligible_creators(c_df, v_df, brief, pred_dt, 3, 10)
        v_lag = v_df[v_df["published_dt"] <= pred_dt - pd.Timedelta(days=7)]
        base_cands = []
        for _, crow in elig_df.iterrows():
            cid = str(crow["channel_id"]).strip()
            subs = int(crow["subscribers"])
            band, price = get_rate_card_price(subs)
            lag_v = v_lag[v_lag["channel_id"].astype(str).str.strip() == cid].sort_values("published_dt").tail(10)
            usual = float(np.median(pd.to_numeric(lag_v["views"], errors="coerce").values))
            base_cands.append({
                "channel_id": cid, "creator_name": crow["creator_name"], "domain": str(crow["domain"]),
                "subscribers": subs, "rate_card_band": band, "price_per_post": price,
                "usual_views": usual, "expected_views": usual,
                "low_80_views": usual * 0.5, "high_80_views": usual * 1.5,
            })

        for bname, allocs in [
            ("most_followed", run_most_followed_baseline(base_cands, BUDGET)["allocations"]),
            ("planner_baseline", run_planner_baseline(base_cands, BUDGET)["allocations"]),
        ]:
            rr = run_eval_row(allocs, v_df, d_str, BUDGET)
            t = agg[bname]
            t["realized"] += rr["realized_28d_views"]
            t["expected"] += rr["predicted_views"]
            t["spent"] += rr["spent_inr"]
            t["creators"] += rr["creators"]
            t["posts"] += rr["posts_bought"]
            t["errors"] += len(rr["constraint_errors"])
            t["top2"].append(rr["top2_view_share_pct"])
            t["top5"].append(rr["top5_view_share_pct"])
            t["spend_hhi"].append(rr["spend_hhi"])
            t["view_hhi"].append(rr["view_hhi"])
            t["spend_gini"].append(rr["spend_gini"])
            t["view_gini"].append(rr["view_gini"])
            t["alloc_maps"].append(rr["alloc_map"])

        # Candidate pools for full + 3 ablations
        for vname, (ui, ut, ua) in [
            ("full", (True, True, True)),
            ("no_trend_scout", (True, False, True)),
            ("no_influencer_intel", (False, True, True)),
            ("no_campaign_auditor", (True, True, False)),
        ]:
            cands, kwargs = build_candidate_pool(planner, c_df, v_df, d_str, brief, ui, ut, ua)
            cands = attach_causal_engagement(cands, v_df, pred_dt)
            for m in modes:
                rcands = reweight_candidates(cands, m)
                sol = solve_budget_allocation(rcands, **kwargs)
                rr = run_eval_row(sol.get("allocations", []), v_df, d_str, BUDGET)
                t = agg[f"{m}__{vname}"]
                t["realized"] += rr["realized_28d_views"]
                t["expected"] += rr["predicted_views"]
                t["spent"] += rr["spent_inr"]
                t["creators"] += rr["creators"]
                t["posts"] += rr["posts_bought"]
                t["errors"] += len(rr["constraint_errors"])
                t["top2"].append(rr["top2_view_share_pct"])
                t["top5"].append(rr["top5_view_share_pct"])
                t["spend_hhi"].append(rr["spend_hhi"])
                t["view_hhi"].append(rr["view_hhi"])
                t["spend_gini"].append(rr["spend_gini"])
                t["view_gini"].append(rr["view_gini"])
                t["sum_util"] += rr["sum_util"]
                t["alloc_maps"].append(rr["alloc_map"])

    summary = {}
    print("=== P2-A TUNING COMPARISON (5 DATES, INR 50L TOTAL, NO FINAL_TEST) ===")
    print(f"{'Config':<32} {'Realized':>12} {'Expected':>12} {'Calib':>6} {'Util%':>6} {'Cr':>3} {'Pst':>4} {'Top2%':>6} {'Top5%':>6} {'SpHHI':>6} {'VwHHI':>6} {'SpGin':>6} {'VwGin':>6} {'Err':>3}")
    for key in ["most_followed", "planner_baseline", "max_views__full", "risk_adjusted_portfolio__full", "engagement_weighted_reach__full"]:
        t = agg[key]
        cal = t["realized"] / t["expected"] if t["expected"] > 0 else 0.0
        util = 100.0 * t["spent"] / (len(TUNING_DATES) * BUDGET)
        rec = {
            "realized_28d_views": round(t["realized"]),
            "expected_views": round(t["expected"]),
            "calibration_ratio": round(cal, 3),
            "budget_util_pct": round(util, 2),
            "total_creators": t["creators"],
            "total_posts": t["posts"],
            "avg_top2_view_share_pct": round(float(np.mean(t["top2"])), 2),
            "avg_top5_view_share_pct": round(float(np.mean(t["top5"])), 2),
            "avg_spend_hhi": round(float(np.mean(t["spend_hhi"])), 4),
            "avg_view_hhi": round(float(np.mean(t["view_hhi"])), 4),
            "avg_spend_gini": round(float(np.mean(t["spend_gini"])), 4),
            "avg_view_gini": round(float(np.mean(t["view_gini"])), 4),
            "constraint_errors": t["errors"],
        }
        summary[key] = rec
        print(
            f"{key:<32} {rec['realized_28d_views']:>12,} {rec['expected_views']:>12,} {rec['calibration_ratio']:>6.3f} "
            f"{rec['budget_util_pct']:>5.1f}% {rec['total_creators']:>3} {rec['total_posts']:>4} "
            f"{rec['avg_top2_view_share_pct']:>5.1f}% {rec['avg_top5_view_share_pct']:>5.1f}% "
            f"{rec['avg_spend_hhi']:>6.3f} {rec['avg_view_hhi']:>6.3f} {rec['avg_spend_gini']:>6.3f} {rec['avg_view_gini']:>6.3f} {rec['constraint_errors']:>3}"
        )

    print("\n=== AGENT ABLATION SENSITIVITY PER MODE (5 TUNING DATES) ===")
    ablation_summary = {}
    for m in modes:
        base_t = agg[f"{m}__full"]
        ablation_summary[m] = {}
        print(f"Mode: {m} | full_realized={round(base_t['realized']):,} | full_sum_util={round(base_t['sum_util']):,}")
        for ab in ["no_trend_scout", "no_influencer_intel", "no_campaign_auditor"]:
            at = agg[f"{m}__{ab}"]
            dates_diff = sum(1 for d_i in range(len(TUNING_DATES)) if base_t["alloc_maps"][d_i] != at["alloc_maps"][d_i])
            dv = round(at["realized"] - base_t["realized"])
            du = round(at["sum_util"] - base_t["sum_util"])
            ablation_summary[m][ab] = {
                "realized_delta": dv,
                "util_delta": du,
                "dates_with_different_allocation": dates_diff,
            }
            print(f"  {ab:<22}: realized_delta={dv:+10,} | util_delta={du:+12,} | dates_changed={dates_diff}/5")

    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump({
            "split": "tuning_only",
            "final_test_accessed": False,
            "campaign_auditor_p2_enabled": False,
            "tuning_dates": [d[:10] for d in TUNING_DATES],
            "budget_per_date_inr": BUDGET,
            "summary": summary,
            "ablation_sensitivity": ablation_summary,
        }, f, indent=2)
    print(f"\nSaved: {OUT_JSON}")


if __name__ == "__main__":
    main()
