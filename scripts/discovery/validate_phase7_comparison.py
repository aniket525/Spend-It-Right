"""Phase 7: Three-Scenario TechNova Comparison (A vs B vs C).

  - Scenario A: Existing creator pool (300) with current `balanced` objective.
  - Scenario B: Combined pool (800) with current `balanced` objective.
  - Scenario C: Combined pool (800) with `reach_aware` objective + explicit
                target_reach=5,000,000 + equal recent-video-content relevance
                validation applied to BOTH existing and unseen creators.

Read-only: never modifies datasets, frozen models, SQLite records, or feature flags.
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
from scripts.discovery.expand_unseen_creators import verify_video_content_relevance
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


def _run_scenario(
    candidates: list[dict[str, Any]],
    label: str,
    engine: UnseenCreatorDiscoveryEngine,
    objective: str = "balanced",
    equal_video_check: bool = False,
) -> dict[str, Any]:
    evaluated = [validate_and_predict_creator(c, CAMPAIGN, min_subscribers=DEFAULT_MIN_SUBSCRIBERS) for c in candidates]
    ranked = score_and_rank_creators(evaluated, min_relevance=0.0)

    relevant = [
        c for c in ranked
        if max(float(c.get("domain_relevance_score") or 0), float(c.get("topic_relevance_score") or 0)) >= 0.25
        and c.get("validation_status") != "rejected"
    ]

    existing_flagged_mismatch: list[str] = []
    if equal_video_check:
        filtered: list[dict[str, Any]] = []
        for c in relevant:
            # Verify recent video content EQUALLY for existing & unseen creators
            ok_tech, _ = verify_video_content_relevance(c, "Technology & Gadgets")
            ok_game, _ = verify_video_content_relevance(c, "Gaming & Entertainment")
            if ok_tech or ok_game:
                filtered.append(c)
            else:
                if c.get("classification") == "existing":
                    existing_flagged_mismatch.append(c.get("creator_name", c.get("channel_id", "")))
        relevant = filtered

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
        objective=objective,
        target_reach=CAMPAIGN["target_reach"],
    )
    sel = plan["selected_creators"]

    total_reach = 0.0
    er_num = 0.0
    er_den = 0.0
    rel_sum = 0.0
    for c in sel:
        posts = int(c.get("posts_allocated") or 0)
        pv = c.get("predicted_views")
        er = c.get("smoothed_engagement_rate_pct") if c.get("smoothed_engagement_rate_pct") is not None else c.get("engagement_rate_pct")
        if pv is not None:
            r_c = float(pv) * posts
            total_reach += r_c
            if er is not None:
                er_num += r_c * float(er)
                er_den += r_c
        rel_sum += max(float(c.get("domain_relevance_score") or 0), float(c.get("topic_relevance_score") or 0))

    pred_er = (er_num / er_den) if er_den > 0 else None
    avg_rel = (rel_sum / len(sel)) if sel else 0.0
    cost = float(plan["total_estimated_cost_inr"])
    cpv = (cost / total_reach) if total_reach > 0 else None

    unmet = []
    if cost > CAMPAIGN["budget_inr"] + 1e-6:
        unmet.append("budget")
    if len(sel) < CAMPAIGN["min_creators"]:
        unmet.append("min_creators")
    if int(plan["allocated_posts"]) < CAMPAIGN["min_posts"]:
        unmet.append("min_posts")
    if float(plan["video_content_pct"]) < CAMPAIGN["min_video_pct"]:
        unmet.append("video_pct")
    if total_reach < CAMPAIGN["target_reach"]:
        unmet.append(f"target_reach (shortfall {CAMPAIGN['target_reach'] - total_reach:,.0f})")
    if pred_er is None or pred_er < CAMPAIGN["target_engagement_pct"]:
        unmet.append("target_engagement")

    return {
        "scenario": label,
        "objective": objective,
        "equal_video_check": equal_video_check,
        "existing_flagged_domain_mismatch": len(existing_flagged_mismatch),
        "existing_flagged_names_sample": existing_flagged_mismatch[:12],
        "eligible_count": len(eligible),
        "selected_creators_count": len(sel),
        "selected_existing": sum(1 for c in sel if c.get("classification") == "existing"),
        "selected_unseen": sum(1 for c in sel if c.get("classification") == "unseen"),
        "allocated_posts": int(plan["allocated_posts"]),
        "video_content_pct": float(plan["video_content_pct"]),
        "estimated_cost_inr": round(cost, 2),
        "budget_utilisation_pct": round((cost / CAMPAIGN["budget_inr"]) * 100.0, 2),
        "predicted_reach": round(total_reach, 2),
        "cost_per_predicted_view": round(cpv, 4) if cpv is not None else None,
        "predicted_engagement_pct": round(pred_er, 3) if pred_er is not None else None,
        "avg_relevance_pct": round(avg_rel * 100.0, 1),
        "feasible": bool(plan["feasible"]),
        "target_reach_met": bool(plan["target_reach_met"]),
        "unmet_constraints": unmet,
        "top_selected": [
            {
                "creator_name": c.get("creator_name"),
                "source": "Existing DB" if c.get("classification") == "existing" else "Phoenix Unseen",
                "posts": c.get("posts_allocated"),
                "cost_inr": c.get("allocated_estimated_cost_inr"),
                "pred_views_per_post": c.get("predicted_views"),
                "smoothed_er_pct": c.get("smoothed_engagement_rate_pct"),
            }
            for c in sorted(sel, key=lambda x: -(float(x.get("predicted_views") or 0) * int(x.get("posts_allocated") or 0)))[:10]
        ],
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
    combined, _ = dedup.deduplicate_and_classify(internal_all, phoenix_500)
    engine = UnseenCreatorDiscoveryEngine(internal_provider=InternalDatasetProvider(master_df, videos_df))

    res_a = _run_scenario(internal_clean, "A_Existing_Balanced", engine, objective="balanced", equal_video_check=False)
    res_b = _run_scenario(combined, "B_Combined_Balanced", engine, objective="balanced", equal_video_check=False)
    res_c = _run_scenario(combined, "C_Combined_ReachAware", engine, objective="reach_aware", equal_video_check=True)

    out_path = BASE_DIR / "data" / "discovery" / "phase7_comparison_report.json"
    out_path.write_text(json.dumps({"campaign": CAMPAIGN, "A": res_a, "B": res_b, "C": res_c}, indent=2, ensure_ascii=False), encoding="utf-8")

    print("=" * 108)
    print("PHASE 7: TECHNOVA AI SMARTPHONE LAUNCH 2027 — THREE-SCENARIO COMPARISON")
    print("=" * 108)
    print(f"{'Metric':<32} {'A (Exist/Bal)':>22} {'B (Comb/Bal)':>22} {'C (Comb/ReachAware)':>24}")
    print("-" * 108)
    for k, fmt in [
        ("eligible_count", "{}"),
        ("existing_flagged_domain_mismatch", "{}"),
        ("selected_creators_count", "{}"),
        ("selected_existing", "{}"),
        ("selected_unseen", "{}"),
        ("allocated_posts", "{}"),
        ("video_content_pct", "{:.1f}%"),
        ("estimated_cost_inr", "INR {:,.0f}"),
        ("budget_utilisation_pct", "{:.2f}%"),
        ("predicted_reach", "{:,.0f}"),
        ("cost_per_predicted_view", "INR {:.4f}"),
        ("predicted_engagement_pct", "{:.3f}%"),
        ("avg_relevance_pct", "{:.1f}%"),
        ("target_reach_met", "{}"),
    ]:
        va = fmt.format(res_a[k]) if res_a[k] is not None else "N/A"
        vb = fmt.format(res_b[k]) if res_b[k] is not None else "N/A"
        vc = fmt.format(res_c[k]) if res_c[k] is not None else "N/A"
        print(f"{k:<32} {va:>22} {vb:>22} {vc:>24}")
    print("-" * 108)
    print(f"A unmet: {res_a['unmet_constraints']}")
    print(f"B unmet: {res_b['unmet_constraints']}")
    print(f"C unmet: {res_c['unmet_constraints']}")
    print(f"\nExisting creators flagged for video-content mismatch in Scenario C ({res_c['existing_flagged_domain_mismatch']}): {res_c['existing_flagged_names_sample']}")
    print("\n--- SCENARIO C TOP 10 BY PREDICTED REACH ---")
    for i, c in enumerate(res_c["top_selected"], 1):
        print(f"  {i:>2}. {c['creator_name'][:28]:<28} [{c['source']:<14}] posts={c['posts']} cost={c['cost_inr']:>8,.0f} pred_v={int(c['pred_views_per_post'] or 0):>9,} er={str(c['smoothed_er_pct']):>6}%")
    print(f"\n[REPORT] Saved {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
