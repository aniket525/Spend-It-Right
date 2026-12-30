import sys
import pandas as pd


FILE_PATH = "data/raw/youtube_videos_latest40.csv"
IMPORTANT_COLUMNS = [
    "creator_name",
    "channel_id",
    "domain",
    "video_id",
    "title",
    "published_at",
    "views",
    "likes",
    "comments",
    "duration",
    "collected_at",
    "video_sequence",
]


def record_check(results: list, name: str, passed: bool, detail: str) -> None:
    status = "PASS" if passed else "FAIL"
    results.append((name, passed, detail))
    print(f"[{status}] {name}: {detail}")


def main() -> int:
    df = pd.read_csv(FILE_PATH)
    results = []

    print("\nYOUTUBE LATEST 40 VIDEOS VALIDATION REPORT")
    print("=" * 65)
    print(f"File: {FILE_PATH}")

    # 1. Total number of videos
    total_videos = len(df)
    unique_creators = df["channel_id"].nunique() if "channel_id" in df.columns else 0
    expected_total = unique_creators * 40
    record_check(
        results,
        "1. Total number of videos",
        total_videos > 0 and total_videos == expected_total,
        f"{total_videos} videos (expected {expected_total} for {unique_creators} creators)",
    )

    # 2. Number of unique creators
    record_check(
        results,
        "2. Number of unique creators",
        unique_creators > 0,
        f"{unique_creators} unique creators",
    )

    # 3. Exactly 40 videos per creator
    creator_counts = df.groupby("channel_id").size()
    bad_counts = creator_counts[creator_counts != 40]
    record_check(
        results,
        "3. Exactly 40 videos per creator",
        len(bad_counts) == 0 and len(creator_counts) > 0,
        "All creators have 40 videos"
        if len(bad_counts) == 0
        else f"Mismatched counts: {bad_counts.to_dict()}",
    )

    # 4. video_sequence runs from 1 to 40 for each creator
    expected_seq = list(range(1, 41))
    seq_failures = []
    for channel_id, group in df.groupby("channel_id"):
        seqs = sorted(pd.to_numeric(group["video_sequence"], errors="coerce").dropna().astype(int).tolist())
        if seqs != expected_seq or len(group) != 40:
            name = group["creator_name"].iloc[0] if "creator_name" in group.columns else channel_id
            seq_failures.append(name)
    record_check(
        results,
        "4. video_sequence runs 1 to 40 per creator",
        len(seq_failures) == 0,
        "All creators have sequence 1..40"
        if len(seq_failures) == 0
        else f"Invalid sequence for: {seq_failures}",
    )

    # 9. Parse publication dates (used for checks 5 and 9)
    parsed_dates = pd.to_datetime(df["published_at"], utc=True, errors="coerce")
    invalid_dates = int(parsed_dates.isna().sum())

    # 5. Sequence 1 is newest video and sequence 40 is oldest
    order_failures = []
    df_with_dates = df.copy()
    df_with_dates["_parsed_published_at"] = parsed_dates
    for channel_id, group in df_with_dates.groupby("channel_id"):
        name = group["creator_name"].iloc[0] if "creator_name" in group.columns else channel_id
        if group["_parsed_published_at"].isna().any():
            order_failures.append(f"{name} (invalid dates)")
            continue
        seq1 = group[group["video_sequence"] == 1]["_parsed_published_at"]
        seq40 = group[group["video_sequence"] == 40]["_parsed_published_at"]
        if len(seq1) != 1 or len(seq40) != 1:
            order_failures.append(f"{name} (missing seq 1 or 40)")
            continue
        max_date = group["_parsed_published_at"].max()
        min_date = group["_parsed_published_at"].min()
        if seq1.iloc[0] != max_date or seq40.iloc[0] != min_date:
            order_failures.append(f"{name} (seq 1 != newest or seq 40 != oldest)")
    record_check(
        results,
        "5. Sequence 1 is newest and 40 is oldest",
        len(order_failures) == 0,
        "Newest=1 and Oldest=40 for all creators"
        if len(order_failures) == 0
        else f"Order failures: {order_failures}",
    )

    # 6. Video IDs are unique
    dup_count = int(df["video_id"].duplicated().sum())
    record_check(
        results,
        "6. Video IDs are unique",
        dup_count == 0,
        f"{df['video_id'].nunique()} unique IDs, {dup_count} duplicates",
    )

    # 7. Missing values in important columns
    missing_cols = {}
    for col in IMPORTANT_COLUMNS:
        if col not in df.columns:
            missing_cols[col] = "COLUMN MISSING"
        else:
            null_count = int(df[col].isna().sum())
            if null_count > 0:
                missing_cols[col] = null_count
    record_check(
        results,
        "7. Missing values in important columns",
        len(missing_cols) == 0,
        "No missing values in important columns"
        if len(missing_cols) == 0
        else f"Missing: {missing_cols}",
    )

    # 8. views, likes, comments are valid non-negative numbers
    metric_failures = {}
    for col in ["views", "likes", "comments"]:
        numeric_vals = pd.to_numeric(df[col], errors="coerce")
        invalid_count = int(numeric_vals.isna().sum())
        negative_count = int((numeric_vals < 0).sum())
        if invalid_count > 0 or negative_count > 0:
            metric_failures[col] = {"invalid": invalid_count, "negative": negative_count}
    record_check(
        results,
        "8. Valid non-negative views, likes, comments",
        len(metric_failures) == 0,
        "All views, likes, and comments are valid non-negative numbers"
        if len(metric_failures) == 0
        else f"Failures: {metric_failures}",
    )

    # 9. Publication dates are valid
    record_check(
        results,
        "9. Publication dates are valid",
        invalid_dates == 0,
        f"All {total_videos} publication dates are valid"
        if invalid_dates == 0
        else f"{invalid_dates} invalid publication dates",
    )

    passed_count = sum(1 for _, passed, _ in results if passed)
    total_checks = len(results)
    print("=" * 65)
    print(f"SUMMARY: {passed_count}/{total_checks} checks PASSED")
    print("=" * 65)

    return 0 if passed_count == total_checks else 1


if __name__ == "__main__":
    sys.exit(main())
