import json
import sys
from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from features import compute_creator_trust_features
from synthetic_alterations import generate_altered_draw
from content_classifier import train_and_evaluate_content_classifier

BASE_DIR = Path(__file__).resolve().parent.parent.parent
PROC_DIR = BASE_DIR / "data" / "processed"
COMP_DIR = BASE_DIR / "reports" / "compliance"
MODEL_DIR = BASE_DIR / "models" / "campaign_auditor"
REP_DIR = BASE_DIR / "reports" / "campaign_auditor"
MODEL_DIR.mkdir(parents=True, exist_ok=True)
REP_DIR.mkdir(parents=True, exist_ok=True)

with open(COMP_DIR / "reproducibility_config.json", "r", encoding="utf-8") as f:
    config = json.load(f)

unseen_cids = set(pd.read_csv(BASE_DIR / config["unseen_creator_ids_file"])["channel_id"].astype(str).str.strip())
tuning_start = pd.Timestamp(config["date_splits_utc"]["tuning_start_inclusive"])
final_test_start = pd.Timestamp(config["date_splits_utc"]["final_test_start_inclusive"])
final_test_end = pd.Timestamp(config["date_splits_utc"]["final_test_end_exclusive"])

creators = pd.read_csv(BASE_DIR / "data" / "master_creators.csv")
videos = pd.read_csv(PROC_DIR / "processed_videos.csv")
videos["published_dt"] = pd.to_datetime(videos["published_at"], utc=True, errors="coerce")

# 1. Train & evaluate Content Classifier (strictly on training_creator + training)
import joblib

cc_df = train_and_evaluate_content_classifier(
    videos, unseen_cids, tuning_start, final_test_start, final_test_end,
    MODEL_DIR / "content_classifier.joblib",
)
cc_df.to_csv(REP_DIR / "content_classification_metrics.csv", index=False)
content_clf = joblib.load(MODEL_DIR / "content_classifier.joblib")

# 2. Compute baseline robust scaling stats from unaltered training creators (published < final_test_start)
train_creators = creators[~creators["channel_id"].isin(unseen_cids)]
train_videos = videos[(~videos["channel_id"].isin(unseen_cids)) & (videos["published_dt"] < final_test_start)]

train_feat_rows = []
for cid, grp in train_videos.groupby("channel_id"):
    if len(grp) >= 10:
        train_feat_rows.append(compute_creator_trust_features(grp, content_clf=content_clf))
train_feat_df = pd.DataFrame(train_feat_rows)

TRUST_COLS = ["spike_log_ratio", "gap_ratio", "max_gap_fraction", "topic_shift_distance", "domain_shift_score", "like_rate_cv"]
scaler_stats = {}
for col in TRUST_COLS:
    med = float(train_feat_df[col].median())
    iqr = float(train_feat_df[col].quantile(0.75) - train_feat_df[col].quantile(0.25))
    scaler_stats[col] = {"median": med, "iqr": max(iqr, 1e-4)}

with open(MODEL_DIR / "trust_scaler_stats.json", "w", encoding="utf-8") as f:
    json.dump(scaler_stats, f, indent=2)

# Fit IsolationForest strictly on unaltered training creators
def standardize_feats(df_f: pd.DataFrame) -> np.ndarray:
    arr = np.zeros((len(df_f), len(TRUST_COLS)), dtype=float)
    for j, col in enumerate(TRUST_COLS):
        arr[:, j] = (df_f[col].values - scaler_stats[col]["median"]) / scaler_stats[col]["iqr"]
    return arr

iso_forest = IsolationForest(contamination=0.20, random_state=42)
iso_forest.fit(standardize_feats(train_feat_df))
joblib.dump(iso_forest, MODEL_DIR / "isolation_forest.joblib")

# Candidate anomaly scoring methods
def score_draw(draw_histories: dict[str, pd.DataFrame], method: str) -> list[str]:
    feats = {}
    for cid, h_df in draw_histories.items():
        feats[cid] = compute_creator_trust_features(h_df, content_clf=content_clf)
    fdf = pd.DataFrame.from_dict(feats, orient="index")

    if method == "SuddenJumpBaseline":
        ranked = fdf["baseline_max_jump"].sort_values(ascending=False).index.tolist()
        return ranked[:10]

    Z = standardize_feats(fdf)
    if method == "IsolationForest":
        scores = -iso_forest.decision_function(Z)
        fdf["score"] = scores
        return fdf["score"].sort_values(ascending=False).index.tolist()[:10]

    if method == "MultiSignalMaxZ":
        z_spike = np.maximum(0.0, Z[:, 0])
        z_gap = np.maximum(0.0, 0.7 * Z[:, 1] + 0.3 * Z[:, 2])
        z_topic = np.maximum(0.0, 0.3 * Z[:, 3] + 0.7 * Z[:, 4])
        fdf["score"] = np.maximum.reduce([z_spike, z_gap, z_topic]) + 0.25 * (z_spike + z_gap + z_topic)
        return fdf["score"].sort_values(ascending=False).index.tolist()[:10]

    raise ValueError(method)

def run_draws(eval_videos: pd.DataFrame, eval_creators: pd.DataFrame, n_draws: int, seed: int) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    methods = ["SuddenJumpBaseline", "IsolationForest", "MultiSignalMaxZ"]
    rows = []
    for d in range(1, n_draws + 1):
        histories, gt = generate_altered_draw(eval_videos, eval_creators, rng, sample_size=50)
        for m in methods:
            flagged = set(score_draw(histories, m))
            caught_tot = sum(1 for c in flagged if gt[c] != "unaltered")
            caught_mult = sum(1 for c in flagged if gt[c] == "multiplier_5x")
            caught_del = sum(1 for c in flagged if gt[c] == "continuous_delete")
            caught_top = sum(1 for c in flagged if gt[c] == "unrelated_replace")
            fp = sum(1 for c in flagged if gt[c] == "unaltered")
            rows.append({
                "draw": d,
                "method": m,
                "caught_total_of_10": caught_tot,
                "caught_multiplier_of_3": caught_mult,
                "caught_delete_of_3": caught_del,
                "caught_unrelated_of_4": caught_top,
                "false_positives_of_40": fp,
            })
    return pd.DataFrame(rows)

# 3. Tune on 10 tuning draws (training_creators only, < final_test_start, seed=101)
tuning_draws_df = run_draws(train_videos, train_creators, n_draws=10, seed=101)
tuning_summary = tuning_draws_df.groupby("method", as_index=False).mean(numeric_only=True).drop(columns=["draw"]).sort_values("caught_total_of_10", ascending=False)
tuning_summary.to_csv(REP_DIR / "tuning_comparison.csv", index=False)

# Select best non-baseline method strictly by tuning
non_base = tuning_summary[tuning_summary["method"] != "SuddenJumpBaseline"]
selected_method = non_base.iloc[0]["method"]

# 4. Final Test on 20 fresh random draws across all 300 creators (seed=2027)
# Use full history up to final_test_end (< 2026-11-26)
full_eval_videos = videos[videos["published_dt"] < final_test_end].copy()
ft_draws_df = run_draws(full_eval_videos, creators, n_draws=20, seed=2027)
ft_draws_df.to_csv(REP_DIR / "final_test_20draws_raw.csv", index=False)

ft_summary = ft_draws_df.groupby("method", as_index=False).mean(numeric_only=True).drop(columns=["draw"]).sort_values("caught_total_of_10", ascending=False)
ft_summary.to_csv(REP_DIR / "final_test_20draws_results.csv", index=False)

auditor_config = {
    "selected_anomaly_method": selected_method,
    "trust_features": TRUST_COLS,
    "tuning_draws": 10,
    "final_test_draws": 20,
    "final_test_seed": 2027,
}
with open(MODEL_DIR / "auditor_config.json", "w", encoding="utf-8") as f:
    json.dump(auditor_config, f, indent=2)

print("=== CONTENT CLASSIFICATION ===")
print(cc_df.to_string(index=False))
print("\n=== TUNING ANOMALY DETECTION (10 DRAWS) ===")
print(tuning_summary.to_string(index=False))
print(f"\nSelected Anomaly Method (by Tuning): {selected_method}")
print("\n=== FINAL TEST ANOMALY DETECTION (20 DRAWS) ===")
print(ft_summary.to_string(index=False))
