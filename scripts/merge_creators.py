import pandas as pd
from pathlib import Path

data_dir = Path("data")

files = [
    data_dir / "verified_creators.csv",
    data_dir / "creator_batch2.csv",
    data_dir / "creator_batch3.csv",
    data_dir / "creator_batch4.csv",
]

all_creators = []

for file in files:
    df = pd.read_csv(file)
    all_creators.append(df)
    print(f"Loaded {len(df)} creators from {file.name}")

merged = pd.concat(all_creators, ignore_index=True)

# Remove duplicate channels using channel ID
merged = merged.drop_duplicates(subset="channel_id", keep="first")

# Save master dataset
output = data_dir / "master_creators.csv"

if output.exists():
    raise FileExistsError(f"{output} already exists. Refusing to overwrite.")

merged.to_csv(output, index=False)

print("\nMASTER CREATOR DATASET")
print("----------------------")
print("Total unique creators:", len(merged))
print("Unique domains:", merged["domain"].nunique())
print("\nSubscriber distribution:")
print(merged["subscribers"].describe())
print("\nSaved to:", output)