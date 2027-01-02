"""Unit and integrity tests for Project Phoenix Phase 8: Constraint-Safe MILP Optimiser.

Covers all 13 required checks:
  1. Minimum creator count.
  2. Minimum post count.
  3. Budget limit.
  4. Reach target.
  5. Engagement target (reach-weighted).
  6. Video percentage.
  7. Creator post limits.
  8. Suspicious and below-4K exclusion.
  9. Missing metrics excluded (not fabricated).
 10. Duplicate creators deduplicated.
 11. Infeasible campaigns return feasible=False with conflicting constraints & closest alternative.
 12. Prediction calculation integrity (sum of predicted_views * posts_allocated).
 13. Backward compatibility of balanced and reach_aware objectives.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(BASE_DIR))

from scripts.discovery.constraint_safe_optimizer import optimize_campaign_constraint_safe
from scripts.discovery.discovery_engine import UnseenCreatorDiscoveryEngine
from scripts.discovery.providers import InternalDatasetProvider


def _make(
    cid: str,
    subs: int,
    pv: float | None,
    er: float | None,
    cost: float,
    rel: float = 0.9,
    status: str = "validated",
    below4k: bool = False,
    platform: str = "YouTube",
    is_video: float = 1.0,
    cls: str = "unseen",
) -> dict:
    return {
        "identity_key": f"yt:{cid}",
        "channel_id": cid,
        "creator_name": cid,
        "classification": cls,
        "platform": platform,
        "is_video": is_video,
        "validation_status": status,
        "subscribers": subs,
        "predicted_views": pv,
        "smoothed_engagement_rate_pct": er,
        "engagement_rate_pct": er,
        "estimated_cost_inr": cost,
        "unified_rank_score": 75.0,
        "domain_relevance_score": rel,
        "topic_relevance_score": rel,
        "below_minimum_audience_threshold": below4k,
    }


def main() -> int:
    passed = 0
    total = 0

    def check(name: str, cond: bool, detail: str = "") -> None:
        nonlocal passed, total
        total += 1
        print(f"[{'PASS' if cond else 'FAIL'}] {name}" + (f" :: {detail}" if detail else ""))
        if cond:
            passed += 1

    pool = [
        _make("C1", 200_000, 150_000, 5.0, 40_000),
        _make("C2", 180_000, 120_000, 4.5, 40_000),
        _make("C3", 120_000, 90_000, 3.8, 30_000),
        _make("C4", 90_000, 60_000, 4.2, 20_000),
        _make("C5", 60_000, 40_000, 6.0, 15_000),
        _make("C_DUP", 60_000, 40_000, 6.0, 15_000),
        _make("C_DUP", 60_000, 40_000, 6.0, 15_000),  # duplicate!
        _make("C_SUSP", 500_000, 900_000, 9.0, 10_000, status="suspicious"),
        _make("C_B4K", 2_000, 80_000, 8.0, 4_000, below4k=True),
        _make("C_MISS_ER", 100_000, 80_000, None, 20_000),
        _make("C_MISS_PV", 100_000, None, 5.0, 20_000),
        _make("C_IRREL", 200_000, 200_000, 6.0, 20_000, rel=0.10),
    ]

    res = optimize_campaign_constraint_safe(
        creators=pool,
        budget_inr=300_000,
        min_creators=4,
        min_posts=8,
        max_posts_per_creator=3,
        min_video_pct=60.0,
        target_reach=500_000,
        target_engagement_pct=4.0,
        max_budget_share_per_creator=0.50,
    )
    sel_ids = {c["channel_id"] for c in res["selected_creators"]}

    check("1_min_creators", res["feasible"] and res["selected_creators_count"] >= 4, f"sel={res['selected_creators_count']}")
    check("2_min_posts", res["allocated_posts"] >= 8, f"posts={res['allocated_posts']}")
    check("3_budget_limit", res["estimated_cost_inr"] <= 300_000.0, f"cost={res['estimated_cost_inr']}")
    check("4_reach_target", res["predicted_reach"] >= 500_000.0, f"reach={res['predicted_reach']}")
    check("5_engagement_target", (res["predicted_engagement_pct"] or 0) >= 4.0, f"er={res['predicted_engagement_pct']}")
    check("6_video_pct", res["video_content_pct"] >= 60.0, f"vid={res['video_content_pct']}")
    check("7_post_limits", all(1 <= c["posts_allocated"] <= 3 for c in res["selected_creators"]))
    check("8_suspicious_and_b4k_excluded", "C_SUSP" not in sel_ids and "C_B4K" not in sel_ids and "C_IRREL" not in sel_ids)
    check("9_missing_metrics_excluded", "C_MISS_ER" not in sel_ids and "C_MISS_PV" not in sel_ids and res["excluded_counts"]["missing_er_for_target"] == 1 and res["excluded_counts"]["missing_views_or_cost"] == 1)
    check("10_duplicates_deduplicated", res["excluded_counts"]["duplicate"] == 1)

    # 11. Infeasible campaign reports feasible=False, conflicts, and closest valid alternative
    res_inf = optimize_campaign_constraint_safe(
        creators=pool,
        budget_inr=300_000,
        min_creators=4,
        min_posts=8,
        max_posts_per_creator=3,
        min_video_pct=60.0,
        target_reach=50_000_000,  # impossible!
        target_engagement_pct=4.0,
        max_budget_share_per_creator=0.50,
    )
    check(
        "11_infeasible_honest_with_alternative",
        res_inf["feasible"] is False
        and len(res_inf["conflicting_constraints"]) >= 1
        and res_inf["closest_valid_alternative"] is not None
        and res_inf["closest_valid_alternative"]["predicted_reach"] < 50_000_000,
        f"conflicts={res_inf['conflicting_constraints']}",
    )

    # 12. Prediction calculation integrity (exact sum)
    recalc_reach = round(sum(float(c["predicted_views"]) * int(c["posts_allocated"]) for c in res["selected_creators"]), 2)
    check("12_prediction_calc_integrity", res["predicted_reach"] == recalc_reach, f"{res['predicted_reach']} == {recalc_reach}")

    # 13. Backward compatibility of balanced and reach_aware in UnseenCreatorDiscoveryEngine
    eng = UnseenCreatorDiscoveryEngine(
        internal_provider=InternalDatasetProvider(pd.DataFrame(), pd.DataFrame(columns=["channel_id", "views", "likes", "comments", "published_at", "title"]))
    )
    p_bal = eng.build_budget_aware_plan([c for c in pool if c["channel_id"] in {"C1", "C2", "C3", "C4"}], budget_inr=200_000, min_creators=2, target_posts=2, objective="balanced")
    p_ra = eng.build_budget_aware_plan([c for c in pool if c["channel_id"] in {"C1", "C2", "C3", "C4"}], budget_inr=200_000, min_creators=2, target_posts=2, objective="reach_aware")
    check("13_backward_compat_balanced_and_reach_aware", p_bal["objective"] == "balanced" and p_ra["objective"] == "reach_aware" and p_bal["feasible"] and p_ra["feasible"])

    print(f"\nSUMMARY: {passed}/{total} Phase 8 constraint-safe tests passed.")
    return 0 if passed == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
