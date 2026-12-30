import pandas as pd

file = "data/raw/master_youtube_videos.csv"

df = pd.read_csv(file)

print("\nMASTER DATASET INSPECTION")
print("=" * 50)

print("\n1. DATASET SIZE")
print("Rows:", df.shape[0])
print("Columns:", df.shape[1])

print("\n2. COLUMN NAMES")
print(df.columns.tolist())

print("\n3. DATA TYPES")
print(df.dtypes)

print("\n4. CREATOR DISTRIBUTION")
print(df.groupby("domain")["channel_id"].nunique())

print("\n5. VIDEO STATISTICS")
print(df[["views", "likes", "comments"]].describe())

print("\n6. MISSING VALUES")
print(df.isnull().sum())

print("\n7. DUPLICATE VIDEO IDS")
print(df["video_id"].duplicated().sum())

print("\n8. SAMPLE RECORDS")
print(df[[
    "creator_name",
    "domain",
    "title",
    "published_at",
    "views",
    "likes",
    "comments"
]].head(10).to_string(index=False))

print("\nINSPECTION COMPLETED")