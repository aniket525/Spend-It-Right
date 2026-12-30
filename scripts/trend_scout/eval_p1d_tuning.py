"""P1-D Tuning-Only Evaluation for Trend Scout Forecasting Quality.

Strictly uses the 5 tuning dates (2026-08-06 to 2026-09-03).
Does NOT touch final_test dates (2026-10-01 to 2026-10-29).
"""

import json
import sys
from pathlib import Path
import numpy as np
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent.parent
MODEL_DIR = BASE_DIR / "models" / "trend_scout"
PROC_DIR = BASE_DIR / "data" / "processed"
OUT_PATH = BASE_DIR / "reports" / "p1" / "p1d_tuning_comparison.json"

sys.path.insert(0, str(Path(__file__).resolve().parent))
from topic_mapper import load_frozen_topics, build_topic_hit_matrix

TUNING_DATES = [
    "2026-08-06",
    "2026-08-13",
    "2026-08-20",
    "2026-08-27",
    "2026-09-03",
]
MIN_PREV_8W = 10
ALPHA = 0.4


def compute_metrics_for_method(method_name, videos, topics_df, topic_hits, exclude_hist_terms=False):
    pub = videos["published_dt"]
    hits_list = []
    maes = []
    spearmans = []
    rising_counts = []
    total_counts = []
    per_date = {}

    for d_str in TUNING_DATES:
        pred_dt = pd.to_datetime(d_str, utc=True)
        rows = []
        for _, trow in topics_df.iterrows():
            if exclude_hist_terms and trow["topic_type"] == "historical_term":
                continue
            tid = trow["topic_id"]
            hits = topic_hits[tid]

            c_p4 = int((hits & (pub >= pred_dt - pd.Timedelta(weeks=4)) & (pub < pred_dt)).sum())
            c_p4_8 = int((hits & (pub >= pred_dt - pd.Timedelta(weeks=8)) & (pub < pred_dt - pd.Timedelta(weeks=4))).sum())
            c_p8_12 = int((hits & (pub >= pred_dt - pd.Timedelta(weeks=12)) & (pub < pred_dt - pd.Timedelta(weeks=8))).sum())
            c_p8 = c_p4 + c_p4_8

            if c_p8 < MIN_PREV_8W:
                continue

            c_n4 = int((hits & (pub >= pred_dt) & (pub < pred_dt + pd.Timedelta(weeks=4))).sum())
            actual_growth = (c_n4 + 5.0) / (c_p4 + 5.0)

            hist_mask = hits & (pub < pred_dt)
            earliest = pub[hist_mask].min()
            span_weeks = max(4.0, (pred_dt - earliest).total_seconds() / (86400.0 * 7.0))
            hist_4w_avg = float(hist_mask.sum()) / (span_weeks / 4.0)

            if method_name == "HistoricalAverage":
                pred_growth = (hist_4w_avg + 5.0) / (c_p4 + 5.0)
            elif method_name == "Recent12wNormalized":
                r12_avg = (c_p4 + c_p4_8 + c_p8_12) / 3.0
                pred_growth = (r12_avg + 5.0) / (c_p4 + 5.0)
            elif method_name == "ExpSmoothing_0.4":
                # Smooth oldest -> newest across last 3 4-week buckets
                s = float(c_p8_12)
                s = ALPHA * c_p4_8 + (1.0 - ALPHA) * s
                s = ALPHA * c_p4 + (1.0 - ALPHA) * s
                pred_growth = (s + 5.0) / (c_p4 + 5.0)
            elif method_name == "MovingAverage_0.65_0.35":
                ma_4w = 0.65 * c_p4 + 0.35 * (c_p8 / 2.0)
                pred_growth = (ma_4w + 5.0) / (c_p4 + 5.0)
            elif method_name == "LastMonthFastest":
                pred_growth = (c_p4 + 5.0) / (c_p4_8 + 5.0)
            elif method_name == "FlatBaseline_1.0":
                pred_growth = 1.0
            else:
                raise ValueError(method_name)

            rows.append({
                "topic_id": tid,
                "topic_name": trow["topic_name"],
                "actual_growth": actual_growth,
                "pred_growth": pred_growth,
            })

        df = pd.DataFrame(rows)
        actual_top10 = set(df.nlargest(10, "actual_growth")["topic_id"])
        pred_top10 = set(df.nlargest(10, "pred_growth")["topic_id"])
        h10 = len(actual_top10 & pred_top10)
        mae = float(np.mean(np.abs(df["actual_growth"] - df["pred_growth"])))
        sp = float(df["actual_growth"].corr(df["pred_growth"], method="spearman")) if df["pred_growth"].nunique() > 1 else 0.0
        n_rising = int((df["pred_growth"] > 1.0).sum())
        n_tot = len(df)

        hits_list.append(h10)
        maes.append(mae)
        spearmans.append(sp)
        rising_counts.append(n_rising)
        total_counts.append(n_tot)
        per_date[d_str] = {
            "hits_at_10": h10,
            "mae": round(mae, 4),
            "spearman": round(sp, 4),
            "rising": f"{n_rising}/{n_tot}",
        }

    return {
        "method": method_name,
        "exclude_hist_terms": exclude_hist_terms,
        "avg_hits_at_10": round(float(np.mean(hits_list)), 3),
        "hits_per_date": hits_list,
        "avg_mae": round(float(np.mean(maes)), 4),
        "avg_spearman": round(float(np.mean(spearmans)), 4),
        "rising_per_date": [f"{r}/{t}" for r, t in zip(rising_counts, total_counts)],
        "avg_rising_pct": round(100.0 * float(np.mean([r / t for r, t in zip(rising_counts, total_counts)])), 1),
        "per_date": per_date,
    }


def main():
    videos = pd.read_csv(PROC_DIR / "processed_videos.csv")
    videos["published_dt"] = pd.to_datetime(videos["published_at"], utc=True, errors="coerce")
    topics_df = load_frozen_topics(MODEL_DIR / "frozen_topics.csv")
    topic_hits = build_topic_hit_matrix(videos, topics_df)

    methods = [
        "HistoricalAverage",
        "ExpSmoothing_0.4",
        "Recent12wNormalized",
        "MovingAverage_0.65_0.35",
        "LastMonthFastest",
        "FlatBaseline_1.0",
    ]
    results = []
    print("=== P1-D TUNING COMPARISON (all 65 frozen topics) ===")
    for m in methods:
        res = compute_metrics_for_method(m, videos, topics_df, topic_hits, exclude_hist_terms=False)
        results.append(res)
        print(
            f"{m:25s} | hits@10={res['avg_hits_at_10']:.2f} {res['hits_per_date']} "
            f"| MAE={res['avg_mae']:.4f} | rho={res['avg_spearman']:+.3f} "
            f"| rising={res['avg_rising_pct']:4.1f}% {res['rising_per_date']}"
        )

    print("\n=== P1-D TUNING COMPARISON (excluding 15 boilerplate historical_term topics) ===")
    no_noise_results = []
    for m in ["HistoricalAverage", "ExpSmoothing_0.4", "Recent12wNormalized"]:
        res = compute_metrics_for_method(m, videos, topics_df, topic_hits, exclude_hist_terms=True)
        no_noise_results.append(res)
        print(
            f"{m:25s} | hits@10={res['avg_hits_at_10']:.2f} {res['hits_per_date']} "
            f"| MAE={res['avg_mae']:.4f} | rho={res['avg_spearman']:+.3f} "
            f"| rising={res['avg_rising_pct']:4.1f}% {res['rising_per_date']}"
        )

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(
            {
                "split": "tuning_only",
                "tuning_dates": TUNING_DATES,
                "final_test_accessed": False,
                "all_65_topics": results,
                "excluding_historical_term_noise": no_noise_results,
            },
            f,
            indent=2,
        )
    print(f"\nSaved: {OUT_PATH}")


if __name__ == "__main__":
    main()
