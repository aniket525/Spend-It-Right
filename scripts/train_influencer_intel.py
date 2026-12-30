import json
from pathlib import Path
import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, RobustScaler

BASE_DIR = Path(__file__).resolve().parent.parent
PROC_DIR = BASE_DIR / "data" / "processed"
MODEL_DIR = BASE_DIR / "models" / "influencer_intel"
REP_DIR = BASE_DIR / "reports" / "influencer_intel"
MODEL_DIR.mkdir(parents=True, exist_ok=True)
REP_DIR.mkdir(parents=True, exist_ok=True)

RANDOM_SEED = 42

df = pd.read_csv(PROC_DIR / "influencer_intel_training_dataset.csv")

# Strict leakage assertions
train_df = df[(df["creator_split"] == "training_creator") & (df["date_split"] == "training")].copy()
tune_df = df[(df["creator_split"] == "training_creator") & (df["date_split"] == "tuning")].copy()

assert (train_df["creator_split"] == "training_creator").all()
assert (tune_df["creator_split"] == "training_creator").all()
assert not (df["date_split"] == "final_test").isin(train_df["date_split"]).any()

NUMERIC_FEATURES = [
    "duration_seconds",
    "title_length",
    "title_word_count",
    "description_missing",
    "description_length",
    "description_word_count",
    "publication_month",
    "publication_hour",
    "hist_log_median_views",
    "hist_log_mean_views",
    "hist_log_std_views",
    "hist_trend_3_vs_10",
    "hist_median_like_rate",
    "hist_median_engagement_rate",
    "hist_days_since_prev_post",
    "hist_upload_freq_per_week",
]
CATEGORICAL_FEATURES = ["domain", "publication_weekday"]
ALL_FEATURES = NUMERIC_FEATURES + CATEGORICAL_FEATURES

assert "subscribers" not in ALL_FEATURES and "subscriber_count" not in ALL_FEATURES

X_train, y_train = train_df[ALL_FEATURES], train_df["target"].values
X_tune, y_tune = tune_df[ALL_FEATURES], tune_df["target"].values

def build_preprocessor():
    num_pipe = Pipeline([
        ("imputer", SimpleImputer(strategy="median")),
        ("scaler", RobustScaler()),
    ])
    cat_pipe = Pipeline([
        ("imputer", SimpleImputer(strategy="most_frequent")),
        ("onehot", OneHotEncoder(handle_unknown="ignore", sparse_output=False)),
    ])
    return ColumnTransformer(
        transformers=[
            ("num", num_pipe, NUMERIC_FEATURES),
            ("cat", cat_pipe, CATEGORICAL_FEATURES),
        ],
        remainder="drop",
    )

candidates = {
    "RidgeRegression": Ridge(alpha=10.0),
    "RandomForest": RandomForestRegressor(
        n_estimators=250, max_depth=8, min_samples_leaf=15, random_state=RANDOM_SEED, n_jobs=-1
    ),
    "HistGradientBoosting": HistGradientBoostingRegressor(
        max_iter=200, max_depth=4, learning_rate=0.05, min_samples_leaf=25, l2_regularization=1.0, random_state=RANDOM_SEED
    ),
}

# Official Usual-Result Baseline (predicts 0)
baseline_train_mae = float(mean_absolute_error(y_train, np.zeros_like(y_train)))
baseline_tune_mae = float(mean_absolute_error(y_tune, np.zeros_like(y_tune)))

results = [{
    "model": "UsualResultBaseline(0)",
    "train_mae": round(baseline_train_mae, 5),
    "tuning_mae": round(baseline_tune_mae, 5),
}]

trained_pipelines = {}
for name, est in candidates.items():
    pipe = Pipeline([
        ("preprocessor", build_preprocessor()),
        ("regressor", est),
    ])
    pipe.fit(X_train, y_train)
    tr_pred = pipe.predict(X_train)
    tu_pred = pipe.predict(X_tune)
    results.append({
        "model": name,
        "train_mae": round(float(mean_absolute_error(y_train, tr_pred)), 5),
        "tuning_mae": round(float(mean_absolute_error(y_tune, tu_pred)), 5),
    })
    trained_pipelines[name] = pipe

comp_df = pd.DataFrame(results).sort_values("tuning_mae")
comp_df.to_csv(REP_DIR / "tuning_model_comparison.csv", index=False)

# Select best ML model strictly by tuning MAE
ml_only = comp_df[comp_df["model"] != "UsualResultBaseline(0)"]
best_name = ml_only.iloc[0]["model"]
best_pipe = trained_pipelines[best_name]

# Calibrate 80% prediction interval strictly on tuning residuals
tune_preds = best_pipe.predict(X_tune)
tune_residuals = y_tune - tune_preds
q10_res = float(np.quantile(tune_residuals, 0.10))
q90_res = float(np.quantile(tune_residuals, 0.90))

# Baseline 80% interval from training target 10th and 90th percentiles
base_q10 = float(np.quantile(y_train, 0.10))
base_q90 = float(np.quantile(y_train, 0.90))

joblib.dump(best_pipe, MODEL_DIR / "influencer_intel_model.joblib")

model_config = {
    "selected_model": best_name,
    "random_seed": RANDOM_SEED,
    "numeric_features": NUMERIC_FEATURES,
    "categorical_features": CATEGORICAL_FEATURES,
    "train_rows": len(train_df),
    "tuning_rows": len(tune_df),
    "tuning_calibrated_interval_offsets": {"q10_residual": q10_res, "q90_residual": q90_res},
    "baseline_training_interval": {"q10": base_q10, "q90": base_q90},
}
with open(MODEL_DIR / "model_config.json", "w", encoding="utf-8") as f:
    json.dump(model_config, f, indent=2)

print("=== TUNING MODEL COMPARISON ===")
print(comp_df.to_string(index=False))
print(f"\nSelected final model (by tuning MAE): {best_name}")
print(f"Tuning 80% residual offsets: [{q10_res:.4f}, {q90_res:.4f}]")
print(f"Baseline 80% training interval: [{base_q10:.4f}, {base_q90:.4f}]")
