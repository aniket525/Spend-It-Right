import re
from pathlib import Path
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent.parent
VOCAB_PATH = BASE_DIR / "data" / "processed" / "trend_topic_vocabulary.csv"


def load_frozen_topics(vocab_path: Path = VOCAB_PATH) -> pd.DataFrame:
    """Load the 65 frozen topics from Stage 3B without modifying definitions."""
    df = pd.read_csv(vocab_path)
    required = {"topic_id", "topic_name", "topic_type", "keywords_or_phrases", "match_rule", "description"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"Frozen topic vocabulary missing columns: {missing}")
    return df


def build_topic_hit_matrix(videos_df: pd.DataFrame, topics_df: pd.DataFrame) -> dict[str, pd.Series]:
    """Deterministically map posts to frozen topics (multi-label allowed)."""
    text_combined = (
        videos_df["title_clean"].fillna("") + " " + videos_df["description_clean"].fillna("")
    ).str.strip()
    dom_lower = videos_df["domain"].fillna("").astype(str).str.strip().str.lower()

    hits = {}
    for _, row in topics_df.iterrows():
        tid = row["topic_id"]
        if row["topic_type"] == "domain":
            target_dom = str(row["keywords_or_phrases"]).strip().lower()
            hits[tid] = dom_lower == target_dom
        else:
            kws = [k.strip() for k in str(row["keywords_or_phrases"]).split("|") if k.strip()]
            patterns = []
            for k in kws:
                if k.startswith("#"):
                    patterns.append(r"(?<!\w)" + re.escape(k) + r"(?!\w)")
                else:
                    patterns.append(r"\b" + re.escape(k) + r"\b")
            combined_re = re.compile("|".join(patterns))
            hits[tid] = text_combined.str.contains(combined_re, regex=True)
    return hits
