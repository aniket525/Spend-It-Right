"""Part 6 Integration Test Suite: Influencer Intel v2 Tiered Router + Adapter + Planner + Feature Flag.

Covers all 15 required scenarios and verifies:
- Correct router selection across k = 0, 1, 3, 5, 6, 9, 10
- Correct Shorts & long-form causal duration handling (no silent 300.0s default)
- Missing historical data, invalid/future/duplicate post rejection
- Feature flag OFF (default -> v1) and ON (-> v2 router adapter)
- Frozen v2 SHA-256 unchanged (7bb86f3bc146dd4e9c7438b2635ed387c8d3f4484004461b00dc0e798dc29625)
- Zero forbidden features & zero future leakage
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
import numpy as np
import pandas as pd
import pytest

BASE_DIR = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(BASE_DIR / "scripts" / "influencer_intel_cold_start"))
sys.path.insert(0, str(BASE_DIR / "scripts" / "influencer_intel_v2"))
sys.path.insert(0, str(BASE_DIR / "scripts" / "planner"))
sys.path.insert(0, str(BASE_DIR / "scripts" / "orchestrator"))

from backend import config as backend_config
from planner_agent import PlannerAgent
from planner_tools import PlannerToolkit
from v2_router_adapter import InfluencerIntelV2RouterAgent, resolve_target_duration
from test_v2_safety import assert_no_forbidden_features

FROZEN_V2_PATH = BASE_DIR / "models" / "influencer_intel_v2" / "influencer_intel_v2_model.joblib"
EXPECTED_V2_SHA256 = "7bb86f3bc146dd4e9c7438b2635ed387c8d3f4484004461b00dc0e798dc29625"
PRED_DATE = "2026-10-01T00:00:00Z"


def _make_posts(n: int, duration_seconds: float | None = 600.0, start_date: str = "2026-06-01") -> list[dict]:
    base = pd.Timestamp(start_date, tz="UTC")
    posts = []
    for i in range(n):
        d = base + pd.Timedelta(days=i * 5)
        posts.append({
            "video_id": f"VID_{i}",
            "published_at": d.isoformat(),
            "views": 10000 + (i % 4) * 2000,
            "likes": 500 + i * 20,
            "comments": 40 + i * 2,
            "duration_seconds": duration_seconds,
            "title": f"Sample video {i} review",
            "description": "Helpful test description",
        })
    return posts


@pytest.fixture(scope="module")
def adapter() -> InfluencerIntelV2RouterAgent:
    return InfluencerIntelV2RouterAgent()


@pytest.fixture(scope="module")
def master_data():
    creators = pd.read_csv(BASE_DIR / "data" / "master_creators.csv")
    videos = pd.read_csv(BASE_DIR / "data" / "processed" / "processed_videos.csv")
    return creators, videos


def _check_contract(res: dict, expected_model: str, expected_k: int, expected_tier: str):
    required = {
        "model_used", "eligible_previous_post_count", "reliability_tier",
        "history_disclosure", "predicted_result", "low_80", "high_80",
    }
    assert required.issubset(res.keys())
    assert res["model_used"] == expected_model
    assert res["eligible_previous_post_count"] == expected_k
    assert res["reliability_tier"] == expected_tier
    assert isinstance(res["history_disclosure"], str) and len(res["history_disclosure"]) > 10
    assert np.isfinite(res["predicted_result"])
    assert np.isfinite(res["low_80"]) and np.isfinite(res["high_80"])
    assert res["low_80"] <= res["predicted_result"] <= res["high_80"]


def test_01_zero_history_creator(adapter):
    res = adapter.predict([], PRED_DATE, "Technology", "New creator video")
    _check_contract(res, "baseline_zero_history", 0, "no_history_baseline")
    assert res["predicted_result"] == 0.0
    assert res["expected_views"] is None


def test_02_one_historical_post(adapter):
    res = adapter.predict(_make_posts(1), PRED_DATE, "Technology", "Test")
    _check_contract(res, "F3_compact_ridge_EB_PI", 1, "high_uncertainty_cold_start")


def test_03_three_historical_posts(adapter):
    res = adapter.predict(_make_posts(3), PRED_DATE, "Gaming", "Test")
    _check_contract(res, "F3_compact_ridge_EB_PI", 3, "high_uncertainty_cold_start")


def test_04_five_historical_posts(adapter):
    res = adapter.predict(_make_posts(5), PRED_DATE, "Fitness", "Test")
    _check_contract(res, "F3_compact_ridge_EB_PI", 5, "high_uncertainty_cold_start")


def test_05_six_historical_posts(adapter):
    res = adapter.predict(_make_posts(6), PRED_DATE, "Technology", "Test")
    _check_contract(res, "F2_v2_shrunk_0p5_EB_PI", 6, "moderate_cold_start")


def test_06_nine_historical_posts(adapter):
    res = adapter.predict(_make_posts(9), PRED_DATE, "Technology", "Test")
    _check_contract(res, "F2_v2_shrunk_0p5_EB_PI", 9, "moderate_cold_start")


def test_07_ten_historical_posts(adapter):
    res = adapter.predict(_make_posts(10), PRED_DATE, "Technology", "Test")
    _check_contract(res, "frozen_v2_full_history", 10, "full_history")
    assert res["expected_views"] is not None and res["expected_views"] >= 0


def test_08_shorts_creator_duration_handling(adapter):
    # Shorts creator (45s history), NO campaign duration -> must resolve to 45s (NOT 300s!)
    res = adapter.predict(_make_posts(10, duration_seconds=45.0), PRED_DATE, "Entertainment", "Quick tip #shorts", duration_seconds=None)
    _check_contract(res, "frozen_v2_full_history", 10, "full_history")
    assert res["duration_source"] == "creator_historical_median"
    assert res["duration_seconds_used"] == 45.0
    # With explicit campaign duration (30s) -> campaign_requested wins!
    res_camp = adapter.predict(_make_posts(10, duration_seconds=45.0), PRED_DATE, "Entertainment", "Short ad", duration_seconds=30.0)
    assert res_camp["duration_source"] == "campaign_requested"
    assert res_camp["duration_seconds_used"] == 30.0


def test_09_long_form_creator_duration_handling(adapter):
    res = adapter.predict(_make_posts(10, duration_seconds=900.0), PRED_DATE, "Education", "Deep dive guide", duration_seconds=None)
    _check_contract(res, "frozen_v2_full_history", 10, "full_history")
    assert res["duration_source"] == "creator_historical_median"
    assert res["duration_seconds_used"] == 900.0


def test_10_missing_historical_data(adapter):
    posts = _make_posts(3, duration_seconds=None)
    for p in posts:
        p["likes"] = None
        p["comments"] = None
        p["description"] = None
    res = adapter.predict(posts, PRED_DATE, "Food", "No desc video", duration_seconds=None)
    _check_contract(res, "F3_compact_ridge_EB_PI", 3, "high_uncertainty_cold_start")
    assert res["duration_source"] == "unavailable"
    assert res["duration_seconds_used"] is None


def test_11_missing_campaign_duration_priority():
    elig = pd.DataFrame({"duration_sec_num": [120.0, 180.0, 240.0]})
    d, src = resolve_target_duration(None, elig)
    assert d == 180.0 and src == "creator_historical_median"
    d2, src2 = resolve_target_duration(None, pd.DataFrame())
    assert np.isnan(d2) and src2 == "unavailable"


def test_12_invalid_future_and_duplicate_posts_excluded(adapter):
    valid_3 = _make_posts(3)
    dirty = list(valid_3) + [
        # Duplicate video_id
        dict(valid_3[0]),
        # Future post (after prediction_date)
        {"video_id": "FUT1", "published_at": "2026-10-10T00:00:00Z", "views": 999999, "likes": 1000, "comments": 50, "duration_seconds": 600},
        # Immature post (<7 days prior)
        {"video_id": "IMM1", "published_at": "2026-09-28T00:00:00Z", "views": 888888, "likes": 1000, "comments": 50, "duration_seconds": 600},
        # Missing views
        {"video_id": "NOV1", "published_at": "2026-07-01T00:00:00Z", "views": None, "likes": 10, "comments": 1, "duration_seconds": 600},
        # Negative views
        {"video_id": "NEG1", "published_at": "2026-07-02T00:00:00Z", "views": -50, "likes": 10, "comments": 1, "duration_seconds": 600},
        # Bad date
        {"video_id": "BAD1", "published_at": "not-a-date", "views": 1000, "likes": 10, "comments": 1, "duration_seconds": 600},
    ]
    res = adapter.predict(dirty, PRED_DATE, "Technology", "Clean test")
    _check_contract(res, "F3_compact_ridge_EB_PI", 3, "high_uncertainty_cold_start")
    assert res["excluded_ineligible_posts_count"] == 6


def test_13_feature_flag_default_off(master_data):
    assert backend_config.INFLUENCER_INTEL_V2_ENABLED is False, "Feature flag MUST default OFF!"
    creators, videos = master_data
    planner_off = PlannerAgent(use_v2_router=False)
    assert type(planner_off.intel_agent).__name__ == "InfluencerIntelAgent"
    brief = {"brand": "Test", "goal": "Awareness", "topics": ["gaming", "technology"], "avoid": ["gambling"]}
    plan = planner_off.build_plan(brief, creators, videos, PRED_DATE, total_budget=1_000_000.0)
    assert plan["feasible"] is True
    assert len(plan["selected_creators"]) >= 4
    assert all(c["model_used"] == "influencer_intel_v1" for c in plan["selected_creators"])


def test_14_feature_flag_on_routes_through_v2_adapter(master_data):
    creators, videos = master_data
    planner_on = PlannerAgent(use_v2_router=True)
    assert type(planner_on.intel_agent).__name__ == "InfluencerIntelV2RouterAgent"
    tk = PlannerToolkit(creators_df=creators, videos_df=videos, planner=planner_on)
    validated = {
        "campaign_name": "Gaming Headset Launch",
        "campaign_objective": "Awareness",
        "domain": "Gaming",
        "topics": ["gaming", "technology"],
        "budget": 1_000_000.0,
        "currency": "INR",
        "avoid": ["gambling"],
        "additional_requirements": {"target_duration_seconds": 600.0},
    }
    plan = tk.generate_campaign_plan(validated, prediction_date=PRED_DATE)
    assert plan["feasible"] is True
    assert plan["total_expenditure"] <= plan["total_budget"] + 1e-6
    assert len(plan["selected_creators"]) >= 4
    assert plan["summary_metrics"]["route_counts"].get("frozen_v2_full_history", 0) >= 4
    for c in plan["selected_creators"]:
        assert c["model_used"] in {"frozen_v2_full_history", "F2_v2_shrunk_0p5_EB_PI", "F3_compact_ridge_EB_PI"}
        assert c["eligible_previous_post_count"] >= 10
        assert "history_disclosure" in c
        assert c["duration_source"] == "campaign_requested"


def test_15_frozen_v2_hash_and_forbidden_features_intact(adapter):
    actual_sha = hashlib.sha256(FROZEN_V2_PATH.read_bytes()).hexdigest()
    assert actual_sha == EXPECTED_V2_SHA256, f"Frozen v2 hash changed: {actual_sha}"
    assert_no_forbidden_features(adapter.router.feats_v2)
    assert_no_forbidden_features(adapter.router.f3_cols)


def test_16_planner_flag_on_missing_duration_labels_correctly(master_data):
    """Regression test: when campaign omits target_duration_seconds, Planner+v2 must NOT label creator_historical_median as campaign_requested."""
    creators, videos = master_data
    planner_on = PlannerAgent(use_v2_router=True)
    brief = {"brand": "NoDuration", "goal": "Awareness", "topics": ["gaming", "technology"], "avoid": ["gambling"]}
    plan = planner_on.build_plan(brief, creators, videos, PRED_DATE, total_budget=1_000_000.0)
    assert plan["feasible"] is True
    for c in plan["selected_creators"]:
        assert c["duration_source"] in {"creator_historical_median", "unavailable"}
        assert c["duration_source"] != "campaign_requested"


def test_17_planner_flag_on_synthetic_shorts_longform_and_unavailable():
    """Verify exact numeric duration + source label through PlannerAgent(use_v2_router=True)."""
    creators = pd.DataFrame([
        {"channel_id": "SH1", "creator_name": "ShortsCreator", "domain": "Gaming", "subscribers": 50000},
        {"channel_id": "LF1", "creator_name": "LongCreator", "domain": "Gaming", "subscribers": 50000},
        {"channel_id": "ND1", "creator_name": "NoDurCreator", "domain": "Gaming", "subscribers": 50000},
        {"channel_id": "LF2", "creator_name": "LongCreator2", "domain": "Gaming", "subscribers": 50000},
    ])
    rows = []
    base = pd.Timestamp("2026-06-01", tz="UTC")
    for cid, dur in [("SH1", 45.0), ("LF1", 900.0), ("ND1", np.nan), ("LF2", 720.0)]:
        for i in range(15):
            # Ensure >= 3 posts in prev 28 days and >= 10 posts >= 7 days prior
            d = base + pd.Timedelta(days=i * 8)
            rows.append({
                "video_id": f"{cid}_{i}",
                "channel_id": cid,
                "domain": "Gaming",
                "title": f"gaming review {i}",
                "title_clean": f"gaming review {i}",
                "description": "gaming headset review",
                "description_clean": "gaming headset review",
                "published_at": d.isoformat(),
                "views": 10000 + (i % 3) * 1500,
                "likes": 500,
                "comments": 40,
                "duration_seconds": dur,
            })
    videos = pd.DataFrame(rows)

    planner_on = PlannerAgent(use_v2_router=True)
    # Track exact calls passed to adapter
    seen = {}
    orig_predict = planner_on.intel_agent.predict

    def spy_predict(*args, **kwargs):
        res = orig_predict(*args, **kwargs)
        hist = kwargs.get("creator_history") or args[0]
        cid = hist[0]["channel_id"]
        seen[cid] = (res["duration_seconds_used"], res["duration_source"])
        return res

    planner_on.intel_agent.predict = spy_predict

    # A. No campaign duration
    brief_no_dur = {"brand": "Test", "goal": "Awareness", "topics": ["gaming"], "avoid": []}
    plan_a = planner_on.build_plan(brief_no_dur, creators, videos, PRED_DATE, total_budget=1_000_000.0)
    assert plan_a["feasible"] is True
    assert seen["SH1"] == (45.0, "creator_historical_median")
    assert seen["LF1"] == (900.0, "creator_historical_median")
    assert seen["ND1"] == (None, "unavailable")
    assert seen["LF2"] == (720.0, "creator_historical_median")
    by_name = {c["creator_name"]: c for c in plan_a["selected_creators"]}
    assert by_name["ShortsCreator"]["duration_source"] == "creator_historical_median"
    assert by_name["LongCreator"]["duration_source"] == "creator_historical_median"
    assert by_name["NoDurCreator"]["duration_source"] == "unavailable"

    # B. Explicit campaign duration (30s) overrides all
    seen.clear()
    brief_dur = {"brand": "Test", "goal": "Awareness", "topics": ["gaming"], "avoid": [], "target_duration_seconds": 30.0}
    plan_b = planner_on.build_plan(brief_dur, creators, videos, PRED_DATE, total_budget=1_000_000.0)
    assert plan_b["feasible"] is True
    for cid in ["SH1", "LF1", "ND1", "LF2"]:
        assert seen[cid] == (30.0, "campaign_requested")
    assert all(c["duration_source"] == "campaign_requested" for c in plan_b["selected_creators"])


def test_18_planner_flag_off_preserves_v1_duration_source(master_data):
    creators, videos = master_data
    planner_off = PlannerAgent(use_v2_router=False)
    brief = {"brand": "Test", "goal": "Awareness", "topics": ["gaming", "technology"], "avoid": ["gambling"]}
    plan = planner_off.build_plan(brief, creators, videos, PRED_DATE, total_budget=1_000_000.0)
    assert plan["feasible"] is True
    assert all(c["model_used"] == "influencer_intel_v1" for c in plan["selected_creators"])
    assert all(c["duration_source"] == "creator_historical_median" for c in plan["selected_creators"])
