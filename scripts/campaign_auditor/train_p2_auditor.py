"""P2-B Phase 1: Train and save content_classifier_p2.joblib (03_sqrt_weight_unigram).

Strictly uses training data (< tuning_start, non-unseen creators).
Preserves content_classifier_p1.joblib and content_classifier.joblib untouched.
Records SHA-256 hashes, config, and verification load check.
"""

import hashlib
import json
from pathlib import Path
import joblib
import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score
from sklearn.pipeline import Pipeline

BASE_DIR = Path(__file__).resolve().parent.parent.parent
COMP_DIR = BASE_DIR / "reports" / "compliance"
MODEL_DIR = BASE_DIR / "models" / "campaign_auditor"
PROC_DIR = BASE_DIR / "data" / "processed"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest().upper()


def sqrt_class_weights(y: pd.Series) -> dict:
    counts = y.value_counts()
    n_total = len(y)
    n_classes = len(counts)
    return {cls: float(np.sqrt(n_total / (n_classes * cnt))) for cls, cnt in counts.items()}


def main():
    with open(COMP_DIR / "reproducibility_config.json", "r", encoding="utf-8") as f:
        cfg = json.load(f)

    unseen = set(pd.read_csv(BASE_DIR / cfg["unseen_creator_ids_file"])["channel_id"].astype(str).str.strip())
    tune_start = pd.Timestamp(cfg["date_splits_utc"]["tuning_start_inclusive"])
    ft_start = pd.Timestamp(cfg["date_splits_utc"]["final_test_start_inclusive"])

    videos = pd.read_csv(PROC_DIR / "processed_videos.csv")
    videos["published_dt"] = pd.to_datetime(videos["published_at"], utc=True, errors="coerce")
    videos["text"] = (videos["title_clean"].fillna("").astype(str) + " " + videos["description_clean"].fillna("").astype(str)).str.strip()

    is_unseen = videos["channel_id"].astype(str).str.strip().isin(unseen)
    train_v = videos[(~is_unseen) & (videos["published_dt"] < tune_start)].copy()
    tune_v = videos[(~is_unseen) & (videos["published_dt"] >= tune_start) & (videos["published_dt"] < ft_start)].copy()

    w_sqrt = sqrt_class_weights(train_v["domain"])
    clf_p2 = Pipeline([
        ("tfidf", TfidfVectorizer(max_features=6000, ngram_range=(1, 1), min_df=3, stop_words="english", sublinear_tf=True)),
        ("logreg", LogisticRegression(max_iter=600, C=1.0, class_weight=w_sqrt, random_state=42)),
    ])
    clf_p2.fit(train_v["text"], train_v["domain"])

    p1_path = MODEL_DIR / "content_classifier_p1.joblib"
    p2_path = MODEL_DIR / "content_classifier_p2.joblib"
    joblib.dump(clf_p2, p2_path)

    # Reload verification
    loaded = joblib.load(p2_path)
    p2_preds = loaded.predict(tune_v["text"])
    p2_probs = loaded.predict_proba(tune_v["text"])
    max_p = p2_probs.max(axis=1)
    mask = max_p >= 0.30

    meta = {
        "artifact": "content_classifier_p2.joblib",
        "sha256_p2": sha256_file(p2_path),
        "sha256_p1_preserved": sha256_file(p1_path),
        "confidence_threshold_tau": 0.30,
        "feature_schema": "title_clean + ' ' + description_clean (stripped text string)",
        "tfidf_config": {
            "max_features": 6000,
            "ngram_range": [1, 1],
            "min_df": 3,
            "stop_words": "english",
            "sublinear_tf": True,
        },
        "logreg_config": {
            "max_iter": 600,
            "C": 1.0,
            "class_weight_scheme": "sqrt_inverse_frequency",
            "class_weights": {k: round(v, 4) for k, v in sorted(w_sqrt.items())},
            "random_state": 42,
        },
        "train_n": int(len(train_v)),
        "tune_n": int(len(tune_v)),
        "final_test_accessed": False,
        "tune_full_coverage_acc": round(float(accuracy_score(tune_v["domain"], p2_preds)), 4),
        "tune_full_coverage_macro_f1": round(float(f1_score(tune_v["domain"], p2_preds, average="macro")), 4),
        "tune_covered_n_tau_0_30": int(mask.sum()),
        "tune_abstention_pct_tau_0_30": round(100.0 * (1.0 - float(mask.mean())), 2),
        "tune_covered_acc_tau_0_30": round(float(accuracy_score(tune_v["domain"].values[mask], p2_preds[mask])), 4),
        "tune_covered_macro_f1_tau_0_30": round(float(f1_score(tune_v["domain"].values[mask], p2_preds[mask], average="macro")), 4),
    }

    meta_path = MODEL_DIR / "content_classifier_p2_meta.json"
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2)

    print(json.dumps(meta, indent=2))
    print(f"Saved: {p2_path}")
    print(f"Saved: {meta_path}")


if __name__ == "__main__":
    main()
