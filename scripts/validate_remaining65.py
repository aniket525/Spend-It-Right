import pandas as pd

file = "data/raw/youtube_videos_remaining65.csv"
df = pd.read_csv(file)

print("\nDATASET VALIDATION")
print("=" * 45)

print("Total videos:", len(df))
print("Unique creators:", df["channel_id"].nunique())
print("Unique video IDs:", df["video_id"].nunique())

counts = df.groupby("channel_id").size()

print("\nCreators with exactly 40 videos:", (counts == 40).sum())
print("Creators with fewer than 40:", (counts < 40).sum())

sequence_check = df.groupby("channel_id")["video_sequence"].apply(
    lambda x: sorted(x.tolist()) == list(range(1, 41))
)

print("Correct video sequences:", sequence_check.sum())
print("Incorrect sequences:", (~sequence_check).sum())

print("\nMissing values:")
print(df[["creator_name", "channel_id", "video_id",
          "title", "published_at", "views", "likes"]].isnull().sum())

print("\nDuplicate video IDs:", df["video_id"].duplicated().sum())

print("\nValidation completed.")