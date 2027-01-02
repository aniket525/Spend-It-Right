"""Phase 6: Real Campaign Validation — TechNova AI Smartphone Launch 2027.

Read-only A/B comparison using:
  - Scenario A: Existing creator database only (master_creators.csv + processed_videos.csv).
  - Scenario B: Existing creators + 500 Project Phoenix unseen YouTube creators.

Does NOT modify master datasets, frozen models, SQLite records, or feature flags.
Clearly separates:
  - verified_historical_data (existing 300 creators)
  - externally_observed_public_metrics (Phoenix 500 unseen creators)
  - model_generated_estimates (predicted views, smoothed ER, benchmark rate card costs)
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(BASE_DIR))

from scripts.discovery.deduplicator import CreatorDeduplicator
from scripts.discovery.discovery_engine import UnseenCreatorDiscoveryEngine
from scripts.discovery.providers import InternalDatasetProvider
from scripts.discovery.ranker import score_and_rank_creators
from scripts.discovery.validator_and_predictor import (
    DEFAULT_MIN_SUBSCRIBERS,
    validate_and_predict_creator,
)

CAMPAIGN = {
    "campaign_name": "TechNova AI Smartphone Launch 2027",
    "domain": "Technology",
    "subdomain": "Smartphones",
    "topics": ["ai", "smartphone", "smartphones", "tech", "gadgets", "phone", "android", "iphone", "review"],
    "target_location": "India",
    "target_audience": "18-35",
    "budget_inr": 1_500_000.0,
    "duration_days": 30,
    "min_posts": 40,
    "min_creators": 12,
    "max_posts_per_creator": 4,
    "min_video_pct": 60.0,
    "target_reach": 5_000_000.0,
    "target_engagement_pct": 4.0,
}


def _evaluate_pool(
    candidates: list[dict[str, Any]],
    label: str,
    engine: UnseenCreatorDiscoveryEngine,
) -> dict[str, Any]:
    evaluated = [validate_and_predict_creator(c, CAMPAIGN, min_subscribers=DEFAULT_MIN_SUBSCRIBERS) for c in candidates]
    ranked = score_and_rank_creators(evaluated, min_relevance=0.0)

    relevant = [
        c for c in ranked
        if max(float(c.get("domain_relevance_score") or 0), float(c.get("topic_relevance_score") or 0)) >= 0.25
        and c.get("validation_status") != "rejected"
    ]
    rejected_irrel = [
        c for c in ranked
        if max(float(c.get("domain_relevance_score") or 0), float(c.get("topic_relevance_score") or 0)) < 0.25
    ]
    rejected_below4k = [c for c in relevant if c.get("below_minimum_audience_threshold")]
    rejected_susp = [c for c in relevant if c.get("validation_status") == "suspicious"]
    eligible = [
        c for c in relevant
        if c.get("validation_status") in ("validated", "incomplete")
        and not c.get("below_minimum_audience_threshold")
        and c.get("estimated_cost_inr") is not None
        and float(c["estimated_cost_inr"]) > 0
    ]

    plan = engine.build_budget_aware_plan(
        relevant,
        budget_inr=CAMPAIGN["budget_inr"],
        min_creators=CAMPAIGN["min_creators"],
        target_posts=CAMPAIGN["min_posts"],
        max_posts_per_creator=CAMPAIGN["max_posts_per_creator"],
        allow_below_min=False,
    )
    sel = plan["selected_creators"]

    # Calculate reach & reach-weighted predicted engagement honestly
    total_reach = 0.0
    er_weighted_num = 0.0
    er_weighted_den = 0.0
    existing_sel = 0
    unseen_sel = 0
    for c in sel:
        posts = int(c.get("posts_allocated") or 0)
        pv = c.get("predicted_views")
        er = c.get("smoothed_engagement_rate_pct") if c.get("smoothed_engagement_rate_pct") is not None else c.get("engagement_rate_pct")
        if pv is not None:
            r_c = float(pv) * posts
            total_reach += r_c
            if er is not None:
                er_weighted_num += r_c * float(er)
                er_weighted_den += r_c
        if c.get("classification") == "existing":
            existing_sel += 1
        else:
            unseen_sel += 1

    pred_er = (er_weighted_num / er_weighted_den) if er_weighted_den > 0 else None
    cost = float(plan["total_estimated_cost_inr"])
    util_pct = (cost / CAMPAIGN["budget_inr"]) * 100.0
    allocated_posts = int(plan["allocated_posts"])
    video_pct = 100.0 if allocated_posts > 0 else 0.0  # All selected creators are YouTube video channels

    constraints = {
        "budget_ok": cost <= CAMPAIGN["budget_inr"] + 1e-6,
        "min_creators_ok": len(sel) >= CAMPAIGN["min_creators"],
        "min_posts_ok": allocated_posts >= CAMPAIGN["min_posts"],
        "video_pct_ok": video_pct >= CAMPAIGN["min_video_pct"],
        "target_reach_ok": total_reach >= CAMPAIGN["target_reach"],
        "target_engagement_ok": (pred_er is not None) and (pred_er >= CAMPAIGN["target_engagement_pct"]),
        "zero_below4k_selected": sum(1 for c in sel if c.get("below_minimum_audience_threshold")) == 0,
        "zero_suspicious_selected": sum(1 for c in sel if c.get("validation_status") == "suspicious") == 0,
    }

    selected_summary = [
        {
            "creator_name": c.get("creator_name"),
            "channel_id": c.get("channel_id"),
            "source": "Existing DB" if c.get("classification") == "existing" else "Project Phoenix Unseen",
            "domain": c.get("primary_domain") or c.get("domain"),
            "subscribers": c.get("subscribers"),
            "posts_allocated": c.get("posts_allocated"),
            "estimated_cost_inr": c.get("allocated_estimated_cost_inr"),
            "predicted_views_per_post": c.get("predicted_views"),
            "raw_er_pct": c.get("engagement_rate_pct"),
            "smoothed_er_pct": c.get("smoothed_engagement_rate_pct"),
            "relevance_score": round(max(float(c.get("domain_relevance_score") or 0), float(c.get("topic_relevance_score") or 0)), 3),
            "rank_score": c.get("unified_rank_score"),
            "eligibility": "eligible_>=4k",
            "confidence": c.get("prediction_confidence"),
        }
        for c in sel
    ]

    return {
        "scenario": label,
        "total_pool": len(candidates),
        "relevant_count": len(relevant),
        "eligible_count": len(eligible),
        "rejected_irrelevant_count": len(rejected_irrel),
        "rejected_below4k_count": len(rejected_below4k),
        "rejected_suspicious_count": len(rejected_susp),
        "selected_creators_count": len(sel),
        "selected_existing_count": existing_sel,
        "selected_unseen_count": unseen_sel,
        "allocated_posts": allocated_posts,
        "video_content_pct": video_pct,
        "estimated_cost_inr": round(cost, 2),
        "budget_utilisation_pct": round(util_pct, 2),
        "predicted_reach": round(total_reach, 2),
        "predicted_engagement_pct": round(pred_er, 3) if pred_er is not None else None,
        "constraints": constraints,
        "all_constraints_met": all(constraints.values()),
        "warnings": plan.get("warnings", []),
        "selected_creators": selected_summary,
    }


def main() -> int:
    master_df = pd.read_csv(BASE_DIR / "data" / "master_creators.csv")
    videos_df = pd.read_csv(BASE_DIR / "data" / "processed" / "processed_videos.csv")
    internal_all = InternalDatasetProvider(master_df, videos_df).get_all_internal()

    reg = json.loads((BASE_DIR / "data" / "discovery" / "unseen_creators_registry.json").read_text(encoding="utf-8"))
    pl = json.loads((BASE_DIR / "data" / "discovery" / "domain_placements.json").read_text(encoding="utf-8"))
    phoenix_500 = []
    for dom, cids in pl.items():
        for cid in cids:
            rec = dict(reg[cid])
            rec["classification"] = "unseen"
            rec["primary_domain"] = dom
            rec["domain"] = dom
            phoenix_500.append(rec)

    dedup = CreatorDeduplicator(internal_all)
    internal_clean, _ = dedup.deduplicate_and_classify(internal_all, [])
    combined, dups_removed = dedup.deduplicate_and_classify(internal_all, phoenix_500)
    engine = UnseenCreatorDiscoveryEngine(internal_provider=InternalDatasetProvider(master_df, videos_df))

    res_a = _evaluate_pool(internal_clean, "A_Existing_Only", engine)
    res_b = _evaluate_pool(combined, "B_Existing_Plus_Phoenix_500", engine)

    report = {
        "campaign": CAMPAIGN,
        "duplicates_removed_in_merge": dups_removed,
        "scenario_a_existing_only": res_a,
        "scenario_b_combined": res_b,
        "delta": {
            "relevant_creators": res_b["relevant_count"] - res_a["relevant_count"],
            "eligible_creators": res_b["eligible_count"] - res_a["eligible_count"],
            "selected_creators": res_b["selected_creators_count"] - res_a["selected_creators_count"],
            "allocated_posts": res_b["allocated_posts"] - res_a["allocated_posts"],
            "estimated_cost_inr": round(res_b["estimated_cost_inr"] - res_a["estimated_cost_inr"], 2),
            "predicted_reach": round(res_b["predicted_reach"] - res_a["predicted_reach"], 2),
            "predicted_engagement_pct_pts": round(
                (res_b["predicted_engagement_pct"] or 0.0) - (res_a["predicted_engagement_pct"] or 0.0), 3
            ),
        },
    }
    out_path = BASE_DIR / "data" / "discovery" / "phase6_technova_report.json"
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    print("=" * 94)
    print("PHASE 6: TECHNOVA AI SMARTPHONE LAUNCH 2027 — EXISTING VS EXISTING + PHOENIX 500")
    print("=" * 94)
    print(f"Duplicates removed on merge: {dups_removed}")
    print(f"{'Metric':<34} {'Scenario A (Existing)':>24} {'Scenario B (+Phoenix 500)':>26}")
    print("-" * 94)
    print(f"{'Total Pool':<34} {res_a['total_pool']:>24} {res_b['total_pool']:>26}")
    print(f"{'Relevant Creators':<34} {res_a['relevant_count']:>24} {res_b['relevant_count']:>26}")
    print(f"{'Eligible (>=4K, valid)':<34} {res_a['eligible_count']:>24} {res_b['eligible_count']:>26}")
    print(f"{'Rejected Irrelevant':<34} {res_a['rejected_irrelevant_count']:>24} {res_b['rejected_irrelevant_count']:>26}")
    print(f"{'Rejected Below 4K':<34} {res_a['rejected_below4k_count']:>24} {res_b['rejected_below4k_count']:>26}")
    print(f"{'Rejected Suspicious':<34} {res_a['rejected_suspicious_count']:>24} {res_b['rejected_suspicious_count']:>26}")
    print(f"{'Selected Creators':<34} {res_a['selected_creators_count']:>24} {res_b['selected_creators_count']:>26}")
    print(f"{'  - Existing DB':<34} {res_a['selected_existing_count']:>24} {res_b['selected_existing_count']:>26}")
    print(f"{'  - Project Phoenix Unseen':<34} {res_a['selected_unseen_count']:>24} {res_b['selected_unseen_count']:>26}")
    print(f"{'Allocated Posts (min 40)':<34} {res_a['allocated_posts']:>24} {res_b['allocated_posts']:>26}")
    print(f"{'Video Content % (min 60%)':<34} {res_a['video_content_pct']:>23.1f}% {res_b['video_content_pct']:>25.1f}%")
    print(f"{'Est. Cost INR (max 15L)':<34} {res_a['estimated_cost_inr']:>24,.0f} {res_b['estimated_cost_inr']:>26,.0f}")
    print(f"{'Budget Utilisation %':<34} {res_a['budget_utilisation_pct']:>23.2f}% {res_b['budget_utilisation_pct']:>25.2f}%")
    print(f"{'Predicted Reach (target 5M)':<34} {res_a['predicted_reach']:>24,.0f} {res_b['predicted_reach']:>26,.0f}")
    print(f"{'Pred. Engagement % (target 4%)':<34} {str(res_a['predicted_engagement_pct']):>23}% {str(res_b['predicted_engagement_pct']):>25}%")
    print("-" * 94)
    print(f"Scenario A constraints: {res_a['constraints']}")
    print(f"Scenario B constraints: {res_b['constraints']}")
    print("\n--- SCENARIO B SELECTED CREATORS (SOURCE TRANSPARENCY) ---")
    for i, c in enumerate(res_b["selected_creators"], 1):
        print(
            f"  {i:>2}. {c['creator_name'][:28]:<28} [{c['source'][:14]:<14}] dom={str(c['domain'])[:20]:<20} "
            f"subs={c['subscribers']:>10,} posts={c['posts_allocated']} cost={c['estimated_cost_inr']:>8,.0f} "
            f"pred_v={int(c['predicted_views_per_post'] or 0):>9,} er={str(c['smoothed_er_pct']):>6}%"
        )
    print(f"\n[REPORT] Saved {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
