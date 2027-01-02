"""Unit tests for the Comprehensive 13-Domain Taxonomy & Campaign Niche Relevance Engine."""

from __future__ import annotations

import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(BASE_DIR))

from scripts.planner.domain_taxonomy import (
    DOMAIN_TAXONOMY,
    canonicalize_domain,
    classify_creator_taxonomy,
    expand_niche_topics,
    score_campaign_niche_relevance,
)


def main() -> int:
    passed = 0
    total = 0

    def check(name: str, cond: bool, detail: str = "") -> None:
        nonlocal passed, total
        total += 1
        print(f"[{'PASS' if cond else 'FAIL'}] {name}" + (f" :: {detail}" if detail else ""))
        if cond:
            passed += 1

    # 1. All 13 primary domains exist
    expected_13 = {"Technology", "Finance", "Education", "Fashion", "Fitness", "Food", "Travel", "Entertainment", "Beauty", "Lifestyle", "Gaming", "Sports", "News"}
    check("1_all_13_primary_domains_present", expected_13.issubset(set(DOMAIN_TAXONOMY.keys())), f"count={len(DOMAIN_TAXONOMY)}")

    # 2. Domain synonym mapping
    check(
        "2_domain_synonym_aliases",
        canonicalize_domain("Technology & Gadgets") == "Technology"
        and canonicalize_domain("Automotive & Electric Mobility") == "Technology"
        and canonicalize_domain("Business & Entrepreneurship") == "Finance"
        and canonicalize_domain("Beauty & Skincare") == "Beauty",
    )

    # 3. Daily routine -> Lifestyle
    c_daily = {"recent_titles": ["My 5am morning routine and daily routine", "Night routine and daily vlog reset", "Minimalism and habits for productivity"]}
    t_daily = classify_creator_taxonomy(c_daily)
    check("3_daily_routine_to_lifestyle", t_daily["primary_domain"] == "Lifestyle" and "Daily Routine" in t_daily["matched_subcategories"], f"res={t_daily}")

    # 4. Automation -> Technology (+ Artificial Intelligence tag)
    c_auto = {"recent_titles": ["Build AI automation workflows with n8n and Zapier", "Generative AI agent tutorial with Python"]}
    t_auto = classify_creator_taxonomy(c_auto)
    check("4_automation_to_technology", t_auto["primary_domain"] == "Technology" and "Automation" in t_auto["matched_subcategories"], f"res={t_auto}")

    # 5. Electric mobility -> Technology (+ Automotive Mobility cross-domain tag)
    c_ev = {"recent_titles": ["Ola S1 Pro electric scooter range test and battery pack review", "Tata Nexon EV charging station road trip"]}
    t_ev = classify_creator_taxonomy(c_ev)
    check("5_electric_mobility_to_technology_plus_auto", t_ev["primary_domain"] == "Technology" and "Automotive Mobility" in t_ev["secondary_domains"], f"res={t_ev}")

    # 6. Gaming accessories -> Gaming + Technology
    c_ga = {"recent_titles": ["Best wireless gaming headset review 2026", "Mechanical gaming keyboard and lightweight gaming mouse test"]}
    t_ga = classify_creator_taxonomy(c_ga)
    check("6_gaming_accessories_gaming_plus_tech", t_ga["primary_domain"] == "Gaming" and "Technology" in t_ga["secondary_domains"], f"res={t_ga}")

    # 7. Fitness nutrition -> Fitness + Food cross-domain
    c_fn = {"recent_titles": ["High protein meal prep and diet plan for muscle building", "Gym workout routine with whey protein and creatine"]}
    t_fn = classify_creator_taxonomy(c_fn)
    check("7_fitness_nutrition_cross_domain", t_fn["primary_domain"] == "Fitness" and "Food" in t_fn["secondary_domains"], f"res={t_fn}")

    # 8. Campaign-specific EV niche: EV creator PASSES, smartphone-only & gaming creators REJECTED
    ok_ev, m_ev = score_campaign_niche_relevance(c_ev, "Technology", niche_text="Automotive & Electric Mobility", topics=["electric mobility", "ev"])
    c_phone = {"recent_titles": ["iPhone 17 unboxing and camera test", "Samsung Galaxy S26 vs OnePlus speed test", "Best budget smartphone under 20000"]}
    ok_ph, m_ph = score_campaign_niche_relevance(c_phone, "Technology", niche_text="Automotive & Electric Mobility", topics=["electric mobility", "ev"])
    c_game = {"recent_titles": ["BGMI rank push clutch gameplay", "GTA 5 funny moments livestream", "Valorant esports tournament highlights"]}
    ok_gm, m_gm = score_campaign_niche_relevance(c_game, "Technology", niche_text="Automotive & Electric Mobility", topics=["electric mobility", "ev"])
    check(
        "8_nova_x_ev_niche_precision",
        ok_ev and (not ok_ph) and (not ok_gm),
        f"ev={ok_ev} ({m_ev['matched_terms']}), phone={ok_ph}, game={ok_gm}",
    )

    # 9. Ambiguous single keyword does NOT classify creator into Technology
    c_amb = {"recent_titles": ["My Sunday picnic vlog", "Cooking tea in the morning", "Visit to the local market with battery"]}
    t_amb = classify_creator_taxonomy(c_amb, fallback_domain="Lifestyle")
    check("9_single_ambiguous_keyword_not_misclassified", t_amb["primary_domain"] == "Lifestyle", f"res={t_amb}")

    # 10. Niche expansion produces rich EV & automation synonyms
    ev_exp = expand_niche_topics("Technology", niche_text="Electric mobility")
    check("10_ev_niche_expansion", "electric scooter" in ev_exp and "charging station" in ev_exp and "lithium ion" in ev_exp, f"expanded_count={len(ev_exp)}")

    # 11. Duplicate prevention: canonical primary domain is always a single string
    check("11_single_canonical_primary_domain", isinstance(t_ga["primary_domain"], str) and t_ga["primary_domain"] not in t_ga["secondary_domains"])

    print(f"\nSUMMARY: {passed}/{total} domain taxonomy tests passed.")
    return 0 if passed == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
