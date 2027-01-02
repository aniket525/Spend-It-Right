"""Regression Tests A–J: Strict EV & Automotive Mobility Niche Relevance."""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(BASE_DIR))

from scripts.planner.domain_taxonomy import score_campaign_niche_relevance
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

    # A. Relevant dedicated EV creator -> Eligible (highest priority)
    c_ev = {
        "creator_name": "EV Drive India",
        "domain": "Technology",
        "recent_titles": [
            "Tata Nexon EV 45 battery range test on highway",
            "Ola Electric scooter real-world EV ownership experience",
            "EV charging infrastructure across Delhi to Jaipur",
        ],
    }
    ok_a, m_a = score_campaign_niche_relevance(c_ev, "Technology", "Automotive & Electric Mobility", ["electric mobility", "electric vehicles"])
    check("A_dedicated_ev_creator_eligible", ok_a and m_a["niche_tier"] == "dedicated_ev", f"tier={m_a['niche_tier']}, score={m_a['score']}")

    # B. Dedicated automotive reviewer -> Eligible
    c_auto = {
        "creator_name": "AutoRush Reviews",
        "domain": "Technology",
        "recent_titles": [
            "Automotive review: new electric SUV launch and features",
            "Electric car comparison: range test and charging station check",
            "EV review: cabin tech and ADAS test",
        ],
    }
    ok_b, m_b = score_campaign_niche_relevance(c_auto, "Technology", "Automotive & Electric Mobility", ["electric mobility", "automotive"])
    check("B_dedicated_automotive_reviewer_eligible", ok_b and m_b["niche_tier"] in ("dedicated_ev", "automotive_reviewer"), f"tier={m_b['niche_tier']}, score={m_b['score']}")

    # C. General technology creator without EV content -> Rejected
    c_tech = {
        "creator_name": "Gadget Review Zone",
        "domain": "Technology",
        "recent_titles": [
            "Top 5 smartphones under 20000 with great technology",
            "Best gadgets and electronics for your desk setup",
            "Mobile innovation and laptop unboxing 2026",
        ],
    }
    ok_c, m_c = score_campaign_niche_relevance(c_tech, "Technology", "Automotive & Electric Mobility", ["electric mobility", "electric vehicles"])
    check("C_general_tech_no_ev_rejected", not ok_c and m_c["audit_status"] == "rejected_unrelated", f"reason={m_c['classification_reason']}")

    # D. Gaming creator -> Rejected (even if mentioning EV word!)
    c_game = {
        "creator_name": "ProGamerYT",
        "domain": "Gaming",
        "recent_titles": [
            "Driving an electric car in GTA 5 electric vehicle mod!",
            "New electric bike stunt in BGMI gameplay",
            "Valorant esports tournament highlights",
        ],
    }
    ok_d, m_d = score_campaign_niche_relevance(c_game, "Technology", "Automotive & Electric Mobility", ["electric mobility", "electric vehicles"])
    check("D_gaming_creator_rejected", not ok_d and m_d["niche_tier"] == "excluded_non_ev", f"reason={m_d['classification_reason']}")

    # E. Finance / stock market creator -> Excluded from primary product launch
    c_fin = {
        "creator_name": "Stock Market INDIA",
        "domain": "Finance",
        "recent_titles": [
            "ATHER ENERGY share latest news today",
            "IRFC vs ATHER electric vehicle stock analysis",
            "Nifty 50 falling today market update",
        ],
    }
    ok_e, m_e = score_campaign_niche_relevance(c_fin, "Technology", "Automotive & Electric Mobility", ["electric mobility", "electric vehicles"])
    check("E_finance_creator_excluded_primary", not ok_e and m_e["niche_tier"] == "secondary_finance_news_policy", f"reason={m_e['classification_reason']}")

    # F. General education creator -> Rejected
    c_edu = {
        "creator_name": "JEE Physics Hub",
        "domain": "Education",
        "recent_titles": [
            "NCERT Class 12 electric field and potential lecture",
            "NEET chemistry revision class",
            "How electric vehicles work - board exam question",
        ],
    }
    ok_f, m_f = score_campaign_niche_relevance(c_edu, "Technology", "Automotive & Electric Mobility", ["electric mobility", "electric vehicles"])
    check("F_education_creator_rejected", not ok_f and m_f["niche_tier"] == "excluded_non_ev", f"reason={m_f['classification_reason']}")

    # G. General tech creator with repeated recent EV content -> Eligible with lower priority than dedicated EV
    c_tev = {
        "creator_name": "TechReviewerDaily",
        "domain": "Technology",
        "recent_titles": [
            "Phone unboxing and camera test",
            "Best budget laptop review",
            "Smartwatch review 2026",
            "Wireless earbuds test",
            "Tablet comparison review",
            "Best electric scooter under 1 lakh: Ather vs Ola S1",
            "Real-world EV charging and battery pack review",
        ],
    }
    ok_g, m_g = score_campaign_niche_relevance(c_tev, "Technology", "Automotive & Electric Mobility", ["electric mobility", "electric scooter"])
    check(
        "G_tech_with_repeated_ev_eligible_lower_priority",
        ok_g and m_g["niche_tier"] in ("tech_with_ev_coverage", "ev_battery_specialist") and m_g["score"] < m_a["score"],
        f"tier={m_g['niche_tier']}, tech_ev_score={m_g['score']} < dedicated_ev_score={m_a['score']}",
    )

    # H. Insufficient relevant creators in real dataset -> Infeasible plan, zero unrelated substitutions
    agent = PlannerAgent()
    c_df = pd.read_csv(BASE_DIR / "data" / "master_creators.csv")
    v_df = pd.read_csv(BASE_DIR / "data" / "processed" / "processed_videos.csv")
    p_novax = agent.build_plan(
        {
            "brand": "NOVA X Electric Mobility",
            "goal": "Launch awareness",
            "topics": ["electric vehicles", "electric scooters", "electric mobility", "ev charging infrastructure", "battery technology", "automotive technology"],
        },
        c_df, v_df, "2026-10-01", 2_500_000.0, target_domain="Technology", exact_creators=20,
    )
    elig_cnt = int(p_novax.get("eligible_candidates_count") or 0)
    print(f"  [NOVA X REAL POOL] eligible={elig_cnt}, feasible={p_novax['feasible']}, reason={p_novax['status_reason']}")
    check("H_insufficient_ev_infeasible_no_substitutions", p_novax["feasible"] is False and elig_cnt < 20 and len(p_novax["selected_creators"]) == 0)

    # I. Campaign isolation: Gaming topics NOT present in NOVA X campaign #6 in SQLite
    con = sqlite3.connect(str(BASE_DIR / "database" / "spend_it_right.db"))
    cur = con.cursor()
    cur.execute("SELECT topics_json FROM campaigns WHERE id=6")
    t6 = str(cur.fetchone()[0]).lower()
    check("I_campaign_6_no_gaming_topics", "headset" not in t6 and "low-latency" not in t6 and "surround sound" not in t6)

    # J. Historical plan versions 10, 11, 12 remain unchanged
    cur.execute("SELECT id, version, feasible, status_reason FROM campaign_plans WHERE id IN (10,11,12) ORDER BY id")
    hist = cur.fetchall()
    con.close()
    check(
        "J_historical_plans_10_11_12_unchanged",
        len(hist) == 3
        and hist[0][2] == 0 and "Only 6 eligible" in hist[0][3]
        and hist[1][2] == 0 and "Only 6 eligible" in hist[1][3]
        and hist[2][2] == 0 and "Only 11 eligible" in hist[2][3],
        f"hist={hist}",
    )

    print(f"\nSUMMARY: {passed}/{total} strict EV niche tests passed.")
    return 0 if passed == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
