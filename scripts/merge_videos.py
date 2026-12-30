import pandas as pd
from pathlib import Path

file1 = Path("data/raw/youtube_videos_latest40.csv")
file2 = Path("data/raw/youtube_videos_remaining65.csv")

output = Path("data/raw/master_youtube_videos.csv")

# Protect existing master dataset
if output.exists():
    raise FileExistsError(f"{output} already exists. Not overwriting.")

print("Loading video datasets...")

df1 = pd.read_csv(file1)
df2 = pd.read_csv(file2)

print("Original dataset:", len(df1))
print("Remaining creators dataset:", len(df2))

# Combine both datasets
merged = pd.concat([df1, df2], ignore_index=True)

# Check duplicate video IDs
duplicates = merged["video_id"].duplicated().sum()

if duplicates > 0:
    raise ValueError(f"Found {duplicates} duplicate video IDs. Merge stopped.")

# Sort by creator and video sequence
merged = merged.sort_values(
    ["creator_name", "video_sequence"]
).reset_index(drop=True)

# Save master dataset
merged.to_csv(output, index=False)

print("\nMASTER VIDEO DATASET")
print("=" * 40)
print("Total videos:", len(merged))
print("Unique creators:", merged["channel_id"].nunique())
print("Unique domains:", merged["domain"].nunique())
print("Duplicate videos:", duplicates)
print("Saved to:", output)