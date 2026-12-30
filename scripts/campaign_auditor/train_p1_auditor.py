"""P1-A: Train regularized Campaign Auditor content classifier (saved separately as content_classifier_p1.joblib)
and evaluate multi-signal anomaly detection strictly on training/tuning draws (NO final_test access!).
"""
import json
import sys
from pathlib import Path
import joblib
import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score
from sklearn.pipeline import Pipeline

BASE_DIR = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from features import compute_creator_trust_features
from synthetic_alterations import generate_altered_draw

COMP_DIR = BASE_DIR / "reports" / "compliance"
MODEL_DIR = BASE_DIR / "models" / "campaign_auditor"
PROC_DIR = BASE_DIR / "data" / "processed"

with open(COMP_DIR / "reproducibility_config.json", "r", encoding="utf-8") as f:
    cfg = json.load(f)

unseen = set(pd.read_csv(BASE_DIR / cfg["unseen_creator_ids_file"])["channel_id"].astype(str).str.strip())
tune_start = pd.Timestamp(cfg["date_splits_utc"]["tuning_start_inclusive"])
ft_start = pd.Timestamp(cfg["date_splits_utc"]["final_test_start_inclusive"])

creators = pd.read_csv(BASE_DIR / "data" / "master_creators.csv")
videos = pd.read_csv(PROC_DIR / "processed_videos.csv")
videos["published_dt"] = pd.to_datetime(videos["published_at"], utc=True, errors="coerce")
videos["text"] = (videos["title_clean"].fillna("") + " " + videos["description_clean"].fillna("")).str.strip()

is_unseen = videos["channel_id"].astype(str).str.strip().isin(unseen)
train_v = videos[(~is_unseen) & (videos["published_dt"] < tune_start)]
tune_v = videos[(~is_unseen) & (videos["published_dt"] >= tune_start) & (videos["published_dt"] < ft_start)]
dev_v = videos[(~is_unseen) & (videos["published_dt"] < ft_start)]
dev_c = creators[~creators["channel_id"].astype(str).str.strip().isin(unseen)]

# 1. Fit regularized unigram balanced classifier strictly on training (save separately)
clf_p1 = Pipeline([
    ("tfidf", TfidfVectorizer(max_features=6000, ngram_range=(1, 1), min_df=3, stop_words="english", sublinear_tf=True)),
    ("logreg", LogisticRegression(max_iter=500, C=1.0, class_weight="balanced", random_state=42)),
])
clf_p1.fit(train_v["text"], train_v["domain"])
p1_path = MODEL_DIR / "content_classifier_p1.joblib"
joblib.dump(clf_p1, p1_path)

orig_clf = joblib.load(MODEL_DIR / "content_classifier.joblib")
print("=== CONTENT CLASSIFIER: TRAINING -> TUNING (NO FINAL_TEST USED) ===")
for name, clf in [("orig_C2_bigram", orig_clf), ("p1_C1_unigram_bal", clf_p1)]:
    tr_a = accuracy_score(train_v["domain"], clf.predict(train_v["text"]))
    tu_a = accuracy_score(tune_v["domain"], clf.predict(tune_v["text"]))
    tu_f = f1_score(tune_v["domain"], clf.predict(tune_v["text"]), average="macro")
    print(f"  {name:18s} | train_acc={tr_a:.4f} | tune_acc={tu_a:.4f} | tune_macro_f1={tu_f:.4f}")

# 2. Compute training-only scaler stats (preserving original keys + adding baseline_max_jump & engagement bounds)
feat_rows = []
for cid, grp in dev_v.groupby("channel_id"):
    if len(grp) >= 10:
        feat_rows.append(compute_creator_trust_features(grp, content_clf=clf_p1))
fdf_dev = pd.DataFrame(feat_rows)

stats = {}
for col in ["spike_log_ratio", "baseline_max_jump", "gap_ratio", "max_gap_fraction", "topic_shift_distance", "domain_shift_score", "like_rate_cv"]:
    med = float(fdf_dev[col].median())
    iqr = float(fdf_dev[col].quantile(0.75) - fdf_dev[col].quantile(0.25))
    stats[col] = {"median": med, "iqr": max(iqr, 1e-4)}
stats["median_like_rate_p99"] = float(fdf_dev["median_like_rate"].quantile(0.99))
stats["max_like_rate_p99"] = float(fdf_dev["max_like_rate"].quantile(0.99))

with open(MODEL_DIR / "trust_scaler_stats.json", "w", encoding="utf-8") as f:
    json.dump(stats, f, indent=2)

# 3. Compare scoring formulas on 10 TUNING draws (seed=101, dev_creators, < final_test_start)
def score_multi(feats: dict, sc: dict, variant: str) -> float:
    z = {c: (feats[c] - sc[c]["median"]) / sc[c]["iqr"] for c in ["spike_log_ratio", "gap_ratio", "max_gap_fraction", "topic_shift_distance", "domain_shift_score", "like_rate_cv"]}
    if variant == "orig_MultiSignalMaxZ":
        z_spike = max(0.0, z["spike_log_ratio"])
        z_gap = max(0.0, 0.7 * z["gap_ratio"] + 0.3 * z["max_gap_fraction"])
        z_topic = max(0.0, 0.3 * z["topic_shift_distance"] + 0.7 * z["domain_shift_score"])
        return max(z_spike, z_gap, z_topic) + 0.25 * (z_spike + z_gap + z_topic)
    if variant == "p1_MultiSignalEngagementZ":
        z_jump = max(0.0, (feats["baseline_max_jump"] - sc["baseline_max_jump"]["median"]) / sc["baseline_max_jump"]["iqr"])
        z_spike = max(0.0, 0.55 * z["spike_log_ratio"] + 0.45 * z_jump)
        z_gap = max(0.0, 0.35 * z["gap_ratio"] + 0.65 * z["max_gap_fraction"])
        z_topic = max(0.0, 0.3 * z["topic_shift_distance"] + 0.7 * z["domain_shift_score"])
        z_eng = max(0.0, z["like_rate_cv"] - 1.5)
        return max(z_spike, z_gap, z_topic, z_eng) + 0.20 * (z_spike + z_gap + z_topic + z_eng)
    raise ValueError(variant)

with open(BASE_DIR / "backups" / "p1_fixes_20261230" / "models__campaign_auditor__trust_scaler_stats.json", "r", encoding="utf-8") as f:
    orig_stats = json.load(f)

rng = np.random.default_rng(101)
rows = []
for d in range(1, 11):
    histories, gt = generate_altered_draw(dev_v, dev_c, rng, sample_size=50)
    feats_orig = {cid: compute_creator_trust_features(h, content_clf=orig_clf) for cid, h in histories.items()}
    feats_p1 = {cid: compute_creator_trust_features(h, content_clf=clf_p1) for cid, h in histories.items()}
    for m in ["SuddenJumpBaseline", "orig_MultiSignalMaxZ", "p1_MultiSignalEngagementZ"]:
        if m == "SuddenJumpBaseline":
            scores = {cid: f["baseline_max_jump"] for cid, f in feats_orig.items()}
        elif m == "orig_MultiSignalMaxZ":
            scores = {cid: score_multi(f, orig_stats, m) for cid, f in feats_orig.items()}
        else:
            scores = {cid: score_multi(f, stats, m) for cid, f in feats_p1.items()}
        flagged = set(sorted(scores, key=scores.get, reverse=True)[:10])
        rows.append({
            "draw": d, "method": m,
            "caught_total_of_10": sum(1 for c in flagged if gt[c] != "unaltered"),
            "caught_mult_of_3": sum(1 for c in flagged if gt[c] == "multiplier_5x"),
            "caught_del_of_3": sum(1 for c in flagged if gt[c] == "continuous_delete"),
            "caught_top_of_4": sum(1 for c in flagged if gt[c] == "unrelated_replace"),
            "fp_of_40": sum(1 for c in flagged if gt[c] == "unaltered"),
        })
res = pd.DataFrame(rows).groupby("method", as_index=False).mean(numeric_only=True).drop(columns=["draw"]).sort_values("caught_total_of_10", ascending=False)
print("\n=== 10 TUNING DRAWS (training_creators, < final_test_start, seed=101) ===")
print(res.round(3).to_string(index=False))
print("\nSaved:", p1_path)
