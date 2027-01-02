"""Unit and regression tests for Project Phoenix Phase 7: Reach-Aware Optimisation.

Verifies all 10 required invariants:
  1. reach_aware selects higher-reach / higher views-per-INR creators over dead big channels.
  2. cost_per_predicted_view calculation is exact.
  3. Budget constraint (<= budget_inr) is strictly enforced.
  4. Target reach infeasibility honestly reports feasible=False & target_reach_met=False.
  5. Suspicious creators remain excluded.
  6. Below-4K creators remain excluded by default.
  7. Equal video-content relevance check flags mismatched existing creators without deleting.
  8. Missing metrics remain None (never fabricated).
  9. Unknown objectives raise ValueError (no silent fallback).
  10. Default objective="balanced" preserves backward-compatible behavior.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(BASE_DIR))

from scripts.discovery.discovery_engine import UnseenCreatorDiscoveryEngine
from scripts.discovery.expand_unseen_creators import verify_video_content_relevance
from scripts.discovery.providers import InternalDatasetProvider


def _c(
    cid: str,
    name: str,
    subs: int,
    pv: float | None,
    cost: float,
    rank: float = 75.0,
    er: float | None = 4.5,
    rel: float = 0.9,
    status: str = "validated",
    below4k: bool = False,
    cls: str = "unseen",
) -> dict:
    return {
        "identity_key": f"yt:{cid}",
        "channel_id": cid,
        "creator_name": name,
        "classification": cls,
        "validation_status": status,
        "subscribers": subs,
        "predicted_views": pv,
        "estimated_cost_inr": cost,
        "unified_rank_score": rank,
        "smoothed_engagement_rate_pct": er,
        "engagement_rate_pct": er,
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

    engine = UnseenCreatorDiscoveryEngine(
        internal_provider=InternalDatasetProvider(pd.DataFrame(), pd.DataFrame(columns=["channel_id", "views", "likes", "comments", "published_at", "title"]))
    )

    pool = [
        _c("UC_DEAD_BIG", "Dead Big Channel", 250_000, 800.0, 40_000.0, rank=82.0),
        _c("UC_MID_REACH", "High-Efficiency Tech", 120_000, 95_000.0, 40_000.0, rank=78.0),
        _c("UC_SOLID", "Solid Tech Reviewer", 80_000, 50_000.0, 25_000.0, rank=76.0),
        _c("UC_SUSP", "Suspicious Bot", 100_000, 500_000.0, 15_000.0, rank=20.0, status="suspicious"),
        _c("UC_SMALL", "Below 4K Tiny", 1_500, 5_000.0, 4_000.0, rank=40.0, below4k=True),
        _c("UC_NONE_PV", "Missing Views", 60_000, None, 20_000.0, rank=70.0),
    ]

    # 1. Backward compatibility: default objective is "balanced"
    p_def = engine.build_budget_aware_plan(pool, budget_inr=80_000, min_creators=2, target_posts=2)
    check("10_default_objective_is_balanced", p_def["objective"] == "balanced" and p_def["selected_creators"][0]["channel_id"] == "UC_DEAD_BIG", f"first={p_def['selected_creators'][0]['channel_id']}")

    # 2. reach_aware selects higher-reach / views-per-INR creators
    p_ra = engine.build_budget_aware_plan(pool, budget_inr=80_000, min_creators=2, target_posts=2, objective="reach_aware")
    check(
        "1_reach_aware_beats_balanced_on_reach",
        (p_ra["estimated_total_reach"] or 0) > (p_def["estimated_total_reach"] or 0)
        and "UC_MID_REACH" in {c["channel_id"] for c in p_ra["selected_creators"]},
        f"ra_reach={p_ra['estimated_total_reach']} vs def_reach={p_def['estimated_total_reach']}",
    )

    # 3. Exact cost-per-predicted-view
    exp_cpv = round(p_ra["total_estimated_cost_inr"] / p_ra["estimated_total_reach"], 4)
    check("2_cost_per_predicted_view_exact", p_ra["cost_per_predicted_view"] == exp_cpv, f"cpv={p_ra['cost_per_predicted_view']} vs {exp_cpv}")

    # 4. Budget constraint
    check("3_budget_strictly_respected", p_ra["total_estimated_cost_inr"] <= 80_000.0, f"spent={p_ra['total_estimated_cost_inr']}")

    # 5. Target reach infeasibility honestly reported (never inflated!)
    p_inf = engine.build_budget_aware_plan(pool, budget_inr=80_000, min_creators=2, target_posts=2, objective="reach_aware", target_reach=5_000_000)
    check(
        "4_target_reach_infeasibility_honest",
        p_inf["feasible"] is False and p_inf["target_reach_met"] is False and "NOT inflated" in p_inf["status_reason"],
        f"feasible={p_inf['feasible']}, reach={p_inf['estimated_total_reach']}",
    )

    # 6. Suspicious excluded
    check("5_suspicious_excluded", "UC_SUSP" not in {c["channel_id"] for c in p_ra["selected_creators"]})

    # 7. Below-4K excluded by default
    check("6_below4k_excluded_by_default", "UC_SMALL" not in {c["channel_id"] for c in p_ra["selected_creators"]})

    # 8. Equal video-content relevance check flags mismatched existing creator
    fake_existing_tech = {
        "creator_name": "Suman Sangeet",
        "domain": "Technology",
        "recent_titles": ["Bhojpuri dj song remix 2026", "New folk music video", "Latest studio bhajan"],
        "recent_descriptions": ["Official music release"] * 3,
    }
    ok_ex, meta_ex = verify_video_content_relevance(fake_existing_tech, "Technology & Gadgets")
    check("7_existing_mismatched_flagged_by_video_check", (not ok_ex) and meta_ex["audit_status"] == "rejected_irrelevant", f"status={meta_ex['audit_status']}")

    # 9. Missing metrics remain None (not fabricated)
    none_pool = [_c("UC_N1", "No PV", 50_000, None, 20_000.0)]
    p_none = engine.build_budget_aware_plan(none_pool, budget_inr=50_000, min_creators=1, target_posts=1, objective="reach_aware")
    check("8_missing_metrics_not_fabricated", p_none["estimated_total_reach"] is None and p_none["cost_per_predicted_view"] is None, f"reach={p_none['estimated_total_reach']}")

    # 10. Invalid objective raises ValueError
    raised = False
    try:
        engine.build_budget_aware_plan(pool, budget_inr=50_000, objective="magic_reach")
    except ValueError:
        raised = True
    check("9_invalid_objective_rejected", raised)

    print(f"\nSUMMARY: {passed}/{total} Phase 7 reach-aware tests passed.")
    return 0 if passed == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
