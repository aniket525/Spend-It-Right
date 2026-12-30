import pandas as pd


FILE_PATH = "data/raw/youtube_videos_latest40.csv"
AVG_DAYS_PER_MONTH = 30.4375


def main() -> None:
    df = pd.read_csv(FILE_PATH)
    df["published_at"] = pd.to_datetime(df["published_at"], utc=True, errors="coerce")
    valid_df = df.dropna(subset=["published_at"])

    print("\nYOUTUBE LATEST 40 VIDEOS - DATE COVERAGE REPORT")
    print("=" * 70)
    print(f"File: {FILE_PATH}")

    for (channel_id, creator_name), group in valid_df.groupby(["channel_id", "creator_name"], sort=False):
        latest_date = group["published_at"].max()
        oldest_date = group["published_at"].min()
        total_days = (latest_date - oldest_date).days
        approx_months = round(total_days / AVG_DAYS_PER_MONTH, 2)
        covers_12_months = total_days >= 365

        print(f"\nCreator: {creator_name} ({channel_id})")
        print(f"  1. Latest video publication date : {latest_date.isoformat()}")
        print(f"  2. Oldest video publication date : {oldest_date.isoformat()}")
        print(f"  3. Total days between dates      : {total_days} days")
        print(f"  4. Approximate months covered    : {approx_months} months")
        print(f"  5. Covers at least 12 months?    : {'YES' if covers_12_months else 'NO'}")

    overall_oldest = valid_df["published_at"].min()
    overall_latest = valid_df["published_at"].max()
    overall_days = (overall_latest - overall_oldest).days
    overall_months = round(overall_days / AVG_DAYS_PER_MONTH, 2)

    print("\n" + "=" * 70)
    print("OVERALL DATASET DATE RANGE")
    print("=" * 70)
    print(f"  Oldest video : {overall_oldest.isoformat()}")
    print(f"  Latest video : {overall_latest.isoformat()}")
    print(f"  Total span   : {overall_days} days (~{overall_months} months)")
    print("=" * 70)


if __name__ == "__main__":
    main()
