import pandas as pd
import numpy as np
from pathlib import Path

# Project paths
BASE_DIR = Path(__file__).resolve().parent.parent

INPUT_FILE = BASE_DIR / "data" / "raw" / "master_youtube_videos.csv"
OUTPUT_FILE = BASE_DIR / "data" / "processed" / "cleaned_videos.csv"

# Prevent accidental overwriting
if OUTPUT_FILE.exists():
    raise FileExistsError(
        "cleaned_videos.csv already exists. Rename or remove it before running again."
    )

print("Loading master video dataset...")

df = pd.read_csv(INPUT_FILE)

print("Original records:", len(df))

# Clean text columns
text_columns = ["creator_name", "domain", "title", "description"]

for column in text_columns:
    df[column] = df[column].fillna("").astype(str).str.strip()

# Record which descriptions were missing
df["description_missing"] = df["description"].eq("")

# Convert numeric columns
numeric_columns = ["views", "likes", "comments", "video_sequence"]

for column in numeric_columns:
    df[column] = pd.to_numeric(df[column], errors="coerce")
    df[column] = df[column].fillna(0).clip(lower=0).astype(int)

# Convert dates
df["published_at"] = pd.to_datetime(
    df["published_at"], errors="coerce", utc=True
)

df["collected_at"] = pd.to_datetime(
    df["collected_at"], errors="coerce", utc=True
)

# Calculate video age in days
df["video_age_days"] = (
    df["collected_at"] - df["published_at"]
).dt.total_seconds() / 86400

# Remove negative video ages caused by invalid dates
df.loc[df["video_age_days"] < 0, "video_age_days"] = np.nan

# Calculate engagement features
df["total_engagement"] = df["likes"] + df["comments"]

df["engagement_rate"] = np.where(
    df["views"] > 0,
    df["total_engagement"] / df["views"],
    0
)

df["like_rate"] = np.where(
    df["views"] > 0,
    df["likes"] / df["views"],
    0
)

df["comment_rate"] = np.where(
    df["views"] > 0,
    df["comments"] / df["views"],
    0
)

# Log transformations for highly skewed numbers
df["log_views"] = np.log1p(df["views"])
df["log_likes"] = np.log1p(df["likes"])
df["log_comments"] = np.log1p(df["comments"])

# Sort videos by creator and sequence
df = df.sort_values(
    by=["creator_name", "video_sequence"]
).reset_index(drop=True)

# Save processed dataset
OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
df.to_csv(OUTPUT_FILE, index=False)

print("\nPREPROCESSING COMPLETED")
print("Total records:", len(df))
print("Unique creators:", df["creator_name"].nunique())
print("Total columns:", len(df.columns))
print("Missing descriptions:", df["description_missing"].sum())
print("Missing video ages:", df["video_age_days"].isna().sum())
print("Saved to:", OUTPUT_FILE)