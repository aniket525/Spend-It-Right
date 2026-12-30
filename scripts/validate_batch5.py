import pandas as pd
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
FILE_PATH = BASE_DIR / "data" / "raw" / "youtube_videos_batch5.csv"

print("\nBATCH 5 DATASET VALIDATION")
print("=" * 50)

df = pd.read_csv(FILE_PATH)

# 1. Dataset size
print("\n1. DATASET SIZE")
print("Total videos:", len(df))
print("Total columns:", len(df.columns))

# 2. Creator count
print("\n2. CREATOR COUNT")
print("Unique creators:", df["creator_name"].nunique())

# 3. Videos per creator
print("\n3. VIDEOS PER CREATOR")
counts = df.groupby("creator_name").size().sort_values()

print(counts.to_string())

# 4. Creators with fewer than 40 videos
print("\n4. CREATORS WITH FEWER THAN 40 VIDEOS")
below_40 = counts[counts < 40]

if len(below_40) == 0:
    print("All creators have 40 videos.")
else:
    print(below_40.to_string())

# 5. Duplicate video IDs
print("\n5. DUPLICATE VIDEO CHECK")
duplicates = df["video_id"].duplicated().sum()
print("Duplicate video IDs:", duplicates)

# 6. Missing values
print("\n6. MISSING VALUES")
print(df.isnull().sum().to_string())

# 7. Domain distribution
print("\n7. DOMAIN DISTRIBUTION")
print(df["domain"].value_counts().to_string())

# 8. Video sequence validation
print("\n8. VIDEO SEQUENCE CHECK")

for creator, group in df.groupby("creator_name"):
    sequences = sorted(group["video_sequence"].tolist())

    if sequences != list(range(1, len(group) + 1)):
        print("Sequence issue:", creator)

print("\nVALIDATION COMPLETED")
print("=" * 50)