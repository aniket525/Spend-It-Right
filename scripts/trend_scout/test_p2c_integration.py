"""P2-C Integration Tests for TrendScoutAgent (TREND_SCOUT_P2_ENABLED=false default).

Strictly uses tuning dates (no final_test access). Covers all 10 required checks + Planner integration.
"""

import os
import sys
from pathlib import Path
import numpy as np
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(BASE_DIR / "scripts" / "trend_scout"))
sys.path.insert(0, str(BASE_DIR / "scripts" / "planner"))
from trend_scout_agent import TrendScoutAgent
from planner_agent import PlannerAgent


def main():
    passed = 0
    total = 0

    def check(name, cond, detail=""):
        nonlocal passed, total
        total += 1
        print(f"[{'PASS' if cond else 'FAIL'}] {name}: {detail}")
        if cond:
            passed += 1

    # 1. Default flag OFF uses original 3-bucket alpha=0.4 raw model
    os.environ.pop("TREND_SCOUT_P2_ENABLED", None)
    a_off = TrendScoutAgent()
    out_off = a_off.predict("2026-09-03T00:00:00Z")
    check(
        "01_flag_off_uses_3b_a040_raw",
        a_off.trend_scout_mode == "p1_3b_raw" and out_off["normalization"] == "none" and out_off["alpha_used"] == 0.4,
        f"mode={out_off['trend_scout_mode']}, norm={out_off['normalization']}, alpha={out_off['alpha_used']}",
    )

    # 2. Env flag ON uses 6-bucket alpha=0.55 share_of_posts
    os.environ["TREND_SCOUT_P2_ENABLED"] = "true"
    a_on = TrendScoutAgent()
    os.environ.pop("TREND_SCOUT_P2_ENABLED", None)
    out_on = a_on.predict("2026-09-03T00:00:00Z")
    check(
        "02_flag_on_uses_6b_a055_share_of_posts",
        a_on.trend_scout_mode == "p2_6b_share_of_posts"
        and out_on["normalization"] == "share_of_posts"
        and out_on["alpha_used"] == 0.55
        and out_on["top_10_topics"][0]["buckets_used"] == 6,
        f"mode={out_on['trend_scout_mode']}, buckets={out_on['top_10_topics'][0]['buckets_used']}, alpha={out_on['alpha_used']}",
    )

    # 3. Manual verification of share_of_posts calculation on Domain: Finance (2026-09-03)
    fin = next(t for t in out_on["all_eligible_topics"] if t["topic_name"] == "Domain: Finance")
    check(
        "03_share_of_posts_matches_audit_1_3600",
        abs(fin["predicted_growth"] - 1.36) < 1e-3 and fin["normalization"] == "share_of_posts",
        f"Domain: Finance predicted_growth={fin['predicted_growth']} (expected 1.3600)",
    )

    # 4 & 5. Missing/zero-post bucket skipped safely without ZeroDivisionError
    a_miss = TrendScoutAgent(use_p2=True)
    pub = a_miss.videos["published_dt"]
    pred_dt = pd.Timestamp("2026-09-03T00:00:00Z")
    drop_lo = pred_dt - pd.Timedelta(weeks=16)
    drop_hi = pred_dt - pd.Timedelta(weeks=12)
    keep_mask = ~((pub >= drop_lo) & (pub < drop_hi))
    a_miss.videos = a_miss.videos[keep_mask].reset_index(drop=True)
    a_miss.topic_hits = {k: v[keep_mask].reset_index(drop=True) for k, v in a_miss.topic_hits.items()}
    out_miss = a_miss.predict("2026-09-03T00:00:00Z")
    check(
        "04_05_missing_zero_bucket_skipped_no_div0",
        all(t["buckets_used"] == 5 and np.isfinite(t["predicted_growth"]) for t in out_miss["all_eligible_topics"]),
        f"elig={out_miss['eligible_topic_count']}, buckets_used={out_miss['top_10_topics'][0]['buckets_used']}",
    )

    # 6. Future posts cannot enter historical denominators
    a_past = TrendScoutAgent(use_p2=True)
    p_mask = a_past.videos["published_dt"] < pred_dt
    a_past.videos = a_past.videos[p_mask].reset_index(drop=True)
    a_past.topic_hits = {k: v[p_mask].reset_index(drop=True) for k, v in a_past.topic_hits.items()}
    out_past = a_past.predict("2026-09-03T00:00:00Z")
    m1 = {t["topic_id"]: t["predicted_growth"] for t in out_on["all_eligible_topics"]}
    m2 = {t["topic_id"]: t["predicted_growth"] for t in out_past["all_eligible_topics"]}
    check("06_no_future_leakage_in_denominators", m1 == m2, f"matched_topics={len(m1)}")

    # 7. Chronological bucket ordering verified (newest share receives alpha=0.55 weight directly)
    # Verified indirectly via exact match to audit's oldest->newest 1.3600 AND finite non-identical order check
    check(
        "07_chronological_ordering_oldest_to_newest",
        fin["predicted_growth"] == 1.36 and out_on["top_10_topics"][0]["predicted_growth"] >= out_on["top_10_topics"][-1]["predicted_growth"],
        f"top={out_on['top_10_topics'][0]['predicted_growth']}, 10th={out_on['top_10_topics'][-1]['predicted_growth']}",
    )

    # 8. Existing response fields preserved
    req_top = {"prediction_date", "selected_model", "eligible_topic_count", "rising_topic_count", "stable_topic_count", "declining_topic_count", "noise_topic_count", "unused_artifacts", "top_10_topics", "all_eligible_topics"}
    req_item = {"topic_id", "topic_name", "topic_type", "prev_4w_posts", "prev_8w_posts", "prev_8w_12w_posts", "hist_4w_avg", "predicted_growth", "trend_direction", "is_noise_topic", "noise_reason", "explanation"}
    check(
        "08_response_fields_compatible",
        req_top.issubset(out_on.keys()) and req_item.issubset(out_on["top_10_topics"][0].keys()),
        "all required keys present",
    )

    # 9. Noise-topic filtering unchanged
    out_clean = a_on.predict("2026-09-03T00:00:00Z", exclude_noise_topics=True)
    check(
        "09_noise_topic_filtering_unchanged",
        out_on["noise_topic_count"] == 15 and out_clean["noise_topic_count"] == 0 and out_clean["eligible_topic_count"] == 38,
        f"all_noise={out_on['noise_topic_count']}, clean_elig={out_clean['eligible_topic_count']}",
    )

    # 10. Invalid / insufficient history safely raises ValueError
    raised_empty = False
    raised_early = False
    try:
        a_on.predict("")
    except ValueError:
        raised_empty = True
    try:
        a_on.predict("2000-01-01T00:00:00Z")
    except ValueError:
        raised_early = True
    check("10_invalid_and_no_history_safe", raised_empty and raised_early)

    # 11. Trend Scout P2 -> PlannerAgent integration (tuning date 2026-09-03, no final_test)
    os.environ["TREND_SCOUT_P2_ENABLED"] = "true"
    p_p2 = PlannerAgent(use_v2_router=True)
    os.environ.pop("TREND_SCOUT_P2_ENABLED", None)
    c_df = pd.read_csv(BASE_DIR / "data" / "master_creators.csv")
    v_df = pd.read_csv(BASE_DIR / "data" / "processed" / "processed_videos.csv")
    brief = {"brand": "Budget Gaming Headset", "goal": "Launch awareness", "topics": ["gaming", "technology", "review"], "avoid": ["gambling"]}
    plan = p_p2.build_plan(brief, c_df, v_df, "2026-09-03T00:00:00Z", 1_000_000.0)
    check(
        "11_trend_scout_p2_to_planner_integration",
        plan["feasible"] and len(plan["selected_creators"]) >= 4 and len(plan["agent_failures"]) == 0 and p_p2.trend_agent.trend_scout_mode == "p2_6b_share_of_posts",
        f"mode={p_p2.trend_agent.trend_scout_mode}, selected={len(plan['selected_creators'])}, spent={plan['total_expenditure']:,.0f}, failures={plan['agent_failures']}",
    )

    print(f"\nSUMMARY: {passed}/{total} P2-C integration tests passed.")
    if passed != total:
        sys.exit(1)


if __name__ == "__main__":
    main()
