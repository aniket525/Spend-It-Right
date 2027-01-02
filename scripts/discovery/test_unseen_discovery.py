"""Comprehensive Automated Test Suite for Unseen Creator Discovery System (Tests 1-12 + DB Idempotency)."""

import os
import sys
import tempfile
from pathlib import Path
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(BASE_DIR / "scripts"))
sys.path.insert(0, str(BASE_DIR))

from discovery.discovery_engine import UnseenCreatorDiscoveryEngine
from discovery.providers import DiscoveryProviderError, InternalDatasetProvider
from discovery.query_generator import generate_discovery_queries


class FakeExternalProvider:
    name = "fake_authorized_provider"

    def __init__(self, items=None, fail=False):
        self.items = items or []
        self.fail = fail
        self.calls = 0

    def discover(self, queries, max_results_per_query=5, region_code="IN", domain_hint=""):
        self.calls += 1
        if self.fail:
            raise DiscoveryProviderError("Simulated external API HTTP 503 outage.")
        return [dict(x) for x in self.items]


def make_internal_df(rows):
    return pd.DataFrame(rows)


def make_videos_df(rows):
    return pd.DataFrame(rows)


def main():
    passed = 0
    total = 0

    def check(name, cond, detail=""):
        nonlocal passed, total
        total += 1
        print(f"[{'PASS' if cond else 'FAIL'}] {name}: {detail}")
        if cond:
            passed += 1

    # Shared minimal internal DB (Finance & Fitness only for Test 1!)
    fin_fit_creators = make_internal_df([
        {"channel_id": "UC_FIN_1", "creator_name": "Finance Pro", "domain": "Finance", "subscribers": 200000, "handle": "@financepro"},
        {"channel_id": "UC_FIT_1", "creator_name": "Fitness Guru", "domain": "Fitness", "subscribers": 500000, "handle": "@fitnessguru"},
    ])
    fin_fit_videos = make_videos_df([
        {"channel_id": "UC_FIN_1", "title": "Mutual funds SIP guide", "views": 40000, "likes": 1500, "comments": 120, "published_at": "2026-09-01T00:00:00Z"},
        {"channel_id": "UC_FIT_1", "title": "Full body workout routine", "views": 80000, "likes": 3000, "comments": 200, "published_at": "2026-09-02T00:00:00Z"},
    ])
    internal = InternalDatasetProvider(fin_fit_creators, fin_fit_videos)

    # TEST 1: Tech campaign with mostly finance/fitness DB discovers & recommends unseen tech creators
    tech_ext = FakeExternalProvider([
        {
            "platform": "YouTube", "channel_id": "UC_TECH_NEW_1", "username": "@techbytein",
            "profile_url": "https://www.youtube.com/channel/UC_TECH_NEW_1", "creator_name": "TechByte India",
            "domain": "Technology", "subscribers": 50000, "avg_views": 18000, "median_views": 15000,
            "engagement_rate_pct": 5.2, "recent_posts_count": 8,
            "recent_titles": ["AI Smartphone Camera Review", "Best 5G Android Gadget 2026"],
            "channel_description": "Indian smartphone and AI gadget reviewer", "discovery_source": "fake_ext",
        },
        {
            "platform": "YouTube", "channel_id": "UC_TECH_NEW_2", "username": "@gadgetlens",
            "profile_url": "https://www.youtube.com/channel/UC_TECH_NEW_2", "creator_name": "GadgetLens",
            "domain": "Technology", "subscribers": 120000, "avg_views": 35000, "median_views": 30000,
            "engagement_rate_pct": 4.1, "recent_posts_count": 6,
            "recent_titles": ["Mobile Photography Test", "Smartphone Chipset Benchmark"],
            "channel_description": "Consumer electronics reviews", "discovery_source": "fake_ext",
        },
    ])
    eng1 = UnseenCreatorDiscoveryEngine(internal, tech_ext)
    res1 = eng1.discover_for_campaign({"domain": "Technology", "topics": ["ai", "smartphone", "gadgets"]})
    unseen_names = [c["creator_name"] for c in res1["creators"] if c["classification"] == "unseen"]
    check("TEST_01_tech_discovers_unseen_over_fin_fit_db", len(unseen_names) == 2 and res1["summary"]["unseen_discovered"] == 2, f"unseen={unseen_names}")

    # TEST 2: Unseen creator 50K followers with strong tech relevance evaluated via cold-start signals
    tb = next(c for c in res1["creators"] if c["creator_name"] == "TechByte India")
    check(
        "TEST_02_50k_unseen_cold_start_evaluated",
        tb["classification"] == "unseen" and tb["predicted_views"] == 15000.0 and tb["prediction_confidence"] == "moderate" and tb["trust_score"] is None,
        f"pred={tb['predicted_views']}, conf={tb['prediction_confidence']}, trust={tb['trust_status']} (score={tb['trust_score']})",
    )

    # TEST 3: Unseen 1M creator with irrelevant content ranked far below 50K relevant creator (or excluded)
    mix_ext = FakeExternalProvider([
        {
            "platform": "YouTube", "channel_id": "UC_TECH_50K", "username": "@tech50k",
            "creator_name": "Tech50K", "domain": "Technology", "subscribers": 50000,
            "avg_views": 12000, "median_views": 12000, "engagement_rate_pct": 5.5,
            "recent_posts_count": 8, "recent_titles": ["AI Smartphone Review"], "discovery_source": "fake_ext",
        },
        {
            "platform": "YouTube", "channel_id": "UC_COOK_1M", "username": "@cook1m",
            "creator_name": "MegaCook1M", "domain": "Food", "subscribers": 1000000,
            "avg_views": 500000, "median_views": 450000, "engagement_rate_pct": 4.0,
            "recent_posts_count": 10, "recent_titles": ["Biryani Recipe at Home"], "discovery_source": "fake_ext",
        },
    ])
    eng3 = UnseenCreatorDiscoveryEngine(internal, mix_ext)
    res3 = eng3.discover_for_campaign({"domain": "Technology", "topics": ["ai", "smartphone"]}, min_relevance=0.0)
    names3 = [c["creator_name"] for c in res3["creators"]]
    t50 = next(c for c in res3["creators"] if c["creator_name"] == "Tech50K")
    c1m = next(c for c in res3["creators"] if c["creator_name"] == "MegaCook1M")
    check(
        "TEST_03_50k_relevant_outranks_1m_irrelevant",
        names3.index("Tech50K") < names3.index("MegaCook1M") and t50["unified_rank_score"] > c1m["unified_rank_score"] * 2,
        f"Tech50K={t50['unified_rank_score']} vs MegaCook1M={c1m['unified_rank_score']}",
    )

    # TEST 4: Duplicate creator appearing in internal DB and external discovery deduplicated
    dup_ext = FakeExternalProvider([
        {"platform": "YouTube", "channel_id": "UC_FIN_1", "username": "@financepro", "creator_name": "Finance Pro", "domain": "Finance", "subscribers": 200000},
        {"platform": "YouTube", "channel_id": "UC_NEW_FIN", "username": "@financepro", "creator_name": "Finance Pro Clone", "domain": "Finance", "subscribers": 200000},
    ])
    eng4 = UnseenCreatorDiscoveryEngine(internal, dup_ext)
    res4 = eng4.discover_for_campaign({"domain": "Finance", "topics": ["finance"]})
    check(
        "TEST_04_duplicate_eliminated_existing_preserved",
        res4["summary"]["duplicates_removed"] == 2 and len([c for c in res4["creators"] if c["channel_id"] == "UC_FIN_1"]) == 1 and res4["summary"]["unseen_discovered"] == 0,
        f"dups_removed={res4['summary']['duplicates_removed']}, unseen={res4['summary']['unseen_discovered']}",
    )

    # TEST 5: Insufficient performance data flagged cleanly
    insuff_ext = FakeExternalProvider([
        {"platform": "YouTube", "channel_id": "UC_NODATA", "username": "@nodata", "creator_name": "NoDataTech", "domain": "Technology", "subscribers": 25000, "avg_views": None, "median_views": None, "engagement_rate_pct": None, "recent_posts_count": 0},
    ])
    res5 = UnseenCreatorDiscoveryEngine(internal, insuff_ext).discover_for_campaign({"domain": "Technology", "topics": ["technology"]})
    nd = res5["creators"][0]
    check(
        "TEST_05_insufficient_data_flagged",
        nd["validation_status"] == "incomplete" and nd["prediction_confidence"] == "insufficient_data" and nd["prediction_note"] == "Insufficient data for reliable prediction.",
        f"status={nd['validation_status']}, conf={nd['prediction_confidence']}, note='{nd['prediction_note']}'",
    )

    # TEST 6: Suspicious engagement flagged for review
    susp_ext = FakeExternalProvider([
        {"platform": "YouTube", "channel_id": "UC_SUSP", "username": "@susptech", "creator_name": "SuspTech", "domain": "Technology", "subscribers": 100000, "avg_views": 50000, "median_views": 50000, "engagement_rate_pct": 65.0, "recent_posts_count": 8},
    ])
    res6 = UnseenCreatorDiscoveryEngine(internal, susp_ext).discover_for_campaign({"domain": "Technology", "topics": ["technology"]})
    sp = res6["creators"][0]
    check(
        "TEST_06_suspicious_engagement_flagged",
        sp["validation_status"] == "suspicious" and sp["trust_status"] == "flagged_for_review" and any("suspicious_high_engagement_rate" in f for f in sp["flags"]),
        f"status={sp['validation_status']}, flags={sp['flags']}",
    )

    # TEST 7: Limited budget respected strictly
    plan7 = eng1.build_budget_aware_plan(res1["creators"], budget_inr=50_000.0, min_creators=2, target_posts=4)
    check(
        "TEST_07_budget_limit_respected",
        plan7["total_estimated_cost_inr"] <= 50_000.0 and len(plan7["selected_creators"]) >= 1,
        f"spent={plan7['total_estimated_cost_inr']}, budget=50000, allocs={len(plan7['selected_creators'])}",
    )

    # TEST 8: External API outage handled gracefully without crash
    fail_eng = UnseenCreatorDiscoveryEngine(internal, FakeExternalProvider(fail=True))
    res8 = fail_eng.discover_for_campaign({"domain": "Finance", "topics": ["finance"]})
    check(
        "TEST_08_external_outage_graceful_degradation",
        res8["provider_status"] == "degraded" and "503" in res8["provider_error"] and res8["summary"]["existing_discovered"] == 1,
        f"status={res8['provider_status']}, existing={res8['summary']['existing_discovered']}",
    )

    # TEST 9: Two unrelated campaigns generate distinct discovery queries & results
    q_tech = generate_discovery_queries({"domain": "Technology", "topics": ["smartphone", "ai"]})
    q_fit = generate_discovery_queries({"domain": "Fitness", "topics": ["workout", "nutrition"]})
    check("TEST_09_distinct_domain_queries", set(q_tech).isdisjoint(set(q_fit)), f"tech={q_tech[:2]}, fit={q_fit[:2]}")

    # TEST 10: Campaign requesting 40 content posts accounted for by planner
    plan10 = eng1.build_budget_aware_plan(res1["creators"], budget_inr=5_000_000.0, min_creators=2, target_posts=40, max_posts_per_creator=3)
    check(
        "TEST_10_40_post_volume_accounted_with_warning",
        plan10["target_posts"] == 40 and plan10["allocated_posts"] == 6 and len(plan10["warnings"]) > 0,
        f"allocated={plan10['allocated_posts']}/40, warnings={plan10['warnings']}",
    )

    # TEST 11: Repeated discovery sessions prevent duplicate DB records (idempotency!)
    os.environ["DATABASE_URL"] = "sqlite:///" + tempfile.mktemp(suffix=".db").replace("\\", "/")
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from backend.database import Base
    from backend.models import DiscoveredCreator
    from backend.routers.discovery_router import _upsert_discovered_creators

    eng_db = create_engine(os.environ["DATABASE_URL"], connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=eng_db)
    SessionLocal = sessionmaker(bind=eng_db)
    db = SessionLocal()
    _upsert_discovered_creators(db, res1["creators"])
    c1 = db.query(DiscoveredCreator).count()
    _upsert_discovered_creators(db, res1["creators"])
    c2 = db.query(DiscoveredCreator).count()
    db.close()
    check("TEST_11_repeated_persistence_idempotent", c1 == 2 and c2 == 2, f"count_after_1={c1}, count_after_2={c2}")

    # TEST 12: All discovered creators irrelevant -> clear empty result, no forced recommendations
    irrel_ext = FakeExternalProvider([
        {"platform": "YouTube", "channel_id": "UC_XYZ", "creator_name": "CookingXYZ", "domain": "Food", "subscribers": 500000, "avg_views": 100000, "median_views": 100000, "engagement_rate_pct": 4.0, "recent_posts_count": 10},
    ])
    res12 = UnseenCreatorDiscoveryEngine(internal, irrel_ext).discover_for_campaign({"domain": "Travel", "topics": ["hiking", "ladakh"]})
    check(
        "TEST_12_no_suitable_creators_reported_clearly",
        res12["summary"]["total_relevant"] == 0 and "No suitable creators found" in res12["message"],
        f"relevant={res12['summary']['total_relevant']}, msg='{res12['message']}'",
    )

    print(f"\nSUMMARY: {passed}/{total} Unseen Creator Discovery tests passed.")
    if passed != total:
        sys.exit(1)


if __name__ == "__main__":
    main()
