"""Regression Tests A–I: Campaign Context Isolation, Creator Availability Recommendation,
Technical Guruji Prediction-Date Integrity, and Authoritative Candidate Count Consistency.
"""

from __future__ import annotations

import concurrent.futures
import sys
from pathlib import Path

import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(BASE_DIR))

from scripts.planner.availability_recommendation import (
    build_creator_availability_recommendation,
    compute_campaign_context_fingerprint,
)
from scripts.planner.domain_taxonomy import expand_niche_topics
from scripts.planner.planner_agent import PlannerAgent


def main() -> int:
    passed = 0
    total = 0

    def check(name: str, cond: bool, detail: str = "") -> None:
        nonlocal passed, total
        total += 1
        print(f"[{'PASS' if cond else 'FAIL'}] {name}" + (f" :: {detail}" if detail else ""))
        if cond:
            passed += 1

    # TEST A: Gaming Headset -> Electric Mobility topic expansion isolation
    gaming_topics = expand_niche_topics("Gaming", niche_text="Wireless gaming headset", topics=["gaming headset", "low-latency audio"])
    ev_topics = expand_niche_topics("Technology", niche_text="Automotive & Electric Mobility", topics=["electric vehicles", "electric scooters"])
    bad_gaming_in_ev = [t for t in ev_topics if "headset" in t or "gaming" in t or "surround sound" in t or "microphone" in t]
    check("A_gaming_to_ev_isolation", len(bad_gaming_in_ev) == 0 and "electric scooter" in ev_topics, f"leaked={bad_gaming_in_ev}")

    # TEST B: Reverse order (Electric Mobility -> Gaming)
    ev_first = expand_niche_topics("Technology", niche_text="Electric mobility", topics=["ev charging", "electric vehicle"])
    gaming_second = expand_niche_topics("Gaming", niche_text="Gaming headset", topics=["gaming headset"])
    bad_ev_in_gaming = [t for t in gaming_second if "electric scooter" in t or "ev charging" in t or "lithium ion" in t]
    check("B_reverse_ev_to_gaming_isolation", len(bad_ev_in_gaming) == 0 and "electric scooter" in ev_first, f"leaked={bad_ev_in_gaming}")

    # TEST C: Campaign edit fingerprint isolation
    c_gaming = {"id": 1, "campaign_name": "Gaming Headset", "domain": "Gaming", "topics": ["gaming headset"], "budget_inr": 1_000_000, "max_creators": 8, "max_posts_per_creator": 3}
    c_ev = {"id": 6, "campaign_name": "NOVA X EV", "domain": "Technology", "topics": ["electric vehicles", "electric scooters"], "budget_inr": 2_500_000, "max_creators": 20, "max_posts_per_creator": 3}
    fp_ev_before = compute_campaign_context_fingerprint(c_ev)
    c_gaming_edited = dict(c_gaming, budget_inr=1_200_000, topics=["gaming keyboard"])
    fp_ev_after = compute_campaign_context_fingerprint(c_ev)
    check(
        "C_edit_gaming_leaves_ev_unchanged",
        fp_ev_before == fp_ev_after and compute_campaign_context_fingerprint(c_gaming) != compute_campaign_context_fingerprint(c_gaming_edited),
        f"ev_fp={fp_ev_after}",
    )

    # TEST D: Parallel topic expansion & fingerprinting never mix contexts
    def _task(idx: int):
        if idx % 2 == 0:
            return ("ev", expand_niche_topics("Technology", "Electric mobility", ["electric scooter"]))
        return ("gaming", expand_niche_topics("Gaming", "Gaming headset", ["gaming headset"]))

    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
        results = list(ex.map(_task, range(20)))
    ev_clean = all(not any("headset" in t for t in ts) for kind, ts in results if kind == "ev")
    gm_clean = all(not any("electric scooter" in t for t in ts) for kind, ts in results if kind == "gaming")
    check("D_parallel_isolation", ev_clean and gm_clean)

    # TEST E: Creator availability recommendation cases (20/11, 10/10, 8/15, 20/0)
    r_ins = build_creator_availability_recommendation(requested_creators=20, eligible_count=11, total_evaluated=300, relevant_count=40)
    r_eq = build_creator_availability_recommendation(requested_creators=10, eligible_count=10, total_evaluated=300, relevant_count=30)
    r_suf = build_creator_availability_recommendation(requested_creators=8, eligible_count=15, total_evaluated=300, relevant_count=35)
    r_zero = build_creator_availability_recommendation(requested_creators=20, eligible_count=0, total_evaluated=300, relevant_count=0, top_exclusion_reasons=["300 excluded for topic mismatch"])
    check("E1_req20_avail11", r_ins["status"] == "insufficient" and r_ins["recommended_creators"] == 11 and r_ins["shortage"] == 9 and r_ins["requires_user_action"] is True)
    check("E2_req10_avail10", r_eq["status"] == "sufficient" and r_eq["recommended_creators"] == 10 and r_eq["shortage"] == 0)
    check("E3_req8_avail15", r_suf["status"] == "sufficient" and r_suf["recommended_creators"] == 8 and r_suf["shortage"] == 0)
    check("E4_req20_avail0_no_zero_plan", r_zero["status"] == "none_available" and r_zero["recommended_creators"] == 0 and "cannot be approved" in r_zero["explanation"])

    # TEST F & G: Accepted recommendation exact_creators enforcement & infeasible revised plan
    agent = PlannerAgent()
    c_df = pd.read_csv(BASE_DIR / "data" / "master_creators.csv")
    v_df = pd.read_csv(BASE_DIR / "data" / "processed" / "processed_videos.csv")

    p_f = agent.build_plan(
        {"brand": "Test Accept", "goal": "Awareness", "topics": ["gaming", "technology"]},
        c_df, v_df, "2026-10-01", 1_000_000.0, target_domain="Gaming", exact_creators=6,
    )
    check("F_accepted_exact_count_selected", p_f["feasible"] is True and len(p_f["selected_creators"]) == 6, f"selected={len(p_f['selected_creators'])}")

    p_g = agent.build_plan(
        {"brand": "Test Infeasible", "goal": "Awareness", "topics": ["gaming", "technology"]},
        c_df, v_df, "2026-10-01", 5_000.0, target_domain="Gaming", exact_creators=6,
    )
    check("G_infeasible_revised_budget_not_approved", p_g["feasible"] is False and len(p_g["selected_creators"]) == 0, f"reason={p_g['status_reason'][:80]}")

    # TEST H: Technical Guruji prediction-date integrity (zero videos before 2026-10-01)
    tg = v_df[v_df["creator_name"] == "Technical Guruji"]
    tg_dt = pd.to_datetime(tg["published_at"], utc=True, errors="coerce")
    n_before = int((tg_dt < pd.Timestamp("2026-10-01T00:00:00Z")).sum())
    check("H_technical_guruji_temporal_integrity", len(tg) == 40 and n_before == 0, f"total={len(tg)}, before_2026_10_01={n_before}")

    # TEST I: Authoritative count consistency between plan output and availability rec
    elig_auth = int(p_f.get("eligible_candidates_count") or p_f.get("summary_metrics", {}).get("eligible_candidates_count") or 0)
    rec_i = build_creator_availability_recommendation(requested_creators=20, eligible_count=elig_auth, selected_count=len(p_f["selected_creators"]))
    check("I_authoritative_count_consistency", elig_auth > 0 and rec_i["eligible_count"] == elig_auth and rec_i["recommended_creators"] == min(20, elig_auth), f"elig={elig_auth}, rec={rec_i['recommended_creators']}")

    print(f"\nSUMMARY: {passed}/{total} campaign isolation & availability tests passed.")
    return 0 if passed == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
