"""Phase 8: Four-Scenario TechNova Comparison (A vs B vs C vs D).

  A. Existing pool (300) + `balanced` objective.
  B. Combined pool (800) + `balanced` objective.
  C. Combined pool (800) + Phase 7 `reach_aware` objective.
  D. Combined pool (800) + Phase 8 `constraint_safe_milp` optimiser (all constraints jointly!).

Uses identical campaign requirements and prediction assumptions across all scenarios.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(BASE_DIR))

from scripts.discovery.constraint_safe_optimizer import optimize_campaign_constraint_safe
from scripts.discovery.deduplicator import CreatorDeduplicator
from scripts.discovery.discovery_engine import UnseenCreatorDiscoveryEngine
from scripts.discovery.expand_unseen_creators import verify_video_content_relevance
from scripts.discovery.providers import InternalDatasetProvider
from scripts.discovery.ranker import score_and_rank_creators
from scripts.discovery.validate_phase7_comparison import CAMPAIGN, _run_scenario
from scripts.discovery.validator_and_predictor import (
    DEFAULT_MIN_SUBSCRIBERS,
    validate_and_predict_creator,
)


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

    # Scenario D: equal recent-video-content check + full joint MILP optimiser
    eval_d = [validate_and_predict_creator(c, CAMPAIGN, min_subscribers=DEFAULT_MIN_SUBSCRIBERS) for c in combined]
    ranked_d = score_and_rank_creators(eval_d, min_relevance=0.0)
    rel_d = []
    for c in ranked_d:
        if max(float(c.get("domain_relevance_score") or 0), float(c.get("topic_relevance_score") or 0)) < 0.25:
            continue
        ok_t, _ = verify_video_content_relevance(c, "Technology & Gadgets")
        ok_g, _ = verify_video_content_relevance(c, "Gaming & Entertainment")
        if ok_t or ok_g:
            rel_d.append(c)

    res_d = optimize_campaign_constraint_safe(
        creators=rel_d,
        budget_inr=CAMPAIGN["budget_inr"],
        min_creators=CAMPAIGN["min_creators"],
        min_posts=CAMPAIGN["min_posts"],
        max_posts_per_creator=CAMPAIGN["max_posts_per_creator"],
        min_video_pct=CAMPAIGN["min_video_pct"],
        target_reach=CAMPAIGN["target_reach"],
        target_engagement_pct=CAMPAIGN["target_engagement_pct"],
        max_budget_share_per_creator=0.35,  # matches existing PlannerAgent P0 default
        allow_below_min=False,
    )

    out = {
        "campaign": CAMPAIGN,
        "A": res_a,
        "B": res_b,
        "C": res_c,
        "D": {k: v for k, v in res_d.items() if k != "selected_creators"},
        "D_selected": [
            {
                "creator_name": c.get("creator_name"),
                "channel_id": c.get("channel_id"),
                "source": "Existing DB" if c.get("classification") == "existing" else "Phoenix Unseen",
                "posts": c.get("posts_allocated"),
                "cost_inr": c.get("allocated_estimated_cost_inr"),
                "pred_views_per_post": c.get("predicted_views"),
                "smoothed_er_pct": c.get("smoothed_engagement_rate_pct"),
            }
            for c in res_d.get("selected_creators", [])
        ],
    }
    out_path = BASE_DIR / "data" / "discovery" / "phase8_comparison_report.json"
    out_path.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")

    print("=" * 124)
    print("PHASE 8: TECHNOVA AI SMARTPHONE LAUNCH 2027 — FOUR-SCENARIO COMPARISON (A vs B vs C vs D)")
    print("=" * 124)
    print(f"{'Metric':<28} {'A (Exist/Bal)':>20} {'B (Comb/Bal)':>20} {'C (Comb/Reach)':>22} {'D (MILP Safe)':>24}")
    print("-" * 124)
    for k, fmt in [
        ("eligible_count", "{}"),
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
        ("feasible", "{}"),
    ]:
        vals = []
        for r in (res_a, res_b, res_c, res_d):
            v = r.get(k)
            vals.append(fmt.format(v) if v is not None else "N/A")
        print(f"{k:<28} {vals[0]:>20} {vals[1]:>20} {vals[2]:>22} {vals[3]:>24}")
    print("-" * 124)
    print(f"A unmet: {res_a['unmet_constraints']}")
    print(f"B unmet: {res_b['unmet_constraints']}")
    print(f"C unmet: {res_c['unmet_constraints']}")
    print(f"D unmet: {res_d['unmet_constraints']}")
    if res_d.get("conflicting_constraints"):
        print(f"D conflicts: {res_d['conflicting_constraints']}")
    if res_d.get("closest_valid_alternative"):
        print(f"D closest alternative: {res_d['closest_valid_alternative']}")
    if res_d.get("selected_creators"):
        print(f"\n--- SCENARIO D SELECTED CREATORS ({len(res_d['selected_creators'])}, {res_d['allocated_posts']} posts) ---")
        for i, c in enumerate(res_d["selected_creators"], 1):
            src = "Existing DB" if c.get("classification") == "existing" else "Phoenix Unseen"
            print(
                f"  {i:>2}. {c['creator_name'][:28]:<28} [{src:<14}] posts={c['posts_allocated']} "
                f"cost={c['allocated_estimated_cost_inr']:>8,.0f} pred_v={int(c['predicted_views']):>10,} "
                f"er={str(c.get('smoothed_engagement_rate_pct')):>6}%"
            )
    print(f"\n[REPORT] Saved {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
