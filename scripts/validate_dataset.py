import pandas as pd

file = "data/raw/youtube_videos.csv"

df = pd.read_csv(file)

df["published_at"] = pd.to_datetime(
    df["published_at"], utc=True
)

df["collected_at"] = pd.to_datetime(
    df["collected_at"], utc=True
)

print("\nDATASET QUALITY REPORT")
print("=" * 55)

print("Total records:", len(df))
print("Unique creators:", df["channel_id"].nunique())
print("Unique videos:", df["video_id"].nunique())
print("Domains:", df["domain"].nunique())

print("\nVIDEOS PER CREATOR")
print(df.groupby("creator_name").size())

print("\nLATEST UPLOADS")
print(
    df.groupby("creator_name")["published_at"]
    .max()
)

print("\nOLDEST UPLOADS")
print(
    df.groupby("creator_name")["published_at"]
    .min()
)

print("\nMISSING VALUES")
print(df.isnull().sum())

print("\nDUPLICATE VIDEO IDs:", df["video_id"].duplicated().sum())

print("\nVIEW STATISTICS")
print(df["views"].describe())

print("\nLIKE STATISTICS")
print(df["likes"].describe())

print("\nDATA COLLECTION TIMESTAMP")
print(df["collected_at"].min())
print(df["collected_at"].max())

print("\nVALIDATION COMPLETED")