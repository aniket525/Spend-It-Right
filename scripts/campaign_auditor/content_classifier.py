from pathlib import Path
import joblib
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score
from sklearn.pipeline import Pipeline


def train_and_evaluate_content_classifier(
    videos_df: pd.DataFrame,
    unseen_cids: set[str],
    tuning_start: pd.Timestamp,
    final_test_start: pd.Timestamp,
    final_test_end: pd.Timestamp,
    model_out_path: Path,
) -> pd.DataFrame:
    """
    Train domain/content classifier strictly on training_creator + training posts.
    Evaluate on tuning and final_test without leakage.
    """
    df = videos_df.copy()
    df["text"] = (df["title_clean"].fillna("") + " " + df["description_clean"].fillna("")).str.strip()
    is_unseen = df["channel_id"].astype(str).str.strip().isin(unseen_cids)

    train_df = df[(~is_unseen) & (df["published_dt"] < tuning_start)]
    tune_df = df[(~is_unseen) & (df["published_dt"] >= tuning_start) & (df["published_dt"] < final_test_start)]
    ft_df = df[(df["published_dt"] >= final_test_start) & (df["published_dt"] < final_test_end)]

    clf = Pipeline([
        ("tfidf", TfidfVectorizer(max_features=4000, ngram_range=(1, 2), min_df=2)),
        ("logreg", LogisticRegression(max_iter=500, C=2.0, random_state=42)),
    ])
    clf.fit(train_df["text"], train_df["domain"])
    joblib.dump(clf, model_out_path)

    rows = []
    for sname, sdf in [("Training", train_df), ("Tuning", tune_df), ("Final Test", ft_df)]:
        preds = clf.predict(sdf["text"])
        rows.append({
            "split": sname,
            "n_posts": len(sdf),
            "accuracy": round(float(accuracy_score(sdf["domain"], preds)), 4),
            "macro_f1": round(float(f1_score(sdf["domain"], preds, average="macro")), 4),
        })
    return pd.DataFrame(rows)
