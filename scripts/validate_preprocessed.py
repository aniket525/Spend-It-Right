import pandas as pd
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

FILE = BASE_DIR / "data" / "processed" / "cleaned_videos.csv"

print("Loading processed dataset...")

df = pd.read_csv(FILE)

print("\n1. DATASET SIZE")
print("Rows:", len(df))
print("Columns:", len(df.columns))

print("\n2. CREATOR CHECK")
print("Unique creators:", df["creator_name"].nunique())

print("\n3. DUPLICATE CHECK")
print("Duplicate video IDs:", df["video_id"].duplicated().sum())

print("\n4. MISSING VALUES")
print(df.isnull().sum())

print("\n5. NUMERIC FEATURE CHECK")
features = [
    "views",
    "likes",
    "comments",
    "total_engagement",
    "engagement_rate",
    "like_rate",
    "comment_rate",
    "log_views",
    "log_likes",
    "log_comments",
    "video_age_days"
]

print(df[features].describe())

print("\n6. VIDEO SEQUENCE CHECK")
sequence_counts = df.groupby("creator_name")["video_sequence"].count()

print("Creators with 40 videos:", (sequence_counts == 40).sum())
print("Creators with fewer than 40:", (sequence_counts < 40).sum())

print("\n7. DOMAIN DISTRIBUTION")
print(df["domain"].value_counts())

print("\nVALIDATION COMPLETED")