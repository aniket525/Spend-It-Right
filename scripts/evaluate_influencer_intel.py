import json
from pathlib import Path
import joblib
import numpy as np
import pandas as pd
from sklearn.inspection import permutation_importance
from sklearn.metrics import mean_absolute_error

BASE_DIR = Path(__file__).resolve().parent.parent
PROC_DIR = BASE_DIR / "data" / "processed"
MODEL_DIR = BASE_DIR / "models" / "influencer_intel"
REP_DIR = BASE_DIR / "reports" / "influencer_intel"

with open(MODEL_DIR / "model_config.json", "r", encoding="utf-8") as f:
    cfg = json.load(f)

pipe = joblib.load(MODEL_DIR / "influencer_intel_model.joblib")
df = pd.read_csv(PROC_DIR / "influencer_intel_training_dataset.csv")

features = cfg["numeric_features"] + cfg["categorical_features"]
q10_res = cfg["tuning_calibrated_interval_offsets"]["q10_residual"]
q90_res = cfg["tuning_calibrated_interval_offsets"]["q90_residual"]
base_q10 = cfg["baseline_training_interval"]["q10"]
base_q90 = cfg["baseline_training_interval"]["q90"]
base_width = base_q90 - base_q10
model_width = q90_res - q10_res

def eval_slice(name, sub_df, use_h3=False):
    if use_h3:
        X = sub_df.copy()
        for col in [
            "hist_log_median_views", "hist_log_mean_views", "hist_log_std_views",
            "hist_trend_3_vs_10", "hist_median_like_rate", "hist_median_engagement_rate",
            "hist_days_since_prev_post", "hist_upload_freq_per_week",
        ]:
            X[col] = X[f"h3_{col}"]
        X = X[features]
    else:
        X = sub_df[features]

    y = sub_df["target"].values
    preds = pipe.predict(X)
    low = preds + q10_res
    high = preds + q90_res

    mae_model = float(mean_absolute_error(y, preds))
    mae_base = float(mean_absolute_error(y, np.zeros_like(y)))
    cov_model = float(np.mean((y >= low) & (y <= high)) * 100.0)
    cov_base = float(np.mean((y >= base_q10) & (y <= base_q90)) * 100.0)

    return {
        "split": name,
        "n_posts": len(sub_df),
        "n_creators": sub_df["channel_id"].nunique(),
        "baseline_mae": round(mae_base, 5),
        "model_mae": round(mae_model, 5),
        "mae_improvement": round(mae_base - mae_model, 5),
        "model_80_coverage_pct": round(cov_model, 2),
        "baseline_80_coverage_pct": round(cov_base, 2),
        "model_interval_width": round(model_width, 4),
        "baseline_interval_width": round(base_width, 4),
    }

slices = [
    ("Training (training_creators)", df[(df["creator_split"] == "training_creator") & (df["date_split"] == "training")], False),
    ("Tuning (training_creators)", df[(df["creator_split"] == "training_creator") & (df["date_split"] == "tuning")], False),
    ("Final Test (training_creators)", df[(df["creator_split"] == "training_creator") & (df["date_split"] == "final_test")], False),
    ("Final Test (unseen_creators, all history)", df[(df["creator_split"] == "unseen_creator") & (df["date_split"] == "final_test")], False),
    ("Final Test (unseen_creators, latest 3 posts)", df[(df["creator_split"] == "unseen_creator") & (df["date_split"] == "final_test")], True),
]

eval_rows = [eval_slice(name, sdf, h3) for name, sdf, h3 in slices]
eval_df = pd.DataFrame(eval_rows)
eval_df.to_csv(REP_DIR / "evaluation_metrics.csv", index=False)

# Permutation importance on Tuning set (never final_test)
tune_df = df[(df["creator_split"] == "training_creator") & (df["date_split"] == "tuning")]
perm = permutation_importance(
    pipe, tune_df[features], tune_df["target"].values,
    scoring="neg_mean_absolute_error", n_repeats=10, random_state=42, n_jobs=-1
)
imp_df = pd.DataFrame({
    "feature": features,
    "importance_mean_mae_drop": np.round(perm.importances_mean, 6),
    "importance_std": np.round(perm.importances_std, 6),
}).sort_values("importance_mean_mae_drop", ascending=False)
imp_df.to_csv(REP_DIR / "feature_importance.csv", index=False)

# Save LLM baseline prompt template
prompt_tpl = """You are evaluating a YouTube post's relative performance.
Given:
- Domain: {domain}
- Publication Date (UTC): {prediction_date}
- Caption (Title | Description snippet): {caption}
- Views of the creator's latest 10 eligible earlier posts (oldest to newest, all >=7 days prior): {earlier_10_views}
- Usual Views (median of those 10 posts): {usual_views}

Predict:
1. target = ln((actual_views + 1) / (usual_views + 1))
2. An 80% prediction interval [low, high] for target.
Return JSON: {"predicted_target": float, "low_80": float, "high_80": float}"""

with open(REP_DIR / "llm_baseline_prompt_template.txt", "w", encoding="utf-8") as f:
    f.write(prompt_tpl)

print("=== INFLUENCER INTEL EVALUATION RESULTS ===")
print(eval_df.to_string(index=False))
print("\n=== TOP 8 FEATURES (TUNING PERMUTATION IMPORTANCE) ===")
print(imp_df.head(8).to_string(index=False))
