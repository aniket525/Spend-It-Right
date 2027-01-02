"""Focused quality verification for Project Phoenix Unseen Creator Discovery refinements.

Tests:
  1. Bayesian-smoothed engagement rate across 1, 10, 100, 1,000, and 100,000 subscribers.
  2. All 8 required creator eligibility & ranking scenarios:
     - 7 subs / 17% ER
     - 1,000 subs / 12% ER
     - 4,000 subs / 5% ER
     - 50,000 subs / 4% ER
     - 1M subs irrelevant
     - missing ER (None, NOT 0)
     - insufficient recent videos (<3)
     - suspicious ER (>25%)
  3. Minimum subscriber eligibility (default 4,000): discoverable, flagged, excluded from
     standard budget plan by default, included when overridden (allow_below_min=True / min_subscribers=0).
  4. Inactive publishing (>90d) flagging.
  5. Before-and-after ranking comparison using real creators from reports/discovery_e2e_5scenarios.json.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(BASE_DIR))

from scripts.discovery.discovery_engine import UnseenCreatorDiscoveryEngine
from scripts.discovery.providers import InternalDatasetProvider
from scripts.discovery.ranker import score_and_rank_creators
from scripts.discovery.validator_and_predictor import (
    DEFAULT_MIN_SUBSCRIBERS,
    compute_bayesian_smoothed_engagement,
    validate_and_predict_creator,
)


def _now_iso(days_ago: int = 5) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days_ago)).isoformat()


def _make_creator(
    cid: str,
    name: str,
    subs: int | None,
    er_pct: float | None,
    avg_views: float | None = None,
    recent_posts_count: int | None = 10,
    domain: str = "Technology",
    desc: str = "Indian smartphone and AI gadget reviewer",
    titles: list[str] | None = None,
    days_ago: int = 5,
) -> dict:
    return {
        "channel_id": cid,
        "identity_key": f"yt:{cid}",
        "creator_name": name,
        "platform": "YouTube",
        "domain": domain,
        "channel_description": desc,
        "recent_titles": titles if titles is not None else ["Best AI smartphone review India 2027"],
        "subscribers": subs,
        "avg_views": avg_views,
        "median_views": avg_views,
        "engagement_rate_pct": er_pct,
        "recent_posts_count": recent_posts_count,
        "last_published_at": _now_iso(days_ago),
        "classification": "unseen",
        "profile_url": f"https://www.youtube.com/channel/{cid}",
    }


def main() -> int:
    passed = 0
    total = 0

    def check(name: str, cond: bool, detail: str = "") -> None:
        nonlocal passed, total
        total += 1
        status = "PASS" if cond else "FAIL"
        print(f"[{status}] {name}" + (f" :: {detail}" if detail else ""))
        if cond:
            passed += 1

    print("=" * 72)
    print("1. BAYESIAN SMOOTHING BY SUBSCRIBER COUNT (raw ER = 17.0%, 10 posts)")
    print("=" * 72)
    smoothed_by_subs: dict[int, float] = {}
    for subs, views in [(1, 15), (10, 50), (100, 300), (1_000, 2_000), (100_000, 25_000)]:
        sm = compute_bayesian_smoothed_engagement(
            raw_er_pct=17.0,
            subscribers=subs,
            avg_views=views,
            recent_posts_count=10,
            platform="YouTube",
            min_audience_ref=DEFAULT_MIN_SUBSCRIBERS,
        )
        assert sm is not None
        smoothed_by_subs[subs] = sm
        print(f"  subs={subs:>7,}  avg_views={views:>6,}  raw_er=17.000%  ->  smoothed_er={sm:.3f}%")

    check(
        "bayesian_monotonically_trusts_larger_samples",
        smoothed_by_subs[1] < smoothed_by_subs[10] < smoothed_by_subs[100] < smoothed_by_subs[1_000] < smoothed_by_subs[100_000],
        f"values={smoothed_by_subs}",
    )
    check(
        "tiny_1sub_heavily_pulled_to_prior",
        abs(smoothed_by_subs[1] - 3.0) < 0.05,
        f"smoothed(1 sub)={smoothed_by_subs[1]} (prior=3.0)",
    )
    check(
        "missing_er_returns_none_not_zero",
        compute_bayesian_smoothed_engagement(None, 50_000, 10_000, 10) is None,
        "returned None",
    )

    print("\n" + "=" * 72)
    print("2. EIGHT REQUIRED SCENARIOS (CAMPAIGN: AI Smartphone Launch, India)")
    print("=" * 72)
    campaign = {
        "campaign_name": "AI Smartphone Launch 2027",
        "domain": "Technology",
        "subdomain": "Smartphones",
        "topics": ["smartphones", "ai", "smartphone"],
        "target_location": "India",
    }

    raw_scenarios = [
        _make_creator("UC_S1", "Micro 7 subs / 17% ER", 7, 17.0, avg_views=15, recent_posts_count=10),
        _make_creator("UC_S2", "Small 1k subs / 12% ER", 1_000, 12.0, avg_views=450, recent_posts_count=10),
        _make_creator("UC_S3", "Boundary 4k subs / 5% ER", 4_000, 5.0, avg_views=1_500, recent_posts_count=10),
        _make_creator("UC_S4", "Mid 50k subs / 4% ER", 50_000, 4.0, avg_views=18_000, recent_posts_count=10),
        _make_creator(
            "UC_S5",
            "Irrelevant 1M subs (Cooking)",
            1_000_000,
            6.0,
            avg_views=250_000,
            recent_posts_count=10,
            domain="Food",
            desc="Street food recipes and home cooking vlogs",
            titles=["Quick paneer tikka recipe"],
        ),
        _make_creator("UC_S6", "Missing ER (50k subs)", 50_000, None, avg_views=15_000, recent_posts_count=10),
        _make_creator("UC_S7", "Insufficient Recent Videos (2 posts)", 25_000, 5.0, avg_views=8_000, recent_posts_count=2),
        _make_creator("UC_S8", "Suspicious ER (50k subs / 42% ER)", 50_000, 42.0, avg_views=20_000, recent_posts_count=10),
        _make_creator("UC_S9", "Inactive Creator (120d ago)", 30_000, 4.5, avg_views=9_000, recent_posts_count=6, days_ago=120),
    ]

    evaluated = [validate_and_predict_creator(c, campaign, min_subscribers=4000) for c in raw_scenarios]
    ranked = score_and_rank_creators(evaluated, min_relevance=0.0)
    by_id = {r["channel_id"]: r for r in ranked}

    for i, r in enumerate(ranked, 1):
        print(
            f"  #{i} {r['creator_name']:<38} rank={r['unified_rank_score']:>6.2f}  "
            f"subs={str(r['subscribers']):>9}  raw_er={str(r['engagement_rate_pct']):>6}  "
            f"smooth_er={str(r['smoothed_engagement_rate_pct']):>6}  "
            f"elig={str(r['eligible_for_recommendations']):<5}  conf={r['prediction_confidence']:<17}  "
            f"flags={r['flags']}"
        )

    check("s1_7subs_flagged_below_min", "below_minimum_audience_threshold" in by_id["UC_S1"]["flags"] and by_id["UC_S1"]["eligible_for_recommendations"] is False)
    check("s2_1ksubs_flagged_below_min", "below_minimum_audience_threshold" in by_id["UC_S2"]["flags"] and by_id["UC_S2"]["eligible_for_recommendations"] is False)
    check("s3_4ksubs_eligible_at_boundary", by_id["UC_S3"]["below_minimum_audience_threshold"] is False and by_id["UC_S3"]["eligible_for_recommendations"] is True)
    check("s4_50k_beats_7subs_and_1ksubs", by_id["UC_S4"]["unified_rank_score"] > by_id["UC_S3"]["unified_rank_score"] > by_id["UC_S2"]["unified_rank_score"] > by_id["UC_S1"]["unified_rank_score"])
    check("s5_1m_irrelevant_blocked_by_gate", by_id["UC_S5"]["unified_rank_score"] < 20.0 and by_id["UC_S5"]["unified_rank_score"] < by_id["UC_S1"]["unified_rank_score"], f"1M irrelevant={by_id['UC_S5']['unified_rank_score']}")
    check("s6_missing_er_preserved_as_none", by_id["UC_S6"]["engagement_rate_pct"] is None and by_id["UC_S6"]["smoothed_engagement_rate_pct"] is None and "engagement_rate_pct" in by_id["UC_S6"]["data_breakdown"]["missing_information"])
    check("s7_insufficient_recent_videos_flagged", "insufficient_recent_videos" in by_id["UC_S7"]["flags"] and by_id["UC_S7"]["prediction_confidence"] == "insufficient_data" and by_id["UC_S7"]["predicted_views"] is None)
    check("s8_suspicious_er_flagged_and_demoted", by_id["UC_S8"]["validation_status"] == "suspicious" and by_id["UC_S8"]["eligible_for_recommendations"] is False and by_id["UC_S8"]["unified_rank_score"] < by_id["UC_S4"]["unified_rank_score"] * 0.5)
    check("s9_inactive_over_90d_flagged", any(f.startswith("inactive_recent_publishing") for f in by_id["UC_S9"]["flags"]))

    print("\n" + "=" * 72)
    print("3. MINIMUM SUBSCRIBER DEFAULT EXCLUSION & OVERRIDE IN BUDGET PLAN")
    print("=" * 72)
    import pandas as pd

    internal = InternalDatasetProvider(creators_df=pd.DataFrame(), videos_df=pd.DataFrame())
    engine = UnseenCreatorDiscoveryEngine(internal_provider=internal)
    plan_default = engine.build_budget_aware_plan(
        [by_id["UC_S1"], by_id["UC_S2"], by_id["UC_S3"], by_id["UC_S4"]],
        budget_inr=500_000,
        min_creators=2,
        target_posts=4,
        allow_below_min=False,
    )
    sel_default_ids = {c["channel_id"] for c in plan_default["selected_creators"]}
    check("default_plan_excludes_below_4k", "UC_S1" not in sel_default_ids and "UC_S2" not in sel_default_ids and {"UC_S3", "UC_S4"}.issubset(sel_default_ids), f"selected={sel_default_ids}")

    plan_override = engine.build_budget_aware_plan(
        [by_id["UC_S1"], by_id["UC_S2"]],
        budget_inr=500_000,
        min_creators=2,
        target_posts=2,
        allow_below_min=True,
    )
    sel_override_ids = {c["channel_id"] for c in plan_override["selected_creators"]}
    check("override_plan_allows_below_4k", sel_override_ids == {"UC_S1", "UC_S2"}, f"selected={sel_override_ids}")

    print("\n" + "=" * 72)
    print("4. BEFORE-AND-AFTER COMPARISON (REAL CREATORS FROM discovery_e2e_5scenarios.json)")
    print("=" * 72)
    report_path = BASE_DIR / "reports" / "discovery_e2e_5scenarios.json"
    if report_path.exists():
        data = json.loads(report_path.read_text(encoding="utf-8"))
        for sc_key, sc_info in data.get("scenarios", {}).items():
            samples = sc_info.get("sample_unseen", [])
            if not samples:
                continue
            dom_map = {
                "A_AI_Smartphone_Launch": ("Technology", ["smartphones", "ai", "smartphone"]),
                "B_Underwater_Photography": ("Travel", ["underwater", "photography"]),
                "C_Organic_Skincare": ("Beauty", ["organic", "skincare"]),
                "D_Vegan_Protein": ("Fitness", ["vegan", "protein"]),
                "E_EV_Charging": ("Technology", ["ev", "charging"]),
            }
            sc_dom, sc_topics = dom_map.get(sc_key, ("Technology", []))
            sc_camp = {"domain": sc_dom, "topics": sc_topics}
            re_eval = []
            for s in samples:
                c = _make_creator(
                    cid=s["channel_id"],
                    name=s["name"],
                    subs=s["subs"],
                    er_pct=s["er_pct"],
                    avg_views=s["avg_views"],
                    recent_posts_count=2 if s.get("conf") == "insufficient_data" else (4 if s.get("conf") == "low" else 10),
                    domain=sc_dom,
                    desc=f"{sc_dom} {' '.join(sc_topics)} creator",
                    titles=[f"{' '.join(sc_topics)} review India"],
                )
                ev = validate_and_predict_creator(c, sc_camp, min_subscribers=4000)
                ev["old_rank"] = s["rank"]
                re_eval.append(ev)
            re_ranked = score_and_rank_creators(re_eval, min_relevance=0.0)
            print(f"\n  Scenario: {sc_key}")
            print(f"  {'Creator':<28} {'Subs':>10} {'Raw ER':>7} {'Sm ER':>7} {'Before':>7} {'After':>7} {'Delta':>7} {'Flag'}")
            for r in re_ranked:
                delta = r["unified_rank_score"] - r["old_rank"]
                flag_str = "BELOW_MIN" if r["below_minimum_audience_threshold"] else "OK"
                print(
                    f"  {r['creator_name'][:27]:<28} {r['subscribers']:>10,} {r['engagement_rate_pct']:>6.2f}% "
                    f"{r['smoothed_engagement_rate_pct']:>6.2f}% {r['old_rank']:>7.2f} {r['unified_rank_score']:>7.2f} "
                    f"{delta:>+7.2f} {flag_str}"
                )

    print("\n" + "=" * 72)
    print(f"SUMMARY: {passed}/{total} checks passed")
    print("=" * 72)
    return 0 if passed == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
