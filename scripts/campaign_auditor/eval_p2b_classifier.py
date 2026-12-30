"""P2-B: Isolated Campaign Auditor Classifier Experiment (Training -> Tuning ONLY).

Zero final_test access. Does NOT modify content_classifier_p1.joblib or production agent code.
Compares:
  1. Existing P1 classifier (content_classifier_p1.joblib)
  2. Unweighted classifier (class_weight=None)
  3. Square-root inverse-frequency class weighting
  4. Improved TF-IDF features (unigrams + bigrams, min_df=5)
  5. Description-presence, length, and hashtag features
  6. Confidence-gated abstention on the best full-coverage candidate
"""

import json
import re
from pathlib import Path
import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix, f1_score, precision_score, recall_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

BASE_DIR = Path(__file__).resolve().parent.parent.parent
COMP_DIR = BASE_DIR / "reports" / "compliance"
MODEL_DIR = BASE_DIR / "models" / "campaign_auditor"
PROC_DIR = BASE_DIR / "data" / "processed"
OUT_JSON = BASE_DIR / "reports" / "p2" / "p2b_classifier_experiment.json"

HASHTAG_RE = re.compile(r"#[A-Za-z0-9_]+")
PROTECTED_FLOORS = {
    "Education": 0.90,
    "Fitness": 0.87,
    "Gaming": 0.85,
}
FOCUS_CLASSES = ["Beauty", "Lifestyle", "Entertainment"]


def build_feature_df(df: pd.DataFrame) -> pd.DataFrame:
    title = df["title_clean"].fillna("").astype(str)
    desc = df["description_clean"].fillna("").astype(str)
    raw_text = (title + " " + desc).str.strip()
    hashtags_list = raw_text.apply(lambda s: " ".join(HASHTAG_RE.findall(s.lower())))
    hashtag_count = raw_text.apply(lambda s: len(HASHTAG_RE.findall(s))).astype(float)
    has_desc = (desc.str.strip().str.len() > 0).astype(float)
    is_short = raw_text.str.lower().str.contains("#short", regex=False).astype(float)
    return pd.DataFrame({
        "text": raw_text.values,
        "hashtags": hashtags_list.values,
        "has_description": has_desc.values,
        "title_len_log": np.log1p(title.str.len().astype(float)).values,
        "desc_len_log": np.log1p(desc.str.len().astype(float)).values,
        "hashtag_count": hashtag_count.values,
        "is_short": is_short.values,
    }, index=df.index)


def sqrt_class_weights(y: pd.Series) -> dict:
    counts = y.value_counts()
    n_total = len(y)
    n_classes = len(counts)
    return {cls: float(np.sqrt(n_total / (n_classes * cnt))) for cls, cnt in counts.items()}


def eval_predictions(name: str, y_true: np.ndarray, y_pred: np.ndarray, labels: list[str], extra: dict | None = None) -> dict:
    acc = float(accuracy_score(y_true, y_pred))
    macro_p = float(precision_score(y_true, y_pred, average="macro", zero_division=0))
    macro_r = float(recall_score(y_true, y_pred, average="macro", zero_division=0))
    macro_f1 = float(f1_score(y_true, y_pred, average="macro", zero_division=0))
    rep = classification_report(y_true, y_pred, labels=labels, output_dict=True, zero_division=0)
    per_class = {
        lbl: {
            "precision": round(float(rep[lbl]["precision"]), 4),
            "recall": round(float(rep[lbl]["recall"]), 4),
            "f1": round(float(rep[lbl]["f1-score"]), 4),
            "support": int(rep[lbl]["support"]),
        }
        for lbl in labels
    }
    floors_ok = all(per_class[c]["recall"] >= fl for c, fl in PROTECTED_FLOORS.items())
    out = {
        "name": name,
        "accuracy": round(acc, 4),
        "macro_precision": round(macro_p, 4),
        "macro_recall": round(macro_r, 4),
        "macro_f1": round(macro_f1, 4),
        "focus_precision": {c: per_class[c]["precision"] for c in FOCUS_CLASSES},
        "protected_recall": {c: per_class[c]["recall"] for c in PROTECTED_FLOORS},
        "protected_floors_met": bool(floors_ok),
        "per_class": per_class,
        "confusion_matrix": confusion_matrix(y_true, y_pred, labels=labels).tolist(),
    }
    if extra:
        out.update(extra)
    return out


def main():
    with open(COMP_DIR / "reproducibility_config.json", "r", encoding="utf-8") as f:
        cfg = json.load(f)

    unseen = set(pd.read_csv(BASE_DIR / cfg["unseen_creator_ids_file"])["channel_id"].astype(str).str.strip())
    tune_start = pd.Timestamp(cfg["date_splits_utc"]["tuning_start_inclusive"])
    ft_start = pd.Timestamp(cfg["date_splits_utc"]["final_test_start_inclusive"])

    videos = pd.read_csv(PROC_DIR / "processed_videos.csv")
    videos["published_dt"] = pd.to_datetime(videos["published_at"], utc=True, errors="coerce")
    is_unseen = videos["channel_id"].astype(str).str.strip().isin(unseen)

    # STRICT: drop final_test immediately
    videos = videos[videos["published_dt"] < ft_start].copy()
    train_df = videos[(~is_unseen.loc[videos.index]) & (videos["published_dt"] < tune_start)].copy()
    tune_df = videos[(~is_unseen.loc[videos.index]) & (videos["published_dt"] >= tune_start)].copy()

    X_tr = build_feature_df(train_df)
    X_tu = build_feature_df(tune_df)
    y_tr = train_df["domain"].astype(str)
    y_tu = tune_df["domain"].astype(str).values
    labels = sorted(y_tr.unique().tolist())
    w_sqrt = sqrt_class_weights(y_tr)

    print(f"TRAIN_N={len(train_df)} | TUNE_N={len(tune_df)} | FINAL_TEST_ACCESSED=False")
    print(f"SQRT_WEIGHTS: " + ", ".join(f"{k}:{v:.2f}" for k, v in sorted(w_sqrt.items())))

    # 1. Existing P1 classifier (loaded read-only)
    clf_p1 = joblib.load(MODEL_DIR / "content_classifier_p1.joblib")
    candidates = {}

    # Helper factories
    def make_text_pipe(ngram=(1, 1), min_df=3, max_feat=6000, cw=None, C=1.0):
        return Pipeline([
            ("tfidf", TfidfVectorizer(max_features=max_feat, ngram_range=ngram, min_df=min_df, stop_words="english", sublinear_tf=True)),
            ("logreg", LogisticRegression(max_iter=600, C=C, class_weight=cw, random_state=42)),
        ])

    def make_rich_pipe(cw=None, C=1.0):
        pre = ColumnTransformer([
            ("text", TfidfVectorizer(max_features=12000, ngram_range=(1, 2), min_df=5, stop_words="english", sublinear_tf=True), "text"),
            ("tags", TfidfVectorizer(max_features=1500, token_pattern=r"#[a-z0-9_]+", min_df=2, sublinear_tf=True), "hashtags"),
            ("num", StandardScaler(), ["has_description", "title_len_log", "desc_len_log", "hashtag_count", "is_short"]),
        ])
        return Pipeline([
            ("pre", pre),
            ("logreg", LogisticRegression(max_iter=800, C=C, class_weight=cw, random_state=42)),
        ])

    results = []
    # Eval 1: P1 baseline
    res_p1 = eval_predictions("01_p1_balanced_unigram", y_tu, clf_p1.predict(X_tu["text"]), labels)
    results.append(res_p1)
    candidates["01_p1_balanced_unigram"] = (clf_p1, X_tu["text"])

    specs = [
        ("02_unweighted_unigram", make_text_pipe(ngram=(1, 1), min_df=3, max_feat=6000, cw=None, C=1.0), False),
        ("03_sqrt_weight_unigram", make_text_pipe(ngram=(1, 1), min_df=3, max_feat=6000, cw=w_sqrt, C=1.0), False),
        ("04a_tfidf_1_2gram_min5_unweighted", make_text_pipe(ngram=(1, 2), min_df=5, max_feat=12000, cw=None, C=1.0), False),
        ("04b_tfidf_1_2gram_min5_sqrt", make_text_pipe(ngram=(1, 2), min_df=5, max_feat=12000, cw=w_sqrt, C=1.0), False),
        ("04c_tfidf_1_2gram_min5_sqrt_C2", make_text_pipe(ngram=(1, 2), min_df=5, max_feat=12000, cw=w_sqrt, C=2.0), False),
        ("05a_rich_desc_hashtag_unweighted", make_rich_pipe(cw=None, C=1.0), True),
        ("05b_rich_desc_hashtag_sqrt", make_rich_pipe(cw=w_sqrt, C=1.0), True),
        ("05c_rich_desc_hashtag_sqrt_C2", make_rich_pipe(cw=w_sqrt, C=2.0), True),
    ]

    for name, pipe, use_df in specs:
        Xtr_in = X_tr if use_df else X_tr["text"]
        Xtu_in = X_tu if use_df else X_tu["text"]
        pipe.fit(Xtr_in, y_tr)
        yp = pipe.predict(Xtu_in)
        res = eval_predictions(name, y_tu, yp, labels)
        results.append(res)
        candidates[name] = (pipe, Xtu_in)

    print("\n=== FULL-COVERAGE CANDIDATES (TUNING, NO FINAL_TEST) ===")
    print(f"{'Candidate':36s} {'Acc':>6s} {'MacP':>6s} {'MacR':>6s} {'MacF1':>6s} {'BeaP':>6s} {'LifP':>6s} {'EntP':>6s} {'EduR':>6s} {'FitR':>6s} {'GamR':>6s} {'Floors':>6s}")
    for r in results:
        fp = r["focus_precision"]
        pr = r["protected_recall"]
        print(
            f"{r['name']:36s} {r['accuracy']:6.3f} {r['macro_precision']:6.3f} {r['macro_recall']:6.3f} {r['macro_f1']:6.3f} "
            f"{fp['Beauty']:6.3f} {fp['Lifestyle']:6.3f} {fp['Entertainment']:6.3f} "
            f"{pr['Education']:6.3f} {pr['Fitness']:6.3f} {pr['Gaming']:6.3f} {str(r['protected_floors_met']):>6s}"
        )

    # Pick best full-coverage model meeting floors by macro_f1 (fallback: overall best macro_f1)
    eligible = [r for r in results if r["protected_floors_met"]]
    best_r = max(eligible, key=lambda r: r["macro_f1"]) if eligible else max(results, key=lambda r: r["macro_f1"])
    best_name = best_r["name"]
    best_clf, best_Xtu = candidates[best_name]
    print(f"\nBEST_FULL_COVERAGE={best_name} | macro_f1={best_r['macro_f1']} | floors_met={best_r['protected_floors_met']}")

    # 6. Confidence-gated abstention sweep on BOTH P1 baseline and best candidate
    abstention_results = {}
    for model_label in sorted(set(["01_p1_balanced_unigram", best_name])):
        clf_m, X_m = candidates[model_label]
        probs = clf_m.predict_proba(X_m)
        classes = np.array(clf_m.classes_)
        max_p = probs.max(axis=1)
        preds = classes[probs.argmax(axis=1)]
        sweep = []
        print(f"\n=== CONFIDENCE-GATED ABSTENTION: {model_label} ===")
        print(f"{'tau':>5s} {'Abst%':>7s} {'Cov':>5s} {'Acc':>6s} {'MacP':>6s} {'MacR':>6s} {'MacF1':>6s} {'BeaP':>6s} {'LifP':>6s} {'EntP':>6s} {'EduR':>6s} {'FitR':>6s} {'GamR':>6s} {'Floors':>6s}")
        for tau in [0.0, 0.25, 0.30, 0.35, 0.40, 0.45]:
            mask = max_p >= tau
            ab_pct = round(100.0 * (1.0 - float(mask.mean())), 2)
            r_ab = eval_predictions(
                f"{model_label}@tau={tau:.2f}",
                y_tu[mask],
                preds[mask],
                labels,
                extra={"tau": tau, "abstention_pct": ab_pct, "covered_n": int(mask.sum())},
            )
            sweep.append(r_ab)
            fp = r_ab["focus_precision"]
            pr = r_ab["protected_recall"]
            print(
                f"{tau:5.2f} {ab_pct:6.1f}% {int(mask.sum()):5d} {r_ab['accuracy']:6.3f} {r_ab['macro_precision']:6.3f} {r_ab['macro_recall']:6.3f} {r_ab['macro_f1']:6.3f} "
                f"{fp['Beauty']:6.3f} {fp['Lifestyle']:6.3f} {fp['Entertainment']:6.3f} "
                f"{pr['Education']:6.3f} {pr['Fitness']:6.3f} {pr['Gaming']:6.3f} {str(r_ab['protected_floors_met']):>6s}"
            )
        abstention_results[model_label] = sweep

    # Sample false positives & negatives for best model on Beauty/Lifestyle
    best_preds = best_clf.predict(best_Xtu)
    err_df = tune_df.copy()
    err_df["pred"] = best_preds
    print(f"\n=== SAMPLE FALSE POSITIVES INTO Beauty/Lifestyle ({best_name}) ===")
    fp_bl = err_df[(err_df["pred"].isin(["Beauty", "Lifestyle"])) & (~err_df["domain"].isin(["Beauty", "Lifestyle"]))]
    print(f"Total FP into Beauty/Lifestyle: {len(fp_bl)}")
    for _, row in fp_bl.head(6).iterrows():
        print(f"  true={row['domain']:13s} pred={row['pred']:9s} | has_desc={int(bool(str(row['description_clean'] or '').strip()))} | {str(row['title_clean'])[:65]}")

    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump({
            "split": "training_to_tuning_only",
            "final_test_accessed": False,
            "train_n": len(train_df),
            "tune_n": len(tune_df),
            "labels": labels,
            "protected_floors": PROTECTED_FLOORS,
            "full_coverage_results": results,
            "best_full_coverage": best_name,
            "abstention_sweeps": abstention_results,
        }, f, indent=2)
    print(f"\nSaved: {OUT_JSON}")


if __name__ == "__main__":
    main()
