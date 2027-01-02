"""Investigate NOVA X Electric Mobility campaign across all 800 creators (300 Existing + 500 Phoenix).

Read-only: never modifies datasets, SQLite records, or frozen models.
Never fabricates candidates or weakens relevance rules.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(BASE_DIR))

from scripts.discovery.constraint_safe_optimizer import optimize_campaign_constraint_safe
from scripts.discovery.deduplicator import CreatorDeduplicator
from scripts.discovery.providers import InternalDatasetProvider
from scripts.planner.domain_taxonomy import classify_creator_taxonomy, score_campaign_niche_relevance

NOVA_X = {
    "campaign_name": "NOVA X Electric Mobility",
    "domain": "Technology",
    "niche": "Automotive & Electric Mobility",
    "topics": ["electric mobility", "electric vehicles", "automotive", "electric scooter", "ev charging", "battery"],
    "target_creators": 20,
    "budget_inr": 2_500_000.0,
    "min_posts": 60,
    "max_posts_per_creator": 3,
    "target_reach": 12_000_000.0,
    "target_engagement_pct": 4.5,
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
            phoenix_500.append(rec)

    dedup = CreatorDeduplicator(internal_all)
    combined, _ = dedup.deduplicate_and_classify(internal_all, phoenix_500)

    ev_matches = []
    ev_manual_review = []
    ev_below4k = []
    tech_rejected_non_ev = 0
    gaming_rejected_non_ev = 0
    total_rejected = 0

    for c in combined:
        ok, meta = score_campaign_niche_relevance(
            c,
            campaign_domain=NOVA_X["domain"],
            niche_text=NOVA_X["niche"],
            topics=NOVA_X["topics"],
        )
        tax = classify_creator_taxonomy(c)
        status = meta.get("audit_status", "rejected_unrelated")
        if status == "manual_review":
            ev_manual_review.append({
                "channel_id": c.get("channel_id"),
                "creator_name": c.get("creator_name"),
                "classification": c.get("classification"),
                "domain": c.get("primary_domain") or c.get("domain"),
                "subscribers": c.get("subscribers"),
                "ev_evidence": meta,
            })
            continue
        if not ok:
            total_rejected += 1
            if tax["primary_domain"] == "Technology" or str(c.get("domain", "")).lower().startswith("tech"):
                tech_rejected_non_ev += 1
            if tax["primary_domain"] == "Gaming" or str(c.get("domain", "")).lower().startswith("gam"):
                gaming_rejected_non_ev += 1
            continue

        subs = c.get("subscribers")
        entry = {
            "channel_id": c.get("channel_id"),
            "creator_name": c.get("creator_name"),
            "classification": c.get("classification"),
            "domain": c.get("primary_domain") or c.get("domain"),
            "tax_primary": tax["primary_domain"],
            "tax_secondary": tax["secondary_domains"],
            "subscribers": subs,
            "predicted_views": c.get("median_views") if c.get("median_views") is not None else c.get("avg_views"),
            "engagement_rate_pct": c.get("engagement_rate_pct"),
            "smoothed_engagement_rate_pct": c.get("smoothed_engagement_rate_pct"),
            "estimated_cost_inr": c.get("estimated_cost_inr") or 40_000.0,
            "domain_relevance_score": max(0.5, meta["score"]),
            "topic_relevance_score": meta["score"],
            "validation_status": c.get("validation_status", "validated"),
            "below_minimum_audience_threshold": bool(subs is not None and int(subs) < 4000),
            "ev_evidence": meta,
        }
        if subs is not None and int(subs) < 4000:
            ev_below4k.append(entry)
        else:
            ev_matches.append(entry)

    # Also test MILP feasibility with the real EV pool
    milp_res = optimize_campaign_constraint_safe(
        creators=ev_matches,
        budget_inr=NOVA_X["budget_inr"],
        min_creators=NOVA_X["target_creators"],
        min_posts=NOVA_X["min_posts"],
        max_posts_per_creator=NOVA_X["max_posts_per_creator"],
        min_video_pct=60.0,
        target_reach=NOVA_X["target_reach"],
        target_engagement_pct=NOVA_X["target_engagement_pct"],
        max_budget_share_per_creator=0.35,
        allow_below_min=False,
    )

    report = {
        "campaign": NOVA_X,
        "total_pool_searched": len(combined),
        "previous_broad_ev_count": 23,
        "false_positives_removed": max(0, 23 - len(ev_matches)),
        "strong_ev_eligible_4k": len(ev_matches),
        "manual_review_count": len(ev_manual_review),
        "genuinely_relevant_ev_below_4k": len(ev_below4k),
        "rejected_unrelated_total": total_rejected,
        "shortage_to_target_20": max(0, NOVA_X["target_creators"] - len(ev_matches)),
        "tech_non_ev_rejected": tech_rejected_non_ev,
        "gaming_non_ev_rejected": gaming_rejected_non_ev,
        "eligible_ev_creators": ev_matches,
        "manual_review_creators": ev_manual_review,
        "below_4k_ev_creators": ev_below4k,
        "milp_feasible": milp_res["feasible"],
        "milp_status_reason": milp_res["status_reason"],
        "milp_unmet_constraints": milp_res["unmet_constraints"],
        "milp_conflicting_constraints": milp_res["conflicting_constraints"],
    }
    out = BASE_DIR / "data" / "discovery" / "nova_x_investigation.json"
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    print("=" * 92)
    print("NOVA X ELECTRIC MOBILITY — PRECISION RE-AUDIT (800 CREATORS, AMBIGUOUS WORDS REMOVED)")
    print("=" * 92)
    print(f"Total pool searched               : {len(combined)}")
    print(f"Previous broad matches            : 23 -> Strong EV (>=4K): {len(ev_matches)} (false positives removed: {report['false_positives_removed']})")
    print(f"Potential / manual review queue   : {len(ev_manual_review)}")
    print(f"Strong EV below 4K (retained)     : {len(ev_below4k)}")
    print(f"Rejected unrelated total          : {total_rejected} (Tech non-EV={tech_rejected_non_ev}, Gaming non-EV={gaming_rejected_non_ev})")
    print(f"Honest shortage to 20 creators    : {report['shortage_to_target_20']}")
    print(f"MILP feasible                     : {milp_res['feasible']} ({milp_res['status_reason']})")
    print("\nStrong EV / Automotive creators (>=4K):")
    for i, c in enumerate(ev_matches, 1):
        print(
            f"  {i:>2}. {c['creator_name'][:28]:<28} [{c['classification']:<8}] subs={str(c['subscribers']):>10} "
            f"hits={c['ev_evidence']['matching_videos']}/{c['ev_evidence']['videos_checked']} "
            f"terms={c['ev_evidence']['matched_terms'][:4]}"
        )
    print("\nManual review queue:")
    for i, c in enumerate(ev_manual_review, 1):
        print(
            f"  {i:>2}. {c['creator_name'][:28]:<28} [{c['classification']:<8}] subs={str(c['subscribers']):>10} "
            f"hits={c['ev_evidence']['matching_videos']}/{c['ev_evidence']['videos_checked']} "
            f"terms={c['ev_evidence']['matched_terms'][:4]}"
        )
    print(f"\n[REPORT] Saved {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
