"""Permanent official 5-date realized next-28-day views evaluator (EnCode 2027 PDF p. 15).

Compares:
  - Full Planner (v1 and/or v2)
  - Official MostFollowedBaseline
  - Official PlannerBaseline
  - Optional single-agent ablations (no_intel, no_trend, no_auditor)

Uses identical prediction dates, causal data availability (< pred_dt, >= 7d lag for views),
eligible creator pools, and campaign constraints across every method.
Does NOT modify any datasets, models, or frozen artifacts.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

from baselines import run_most_followed_baseline, run_planner_baseline
from eligibility import filter_eligible_creators
from planner_agent import PlannerAgent
from rate_card import get_rate_card_price

DEFAULT_BRIEF = {
    "brand": "Budget Gaming Headset",
    "goal": "Launch awareness",
    "topics": ["gaming", "technology", "review"],
    "avoid": ["gambling"],
}

SPLIT_DATES = {
    "tuning": [
        "2026-08-06T00:00:00Z",
        "2026-08-13T00:00:00Z",
        "2026-08-20T00:00:00Z",
        "2026-08-27T00:00:00Z",
        "2026-09-03T00:00:00Z",
    ],
    "final_test": [
        "2026-10-01T00:00:00Z",
        "2026-10-08T00:00:00Z",
        "2026-10-15T00:00:00Z",
        "2026-10-22T00:00:00Z",
        "2026-10-29T00:00:00Z",
    ],
}


def validate_constraints(allocs: list[dict[str, Any]], budget: float, min_creators: int = 4,
                         max_million: int = 2, max_posts: int = 3, max_share: float = 0.35) -> list[str]:
    errs: list[str] = []
    if not allocs:
        return errs
    spent = sum(float(a["total_cost"]) for a in allocs)
    if spent > budget + 1e-6:
        errs.append(f"Overspent: {spent:.2f} > {budget:.2f}")
    if len(allocs) < min_creators:
        errs.append(f"Fewer than {min_creators} creators: {len(allocs)}")
    mil = sum(1 for a in allocs if int(a["subscribers"]) >= 1_000_000)
    if mil > max_million:
        errs.append(f"Too many 1M+ creators: {mil} > {max_million}")
    cids = [str(a["channel_id"]).strip() for a in allocs]
    if len(cids) != len(set(cids)):
        errs.append("Duplicate creators in allocation")
    for a in allocs:
        p = int(a["posts_bought"])
        if p < 1 or p > max_posts:
            errs.append(f"{a['creator_name']}: posts={p} outside [1, {max_posts}]")
        if float(a["total_cost"]) > max_share * budget + 1e-6:
            errs.append(f"{a['creator_name']}: cost={a['total_cost']} > {max_share * budget:.2f}")
        _, expected_price = get_rate_card_price(int(a["subscribers"]))
        if int(a["price_per_post"]) != expected_price:
            errs.append(f"{a['creator_name']}: price_per_post={a['price_per_post']} != {expected_price}")
    return errs


def compute_realized_28d(
    allocs: list[dict[str, Any]],
    videos_df: pd.DataFrame,
    pred_date: str,
    budget: float,
    altered_cids: set[str] | None = None,
) -> dict[str, Any]:
    pred_dt = pd.to_datetime(pred_date, utc=True)
    end_dt = pred_dt + pd.Timedelta(days=28)
    win = videos_df[(videos_df["published_dt"] >= pred_dt) & (videos_df["published_dt"] < end_dt)]

    realized = 0.0
    predicted = 0.0
    spent = 0.0
    posts_bought = 0
    posts_published = 0
    band_counts: dict[str, int] = {}
    altered_sel = 0
    altered_spend = 0.0
    selected_names: list[str] = []

    for a in allocs:
        cid = str(a["channel_id"]).strip()
        bought = int(a["posts_bought"])
        cost = float(a["total_cost"])
        band = str(a.get("rate_card_band") or get_rate_card_price(int(a["subscribers"]))[0])
        band_counts[band] = band_counts.get(band, 0) + 1
        posts_bought += bought
        spent += cost
        predicted += bought * float(a.get("expected_views", a.get("usual_views", 0.0)))
        selected_names.append(f"{a['creator_name']}({bought})")

        if altered_cids and cid in altered_cids:
            altered_sel += 1
            altered_spend += cost
            continue

        c_win = win[win["channel_id"].astype(str).str.strip() == cid].sort_values("published_dt")
        views_list = pd.to_numeric(c_win["views"], errors="coerce").dropna().head(bought).tolist()
        posts_published += len(views_list)
        realized += float(sum(views_list))

    return {
        "creators": len(allocs),
        "posts_bought": posts_bought,
        "posts_published_counted": posts_published,
        "spent_inr": round(spent, 2),
        "budget_utilization_pct": round((spent / budget) * 100.0, 2) if budget > 0 else 0.0,
        "predicted_views": round(predicted, 2),
        "realized_28d_views": round(realized, 2),
        "views_per_inr": round(realized / spent, 2) if spent > 0 else 0.0,
        "band_distribution": band_counts,
        "altered_selected": altered_sel,
        "altered_spend_inr": round(altered_spend, 2),
        "constraint_errors": validate_constraints(allocs, budget),
        "selected_creators": selected_names,
    }


def evaluate_split(
    split: str = "final_test",
    budget: float = 1_000_000.0,
    include_ablations: bool = True,
    use_v2_router: bool = True,
    creators_df: pd.DataFrame | None = None,
    videos_df: pd.DataFrame | None = None,
    brief: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if split not in SPLIT_DATES:
        raise ValueError(f"Unknown split {split!r}; expected one of {list(SPLIT_DATES)}")
    dates = SPLIT_DATES[split]
    brief = brief or dict(DEFAULT_BRIEF)
    c_df = creators_df if creators_df is not None else pd.read_csv(BASE_DIR / "data" / "master_creators.csv")
    v_df = videos_df.copy() if videos_df is not None else pd.read_csv(BASE_DIR / "data" / "processed" / "processed_videos.csv")
    if "published_dt" not in v_df.columns:
        v_df["published_dt"] = pd.to_datetime(v_df["published_at"], utc=True, errors="coerce")

    planner = PlannerAgent(use_v2_router=use_v2_router)
    planner_label = "full_planner_v2" if use_v2_router else "full_planner_v1"

    methods = [planner_label, "most_followed", "planner_baseline"]
    if include_ablations:
        methods.extend(["no_influencer_intel", "no_trend_scout", "no_campaign_auditor"])

    totals: dict[str, dict[str, Any]] = {
        m: {
            "spent_inr": 0.0,
            "total_budget_inr": 0.0,
            "predicted_views": 0.0,
            "realized_28d_views": 0.0,
            "posts_bought": 0,
            "posts_published_counted": 0,
            "total_creators_selected": 0,
            "band_distribution": {},
            "constraint_errors": [],
        }
        for m in methods
    }
    per_date = []

    for d_str in dates:
        pred_dt = pd.to_datetime(d_str, utc=True)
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

        alloc_map: dict[str, list[dict[str, Any]]] = {
            planner_label: planner.build_plan(brief, c_df, v_df, d_str, budget)["selected_creators"],
            "most_followed": run_most_followed_baseline(base_cands, budget)["allocations"],
            "planner_baseline": run_planner_baseline(base_cands, budget)["allocations"],
        }
        if include_ablations:
            alloc_map["no_influencer_intel"] = planner.build_plan(brief, c_df, v_df, d_str, budget, use_influencer_intel=False)["selected_creators"]
            alloc_map["no_trend_scout"] = planner.build_plan(brief, c_df, v_df, d_str, budget, use_trend_scout=False)["selected_creators"]
            alloc_map["no_campaign_auditor"] = planner.build_plan(brief, c_df, v_df, d_str, budget, use_campaign_auditor=False)["selected_creators"]

        d_entry: dict[str, Any] = {"date": d_str[:10], "eligible_pool": len(elig_df)}
        for m in methods:
            res = compute_realized_28d(alloc_map[m], v_df, d_str, budget)
            d_entry[m] = res
            t = totals[m]
            t["spent_inr"] += res["spent_inr"]
            t["total_budget_inr"] += budget
            t["predicted_views"] += res["predicted_views"]
            t["realized_28d_views"] += res["realized_28d_views"]
            t["posts_bought"] += res["posts_bought"]
            t["posts_published_counted"] += res["posts_published_counted"]
            t["total_creators_selected"] += res["creators"]
            for b, cnt in res["band_distribution"].items():
                t["band_distribution"][b] = t["band_distribution"].get(b, 0) + cnt
            if res["constraint_errors"]:
                t["constraint_errors"].append({d_str[:10]: res["constraint_errors"]})
        per_date.append(d_entry)

    # Summary ratios and deltas vs baselines
    mf_views = totals["most_followed"]["realized_28d_views"]
    pb_views = totals["planner_baseline"]["realized_28d_views"]
    for m, t in totals.items():
        t["spent_inr"] = round(t["spent_inr"], 2)
        t["predicted_views"] = round(t["predicted_views"], 2)
        t["realized_28d_views"] = round(t["realized_28d_views"], 2)
        t["budget_utilization_pct"] = round((t["spent_inr"] / t["total_budget_inr"]) * 100.0, 2) if t["total_budget_inr"] > 0 else 0.0
        t["views_per_inr"] = round(t["realized_28d_views"] / t["spent_inr"], 2) if t["spent_inr"] > 0 else 0.0
        t["vs_most_followed_views"] = round(t["realized_28d_views"] - mf_views, 2)
        t["vs_most_followed_pct"] = round(((t["realized_28d_views"] - mf_views) / mf_views) * 100.0, 2) if mf_views > 0 else None
        t["vs_planner_baseline_views"] = round(t["realized_28d_views"] - pb_views, 2)
        t["vs_planner_baseline_pct"] = round(((t["realized_28d_views"] - pb_views) / pb_views) * 100.0, 2) if pb_views > 0 else None

    return {
        "split": split,
        "dates": [d[:10] for d in dates],
        "budget_per_date_inr": budget,
        "brief": brief,
        "planner_mode": planner_label,
        "totals": totals,
        "per_date": per_date,
    }


def main():
    parser = argparse.ArgumentParser(description="Official 5-date realized next-28-day views evaluator.")
    parser.add_argument("--split", choices=["tuning", "final_test"], default="final_test")
    parser.add_argument("--v1", action="store_true", help="Evaluate legacy v1 PlannerAgent instead of v2 router.")
    parser.add_argument("--no-ablations", action="store_true", help="Skip single-agent ablations.")
    parser.add_argument("--budget", type=float, default=1_000_000.0)
    parser.add_argument("--output", type=str, default="", help="Optional JSON output path.")
    args = parser.parse_args()

    res = evaluate_split(
        split=args.split,
        budget=args.budget,
        include_ablations=not args.no_ablations,
        use_v2_router=not args.v1,
    )
    print(f"\n=== 5-DATE REALIZED 28D EVALUATION ({res['split']} | {res['planner_mode']}) ===")
    print(f"{'Method':<22} {'Spent (INR)':>13} {'Util%':>6} {'Posts':>5} {'Pub':>4} {'Realized Views':>15} {'vs MF':>9} {'vs PB':>9} {'Errs':>4}")
    for m, t in res["totals"].items():
        mf_s = f"{t['vs_most_followed_pct']:+.2f}%" if t["vs_most_followed_pct"] is not None else "n/a"
        pb_s = f"{t['vs_planner_baseline_pct']:+.2f}%" if t["vs_planner_baseline_pct"] is not None else "n/a"
        print(
            f"{m:<22} {t['spent_inr']:>13,.0f} {t['budget_utilization_pct']:>5.1f}% "
            f"{t['posts_bought']:>5} {t['posts_published_counted']:>4} "
            f"{t['realized_28d_views']:>15,.0f} {mf_s:>9} {pb_s:>9} {len(t['constraint_errors']):>4}"
        )
    if args.output:
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(res, indent=2), encoding="utf-8")
        print(f"Saved JSON: {out_path}")


if __name__ == "__main__":
    main()
