import json
import sys
from pathlib import Path
import joblib
import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import Pipeline

sys.path.insert(0, str(Path(__file__).resolve().parent))
from topic_mapper import load_frozen_topics, build_topic_hit_matrix

BASE_DIR = Path(__file__).resolve().parent.parent.parent
PROC_DIR = BASE_DIR / "data" / "processed"
COMP_DIR = BASE_DIR / "reports" / "compliance"
MODEL_DIR = BASE_DIR / "models" / "trend_scout"
REP_DIR = BASE_DIR / "reports" / "trend_scout"
MODEL_DIR.mkdir(parents=True, exist_ok=True)
REP_DIR.mkdir(parents=True, exist_ok=True)

with open(COMP_DIR / "reproducibility_config.json", "r", encoding="utf-8") as f:
    config = json.load(f)

tuning_start = pd.Timestamp(config["date_splits_utc"]["tuning_start_inclusive"])
final_test_start = pd.Timestamp(config["date_splits_utc"]["final_test_start_inclusive"])
forecast_dates = [pd.Timestamp(d) for d in config["forecast_and_plan_dates_utc"]]

# Tuning dates inside [2026-08-06, 2026-10-01) whose +4w outcome stays < 2026-10-01
tuning_dates = [tuning_start + pd.Timedelta(weeks=w) for w in range(5)]  # 2026-08-06 .. 2026-09-03

# Training rolling dates (< 2026-08-06) whose +4w outcome stays < 2026-08-06
train_dates = [tuning_start - pd.Timedelta(weeks=w) for w in range(4, 28, 2)]

topics_df = load_frozen_topics()
topics_df.to_csv(MODEL_DIR / "frozen_topics.csv", index=False)

videos = pd.read_csv(PROC_DIR / "processed_videos.csv")
videos["published_dt"] = pd.to_datetime(videos["published_at"], utc=True, errors="coerce")
topic_hits = build_topic_hit_matrix(videos, topics_df)


def get_window_counts(tid: str, d: pd.Timestamp) -> dict:
    """Compute strictly historical counts (< d) and separate ground-truth future 4w count."""
    hits = topic_hits[tid]
    pub = videos["published_dt"]

    c_prev_4w = int((hits & (pub >= d - pd.Timedelta(weeks=4)) & (pub < d)).sum())
    c_prev_4w_8w = int((hits & (pub >= d - pd.Timedelta(weeks=8)) & (pub < d - pd.Timedelta(weeks=4))).sum())
    c_prev_8w = c_prev_4w + c_prev_4w_8w
    c_prev_12w = int((hits & (pub >= d - pd.Timedelta(weeks=12)) & (pub < d)).sum())
    c_next_4w = int((hits & (pub >= d) & (pub < d + pd.Timedelta(weeks=4))).sum())

    # Weekly counts for the last 12 weeks strictly before d (oldest to newest)
    weekly = []
    for w in range(12, 0, -1):
        w_start = d - pd.Timedelta(weeks=w)
        w_end = d - pd.Timedelta(weeks=w - 1)
        weekly.append(int((hits & (pub >= w_start) & (pub < w_end)).sum()))

    # All-history 4-week average strictly before d
    hist_mask = hits & (pub < d)
    if hist_mask.any():
        earliest = pub[hist_mask].min()
        span_weeks = max(4.0, (d - earliest).total_seconds() / (86400.0 * 7.0))
        hist_4w_avg = float(hist_mask.sum()) / (span_weeks / 4.0)
    else:
        hist_4w_avg = 0.0

    actual_growth = (c_next_4w + 5.0) / (c_prev_4w + 5.0)
    last_month_growth = (c_prev_4w + 5.0) / (c_prev_4w_8w + 5.0)

    return {
        "prev_4w": c_prev_4w,
        "prev_4w_8w": c_prev_4w_8w,
        "prev_8w": c_prev_8w,
        "prev_12w": c_prev_12w,
        "next_4w": c_next_4w,
        "weekly_12": weekly,
        "hist_4w_avg": hist_4w_avg,
        "last_month_growth": last_month_growth,
        "actual_growth": actual_growth,
    }


def score_date(preds_by_tid: dict[str, float], actuals_by_tid: dict[str, float]) -> tuple[int, int, int]:
    """Count how many of the top 10 predicted topics fall in the actual fastest-growing 20%."""
    n_elig = len(actuals_by_tid)
    k_top20 = max(1, int(np.ceil(0.20 * n_elig)))
    actual_top20 = set(sorted(actuals_by_tid, key=lambda t: actuals_by_tid[t], reverse=True)[:k_top20])
    pred_top10 = sorted(preds_by_tid, key=lambda t: preds_by_tid[t], reverse=True)[:10]
    hits = len(set(pred_top10) & actual_top20)
    return hits, n_elig, k_top20


# Build training dataset for RidgeTimeSeries strictly from train_dates (< 2026-08-06)
train_rows = []
for td in train_dates:
    for _, trow in topics_df.iterrows():
        tid = trow["topic_id"]
        wc = get_window_counts(tid, td)
        if wc["prev_8w"] >= 10:
            train_rows.append({
                "prev_4w": wc["prev_4w"],
                "prev_4w_8w": wc["prev_4w_8w"],
                "prev_12w": wc["prev_12w"],
                "hist_4w_avg": wc["hist_4w_avg"],
                "last_month_growth": wc["last_month_growth"],
                "log_prev_4w": np.log1p(wc["prev_4w"]),
                "target_growth": wc["actual_growth"],
            })

train_ts_df = pd.DataFrame(train_rows)
TS_FEATURES = ["prev_4w", "prev_4w_8w", "prev_12w", "hist_4w_avg", "last_month_growth", "log_prev_4w"]

ridge_ts = Pipeline([
    ("scaler", StandardScaler()),
    ("ridge", Ridge(alpha=50.0)),
])
ridge_ts.fit(train_ts_df[TS_FEATURES], train_ts_df["target_growth"])


def exp_smoothing_forecast_4w(weekly_counts: list[int], alpha: float = 0.4) -> float:
    if not weekly_counts:
        return 0.0
    level = float(weekly_counts[0])
    for val in weekly_counts[1:]:
        level = alpha * float(val) + (1.0 - alpha) * level
    return max(0.0, level * 4.0)


def predict_models_for_date(d: pd.Timestamp) -> tuple[dict[str, dict[str, float]], dict[str, float]]:
    model_preds = {
        "LastMonthFastestBaseline": {},
        "HistoricalAverage": {},
        "MovingAverage": {},
        "ExponentialSmoothing": {},
        "RidgeTimeSeries": {},
    }
    actuals = {}
    ridge_rows = []
    ridge_tids = []

    for _, trow in topics_df.iterrows():
        tid = trow["topic_id"]
        wc = get_window_counts(tid, d)
        if wc["prev_8w"] < 10:
            continue
        actuals[tid] = wc["actual_growth"]

        # 1. LastMonthFastestBaseline
        model_preds["LastMonthFastestBaseline"][tid] = wc["last_month_growth"]

        # 2. HistoricalAverage
        model_preds["HistoricalAverage"][tid] = (wc["hist_4w_avg"] + 5.0) / (wc["prev_4w"] + 5.0)

        # 3. MovingAverage (weighted 4w + 8w/2)
        ma_4w = 0.65 * wc["prev_4w"] + 0.35 * (wc["prev_8w"] / 2.0)
        model_preds["MovingAverage"][tid] = (ma_4w + 5.0) / (wc["prev_4w"] + 5.0)

        # 4. ExponentialSmoothing
        es_4w = exp_smoothing_forecast_4w(wc["weekly_12"], alpha=0.4)
        model_preds["ExponentialSmoothing"][tid] = (es_4w + 5.0) / (wc["prev_4w"] + 5.0)

        # 5. RidgeTimeSeries
        ridge_rows.append({
            "prev_4w": wc["prev_4w"],
            "prev_4w_8w": wc["prev_4w_8w"],
            "prev_12w": wc["prev_12w"],
            "hist_4w_avg": wc["hist_4w_avg"],
            "last_month_growth": wc["last_month_growth"],
            "log_prev_4w": np.log1p(wc["prev_4w"]),
        })
        ridge_tids.append(tid)

    if ridge_rows:
        r_preds = ridge_ts.predict(pd.DataFrame(ridge_rows)[TS_FEATURES])
        for tid, rp in zip(ridge_tids, r_preds):
            model_preds["RidgeTimeSeries"][tid] = float(rp)

    return model_preds, actuals


# Evaluate on Tuning dates (strictly for model selection)
tuning_scores = {m: [] for m in ["LastMonthFastestBaseline", "HistoricalAverage", "MovingAverage", "ExponentialSmoothing", "RidgeTimeSeries"]}
for td in tuning_dates:
    mp, act = predict_models_for_date(td)
    for m, preds in mp.items():
        hits, n_elig, k_top20 = score_date(preds, act)
        tuning_scores[m].append(hits)

tuning_comp = pd.DataFrame([
    {
        "model": m,
        "tuning_avg_hits_at_10": round(float(np.mean(sc)), 3),
        "tuning_hits_per_date": str(sc),
    }
    for m, sc in tuning_scores.items()
]).sort_values("tuning_avg_hits_at_10", ascending=False)
tuning_comp.to_csv(REP_DIR / "tuning_model_comparison.csv", index=False)

# Select best non-baseline model by tuning score
non_base = tuning_comp[tuning_comp["model"] != "LastMonthFastestBaseline"]
selected_model = non_base.iloc[0]["model"]

# Evaluate ALL models + baselines on the 5 Final Test dates
ft_rows = []
ft_summary = {m: [] for m in tuning_scores}

for fd in forecast_dates:
    mp, act = predict_models_for_date(fd)
    for m, preds in mp.items():
        hits, n_elig, k_top20 = score_date(preds, act)
        ft_summary[m].append(hits)
        ft_rows.append({
            "forecast_date": fd.strftime("%Y-%m-%d"),
            "model": m,
            "eligible_topics": n_elig,
            "top20_count": k_top20,
            "hits_in_top10": hits,
            "random_baseline_expected": 2.0,
        })

ft_df = pd.DataFrame(ft_rows)
ft_df.to_csv(REP_DIR / "final_test_5dates_evaluation.csv", index=False)

eval_summary = pd.DataFrame([
    {
        "model": m,
        "tuning_avg_hits_at_10": round(float(np.mean(tuning_scores[m])), 3),
        "final_test_avg_hits_at_10": round(float(np.mean(ft_summary[m])), 3),
        "final_test_hits_per_date": str(ft_summary[m]),
        "random_baseline_expected": 2.0,
    }
    for m in tuning_scores
]).sort_values("final_test_avg_hits_at_10", ascending=False)
eval_summary.to_csv(REP_DIR / "evaluation_metrics.csv", index=False)

# Save model & config
joblib.dump(ridge_ts, MODEL_DIR / "trend_scout_ridge_model.joblib")
ts_config = {
    "selected_model": selected_model,
    "exp_smoothing_alpha": 0.4,
    "moving_average_weights": {"prev_4w": 0.65, "prev_8w_half": 0.35},
    "ridge_features": TS_FEATURES,
    "min_prev_8w_posts": 10,
    "growth_formula": "(next_4w + 5) / (prev_4w + 5)",
    "tuning_dates": [d.strftime("%Y-%m-%d") for d in tuning_dates],
    "final_test_dates": [d.strftime("%Y-%m-%d") for d in forecast_dates],
}
with open(MODEL_DIR / "model_config.json", "w", encoding="utf-8") as f:
    json.dump(ts_config, f, indent=2)

print("=== TUNING COMPARISON (MODEL SELECTION) ===")
print(tuning_comp.to_string(index=False))
print(f"\nSelected Model (by Tuning): {selected_model}")
print("\n=== FINAL TEST 5-DATE RESULTS ===")
print(eval_summary.to_string(index=False))
