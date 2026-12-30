"""P2-C: Isolated Trend Scout Active-Creator-Normalized Multi-Bucket Experiment.

Strictly tuning-only (2026-08-06 to 2026-09-03). Zero final_test access.
Does NOT modify production Trend Scout code, frozen_topics.csv, or model_config.json.
"""

import json
import sys
from pathlib import Path
import numpy as np
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent.parent
MODEL_DIR = BASE_DIR / "models" / "trend_scout"
PROC_DIR = BASE_DIR / "data" / "processed"
OUT_JSON = BASE_DIR / "reports" / "p2" / "p2c_normalized_buckets_results.json"

sys.path.insert(0, str(Path(__file__).resolve().parent))
from topic_mapper import load_frozen_topics, build_topic_hit_matrix

FINAL_TEST_START = pd.Timestamp("2026-10-01T00:00:00Z")
TUNING_DATES = [
    "2026-08-06",
    "2026-08-13",
    "2026-08-20",
    "2026-08-27",
    "2026-09-03",
]
MIN_PREV_8W = 10


def bucket_coverage_analysis(videos: pd.DataFrame, ref_date_str: str, n_buckets: int = 12) -> list[dict]:
    ref_dt = pd.to_datetime(ref_date_str, utc=True)
    pub = videos["published_dt"]
    rows = []
    for i in range(n_buckets):
        lo = ref_dt - pd.Timedelta(weeks=4 * (i + 1))
        hi = ref_dt - pd.Timedelta(weeks=4 * i)
        sub = videos[(pub >= lo) & (pub < hi)]
        rows.append({
            "bucket": f"w-{4 * (i + 1)}..w-{4 * i}",
            "posts": int(len(sub)),
            "active_creators": int(sub["channel_id"].nunique()),
        })
    return rows


def forecast_topic(
    hits: np.ndarray,
    pub: pd.Series,
    bucket_masks: list[np.ndarray],
    bucket_posts: list[int],
    bucket_active: list[int],
    pred_dt: pd.Timestamp,
    method: str,
    n_buckets: int,
    alpha: float,
    norm: str,
) -> float:
    # bucket_masks[0] is most recent (w-4..w-0); reverse for chronological oldest -> newest
    c_p4 = int((hits & bucket_masks[0]).sum())

    if method == "FlatBaseline_1.0":
        return 1.0

    if method == "HistoricalAverage":
        hist_mask = hits & (pub < pred_dt)
        earliest = pub[hist_mask].min()
        span_weeks = max(4.0, (pred_dt - earliest).total_seconds() / (86400.0 * 7.0))
        hist_4w_avg = float(hist_mask.sum()) / (span_weeks / 4.0)
        return (hist_4w_avg + 5.0) / (c_p4 + 5.0)

    if method == "ExpSmoothing_prod_raw":
        # Exact current production 3-bucket un-normalized ExpSmoothing(alpha=0.4)
        c0 = int((hits & bucket_masks[0]).sum())
        c1 = int((hits & bucket_masks[1]).sum())
        c2 = int((hits & bucket_masks[2]).sum())
        level = float(c2)
        level = alpha * c1 + (1.0 - alpha) * level
        level = alpha * c0 + (1.0 - alpha) * level
        return (level + 5.0) / (c_p4 + 5.0)

    # Normalized multi-bucket ExpSmoothing (chronological oldest -> newest)
    active_ref = max(1, bucket_active[0])
    posts_ref = max(1, bucket_posts[0])
    series_vals = []
    for i in range(n_buckets - 1, -1, -1):
        # Do NOT treat zero-coverage buckets as zero activity
        if bucket_active[i] == 0 or bucket_posts[i] == 0:
            continue
        ci = float((hits & bucket_masks[i]).sum())
        if norm == "raw_count_ratio":
            series_vals.append(ci * (active_ref / float(bucket_active[i])))
        elif norm == "share_of_posts":
            series_vals.append(ci / float(bucket_posts[i]))
        else:
            raise ValueError(norm)

    if not series_vals:
        return 1.0

    level = float(series_vals[0])
    for val in series_vals[1:]:
        level = alpha * float(val) + (1.0 - alpha) * level

    expected_next = level if norm == "raw_count_ratio" else (level * float(posts_ref))
    return (expected_next + 5.0) / (c_p4 + 5.0)


def evaluate_candidate(
    label: str,
    method: str,
    n_buckets: int,
    alpha: float,
    norm: str,
    videos: pd.DataFrame,
    topics_df: pd.DataFrame,
    topic_hits: dict,
    exclude_noise: bool,
) -> dict:
    pub = videos["published_dt"]
    hits_list = []
    maes = []
    spearmans = []
    rising_pcts = []
    neutral_pcts = []
    declining_pcts = []
    valid_counts = []
    excluded_counts = []

    for d_str in TUNING_DATES:
        pred_dt = pd.to_datetime(d_str, utc=True)
        bucket_masks = [
            ((pub >= pred_dt - pd.Timedelta(weeks=4 * (i + 1))) & (pub < pred_dt - pd.Timedelta(weeks=4 * i))).values
            for i in range(12)
        ]
        bucket_posts = [int(m.sum()) for m in bucket_masks]
        bucket_active = [int(videos.loc[m, "channel_id"].nunique()) for m in bucket_masks]

        rows = []
        excl = 0
        for _, trow in topics_df.iterrows():
            if exclude_noise and trow["topic_type"] == "historical_term":
                excl += 1
                continue
            tid = trow["topic_id"]
            h = topic_hits[tid].values
            c_p4 = int((h & bucket_masks[0]).sum())
            c_p4_8 = int((h & bucket_masks[1]).sum())
            if (c_p4 + c_p4_8) < MIN_PREV_8W:
                excl += 1
                continue

            c_n4 = int((h & (pub >= pred_dt).values & (pub < pred_dt + pd.Timedelta(weeks=4)).values).sum())
            actual_growth = (c_n4 + 5.0) / (c_p4 + 5.0)
            pred_growth = forecast_topic(h, pub, bucket_masks, bucket_posts, bucket_active, pred_dt, method, n_buckets, alpha, norm)
            rows.append({"topic_id": tid, "actual_growth": actual_growth, "pred_growth": pred_growth})

        df = pd.DataFrame(rows)
        valid_counts.append(len(df))
        excluded_counts.append(excl)
        actual_top10 = set(df.nlargest(10, "actual_growth")["topic_id"])
        pred_top10 = set(df.nlargest(10, "pred_growth")["topic_id"])
        h10 = len(actual_top10 & pred_top10)
        mae = float(np.mean(np.abs(df["actual_growth"] - df["pred_growth"])))
        sp = float(df["actual_growth"].corr(df["pred_growth"], method="spearman")) if df["pred_growth"].nunique() > 1 else 0.0

        n_tot = len(df)
        rising_pcts.append(100.0 * float((df["pred_growth"] > 1.02).sum()) / n_tot)
        neutral_pcts.append(100.0 * float(((df["pred_growth"] >= 0.98) & (df["pred_growth"] <= 1.02)).sum()) / n_tot)
        declining_pcts.append(100.0 * float((df["pred_growth"] < 0.98).sum()) / n_tot)
        hits_list.append(h10)
        maes.append(mae)
        spearmans.append(sp)

    avg_h10 = float(np.mean(hits_list))
    avg_mae = float(np.mean(maes))
    avg_sp = float(np.mean(spearmans))
    meets_targets = (avg_h10 >= 5.0) and (avg_mae <= 0.39) and (avg_sp >= 0.30)

    return {
        "candidate": label,
        "exclude_noise": exclude_noise,
        "n_buckets": n_buckets,
        "alpha": alpha,
        "norm": norm,
        "avg_hits_at_10": round(avg_h10, 3),
        "precision_at_10": round(avg_h10 / 10.0, 3),
        "hits_std": round(float(np.std(hits_list)), 3),
        "hits_per_date": hits_list,
        "avg_mae": round(avg_mae, 4),
        "avg_spearman": round(avg_sp, 4),
        "avg_rising_pct": round(float(np.mean(rising_pcts)), 1),
        "avg_neutral_pct": round(float(np.mean(neutral_pcts)), 1),
        "avg_declining_pct": round(float(np.mean(declining_pcts)), 1),
        "valid_topics_per_date": valid_counts,
        "excluded_topics_per_date": excluded_counts,
        "meets_all_targets": bool(meets_targets),
    }


def causality_check(videos: pd.DataFrame, topics_df: pd.DataFrame, topic_hits: dict) -> bool:
    """Verify forecasts at 2026-08-20 use strictly historical rows (< pred_dt)."""
    pred_dt = pd.to_datetime("2026-08-20", utc=True)
    v_past = videos[videos["published_dt"] < pred_dt].copy()
    th_past = build_topic_hit_matrix(v_past, topics_df)
    pub_full = videos["published_dt"]
    pub_past = v_past["published_dt"]

    bm_full = [((pub_full >= pred_dt - pd.Timedelta(weeks=4 * (i + 1))) & (pub_full < pred_dt - pd.Timedelta(weeks=4 * i))).values for i in range(12)]
    bm_past = [((pub_past >= pred_dt - pd.Timedelta(weeks=4 * (i + 1))) & (pub_past < pred_dt - pd.Timedelta(weeks=4 * i))).values for i in range(12)]
    bp_full = [int(m.sum()) for m in bm_full]
    bp_past = [int(m.sum()) for m in bm_past]
    ba_full = [int(videos.loc[m, "channel_id"].nunique()) for m in bm_full]
    ba_past = [int(v_past.loc[m, "channel_id"].nunique()) for m in bm_past]

    tid = topics_df.iloc[0]["topic_id"]
    p1 = forecast_topic(topic_hits[tid].values, pub_full, bm_full, bp_full, ba_full, pred_dt, "ExpSmoothing_norm", 12, 0.4, "share_of_posts")
    p2 = forecast_topic(th_past[tid].values, pub_past, bm_past, bp_past, ba_past, pred_dt, "ExpSmoothing_norm", 12, 0.4, "share_of_posts")
    return abs(p1 - p2) < 1e-12


def main():
    videos = pd.read_csv(PROC_DIR / "processed_videos.csv")
    videos["published_dt"] = pd.to_datetime(videos["published_at"], utc=True, errors="coerce")
    # STRICT: drop all final_test rows immediately
    videos = videos[videos["published_dt"] < FINAL_TEST_START].copy().reset_index(drop=True)
    topics_df = load_frozen_topics(MODEL_DIR / "frozen_topics.csv")
    topic_hits = build_topic_hit_matrix(videos, topics_df)

    cov = bucket_coverage_analysis(videos, "2026-09-03", 12)
    print("=== 12-BUCKET COVERAGE BEFORE 2026-09-03 (NO FINAL_TEST) ===")
    for row in cov:
        print(f"  {row['bucket']:12s} | posts={row['posts']:3d} | active_creators={row['active_creators']:3d}")

    causal_ok = causality_check(videos, topics_df, topic_hits)
    print(f"\nCAUSALITY_CHECK_STRICT_LT_PRED_DT={causal_ok}")

    specs = [
        ("prod_ExpSmooth_3b_a0.40_raw", "ExpSmoothing_prod_raw", 3, 0.40, "none"),
        ("HistoricalAverage", "HistoricalAverage", 0, 0.0, "none"),
        ("FlatBaseline_1.0", "FlatBaseline_1.0", 0, 0.0, "none"),
    ]
    for nb in [6, 12]:
        for alpha in [0.25, 0.40, 0.55]:
            for norm in ["raw_count_ratio", "share_of_posts"]:
                specs.append((f"ExpSmooth_{nb}b_a{alpha:.2f}_{norm}", "ExpSmoothing_norm", nb, alpha, norm))

    all_topics_res = []
    non_noise_res = []
    for excl, store, title in [
        (True, non_noise_res, "NON-NOISE TOPICS (domain + keyword_group, matches PlannerAgent)"),
        (False, all_topics_res, "ALL 65 FROZEN TOPICS"),
    ]:
        print(f"\n=== {title} ===")
        print(f"{'Candidate':<36s} {'H@10':>5s} {'Std':>5s} {'MAE':>6s} {'rho':>6s} {'Rise%':>6s} {'Neut%':>6s} {'Decl%':>6s} {'Tgt':>5s}")
        for label, method, nb, alpha, norm in specs:
            r = evaluate_candidate(label, method, nb, alpha, norm, videos, topics_df, topic_hits, excl)
            store.append(r)
            print(
                f"{label:<36s} {r['avg_hits_at_10']:5.2f} {r['hits_std']:5.2f} {r['avg_mae']:6.4f} {r['avg_spearman']:+6.3f} "
                f"{r['avg_rising_pct']:5.1f}% {r['avg_neutral_pct']:5.1f}% {r['avg_declining_pct']:5.1f}% {str(r['meets_all_targets']):>5s}"
            )

    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump({
            "split": "tuning_only",
            "final_test_accessed": False,
            "tuning_dates": TUNING_DATES,
            "causality_check_passed": causal_ok,
            "bucket_coverage_2026_09_03": cov,
            "non_noise_results": non_noise_res,
            "all_65_topics_results": all_topics_res,
        }, f, indent=2)
    print(f"\nSaved: {OUT_JSON}")


if __name__ == "__main__":
    main()
