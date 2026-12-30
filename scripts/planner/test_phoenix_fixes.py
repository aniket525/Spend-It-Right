"""Regression tests for Project Phoenix fixes:
  1. Safe multi-word & category-aware topic matching (no creator names hardcoded)
  2. Separate rejection attribution counters (no misattribution to Campaign Auditor)
  3. Clear missing-pre-cutoff historical coverage explanation
  4. Hard 28-day, 10-post, and trust-score constraints preserved
"""

import sys
from pathlib import Path
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(BASE_DIR / "scripts" / "planner"))
sys.path.insert(0, str(BASE_DIR / "backend"))

from eligibility import filter_eligible_creators, match_brief_topics
from planner_agent import PlannerAgent
import config


def main():
    passed = 0
    total = 0

    def check(name, cond, detail=""):
        nonlocal passed, total
        total += 1
        print(f"[{'PASS' if cond else 'FAIL'}] {name}: {detail}")
        if cond:
            passed += 1

    # 1. Multi-word topic matching: Gaming & Technology match via category_relevance
    m_gam = match_brief_topics(["gaming laptop"], "Gaming", "gta 5 gameplay episode")
    m_tech = match_brief_topics(["gaming laptop"], "Technology", "smartphone unboxing review")
    check(
        "01_multiword_gaming_tech_category_relevance",
        m_gam["matched"] and m_gam["match_types"]["gaming laptop"] == "category_relevance"
        and m_tech["matched"] and m_tech["match_types"]["gaming laptop"] == "category_relevance",
        f"gaming={m_gam['match_types']}, tech={m_tech['match_types']}",
    )

    # 2. Unrelated Fitness category rejected even with stray single-token overlap
    m_fit = match_brief_topics(["gaming laptop"], "Fitness", "best laptop bag for gym workout")
    check(
        "02_unrelated_fitness_rejected_despite_stray_token",
        not m_fit["matched"],
        m_fit["match_reason"],
    )

    # 3. Exact product phrase distinguishes exact_product_match from category_relevance
    m_exact = match_brief_topics(["gaming laptop"], "Fitness", "testing a gaming laptop while traveling")
    check(
        "03_exact_phrase_match_distinguished",
        m_exact["matched"] and m_exact["match_types"]["gaming laptop"] == "exact_product_match",
        f"types={m_exact['match_types']}",
    )

    # 4. Real dataset: Project Phoenix on 2026-10-01
    c_df = pd.read_csv(BASE_DIR / "data" / "master_creators.csv")
    v_df = pd.read_csv(BASE_DIR / "data" / "processed" / "processed_videos.csv")
    brief = {"topics": ["gaming laptop"], "avoid": ["gambling"]}
    elig, rej = filter_eligible_creators(c_df, v_df, brief, "2026-10-01T00:00:00Z")
    tg_rej = next(r for r in rej if r["creator_name"] == "Technical Guruji")
    fit_rej = next((r for r in rej if r["creator_name"] == "Fit Tuber"), None)
    tgam_in = any(elig["creator_name"] == "Techno Gamerz")
    check(
        "04_techno_gamerz_eligible_fit_tuber_rejected",
        tgam_in and (fit_rej is not None and fit_rej["stage"] == "topic"),
        f"elig={len(elig)}, techno_gamerz_eligible={tgam_in}, fit_tuber={fit_rej}",
    )
    check(
        "05_technical_guruji_missing_coverage_explained",
        tg_rej["stage"] == "recency" and "missing pre-cutoff coverage" in tg_rej["reason"],
        tg_rej["reason"],
    )

    # 5. End-to-end PlannerAgent run with separate attribution counters & min_trust_score=85
    planner = PlannerAgent(use_v2_router=True)
    plan = planner.build_plan(
        brief, c_df, v_df, "2026-10-01T00:00:00Z",
        total_budget=1_000_000.0, max_creators=12, min_trust_score=85.0,
    )
    r_cnt = plan["recency_rejected_count"]
    h_cnt = plan["history_rejected_count"]
    t_cnt = plan["topic_rejected_count"]
    a_cnt = plan["auditor_rejected_count"]
    f_cnt = plan["final_eligible_count"]
    check(
        "06_separate_rejection_attribution_present",
        r_cnt > 0 and h_cnt > 0 and t_cnt > 0 and (r_cnt + h_cnt + t_cnt + a_cnt + f_cnt <= 300) and plan["pre_rejected_count"] >= (r_cnt + h_cnt + t_cnt + a_cnt),
        f"recency={r_cnt}, history={h_cnt}, topic={t_cnt}, auditor={a_cnt}, final_elig={f_cnt}, pre_rejected={plan['pre_rejected_count']}",
    )
    trust_viol = [a for a in plan["selected_creators"] if float(a["trust_score"]) < 85.0]
    check(
        "07_trust_85_hard_enforced_and_feasible",
        plan["feasible"] and len(trust_viol) == 0 and len(plan["selected_creators"]) >= 4,
        f"feasible={plan['feasible']}, selected={len(plan['selected_creators'])}, spent={plan['total_expenditure']:,.0f}, trust_violations={len(trust_viol)}",
    )

    # 6. All three experimental feature flags remain OFF by default
    check(
        "08_all_feature_flags_default_off",
        (not config.INFLUENCER_INTEL_V2_ENABLED)
        and (not config.CAMPAIGN_AUDITOR_P2_ENABLED)
        and (not config.TREND_SCOUT_P2_ENABLED),
        f"v2={config.INFLUENCER_INTEL_V2_ENABLED}, aud_p2={config.CAMPAIGN_AUDITOR_P2_ENABLED}, ts_p2={config.TREND_SCOUT_P2_ENABLED}",
    )

    print(f"\nSUMMARY: {passed}/{total} Project Phoenix fix tests passed.")
    if passed != total:
        sys.exit(1)


if __name__ == "__main__":
    main()
