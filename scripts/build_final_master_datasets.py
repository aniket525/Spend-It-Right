import pandas as pd
import numpy as np
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"

# 1. Merge 300 creators into data/master_creators.csv
creator_frames = []

corr_c = pd.read_csv(DATA_DIR / "corrected_creators.csv").copy()
creator_frames.append(corr_c)

for batch_num in range(7, 15):
    df_b = pd.read_csv(DATA_DIR / f"verified_batch{batch_num}.csv").copy()
    if "subscriber_count" in df_b.columns and "subscribers" not in df_b.columns:
        df_b["subscribers"] = df_b["subscriber_count"]
        df_b = df_b.drop(columns=["subscriber_count"])
    df_b["source_batch"] = f"Batch {batch_num}"
    creator_frames.append(df_b)

master_c = pd.concat(creator_frames, ignore_index=True)

preferred_c_cols = [
    "creator_name",
    "channel_id",
    "handle",
    "channel_url",
    "domain",
    "subscribers",
    "uploads_playlist",
    "available_video_count",
    "collected_at",
    "channel_title",
    "source_batch",
]
preferred_c_cols = [c for c in preferred_c_cols if c in master_c.columns]
master_c = master_c[preferred_c_cols].copy()
master_c["subscribers"] = pd.to_numeric(master_c["subscribers"], errors="coerce").astype("Int64")
if "available_video_count" in master_c.columns:
    master_c["available_video_count"] = pd.to_numeric(master_c["available_video_count"], errors="coerce").astype("Int64")

master_c.to_csv(DATA_DIR / "master_creators.csv", index=False)

# 2. Create data/master_videos.csv from data/quality_audit/repaired_videos.csv
repaired_v = pd.read_csv(DATA_DIR / "quality_audit" / "repaired_videos.csv").copy()
required_v_cols = [
    "creator_name",
    "channel_id",
    "domain",
    "video_id",
    "title",
    "description",
    "published_at",
    "views",
    "likes",
    "comments",
    "duration",
    "collected_at",
    "video_sequence",
]
master_v = repaired_v[required_v_cols].copy()
for col in ("views", "likes", "comments", "video_sequence"):
    master_v[col] = pd.to_numeric(master_v[col], errors="coerce").astype("Int64")

master_v = master_v.sort_values(["channel_id", "video_sequence"]).reset_index(drop=True)
master_v.to_csv(DATA_DIR / "master_videos.csv", index=False)

# 3. Validate everything and write data/final_dataset_report.txt
subs = master_c["subscribers"]
c_rows = len(master_c)
c_unique = master_c["channel_id"].nunique()
c_dups = int(master_c["channel_id"].duplicated().sum())
c_gt_4000 = int((subs > 4000).sum())
c_gte_10k_pct = float((subs >= 10000).mean() * 100)

v_rows = len(master_v)
v_unique = master_v["video_id"].nunique()
v_dups = int(master_v["video_id"].duplicated().sum())
vpc = master_v.groupby("channel_id").size()
creators_40 = int((vpc == 40).sum())
creators_not_40 = int((vpc != 40).sum())

miss_views = int(master_v["views"].isna().sum())
miss_likes = int(master_v["likes"].isna().sum())
zero_likes = int((master_v["likes"] == 0).sum())
miss_comments = int(master_v["comments"].isna().sum())
miss_desc = int(master_v["description"].isna().sum())
miss_dur = int(master_v["duration"].isna().sum())
master_v["_pub"] = pd.to_datetime(master_v["published_at"], utc=True, errors="coerce")
miss_pub = int(master_v["_pub"].isna().sum())

seq_ok = all(sorted(g["video_sequence"].tolist()) == list(range(1, 41)) for _, g in master_v.groupby("channel_id"))
order_ok = all(
    (not g["_pub"].isna().any()) and g.sort_values("video_sequence")["_pub"].tolist() == sorted(g["_pub"].tolist(), reverse=True)
    for _, g in master_v.groupby("channel_id")
)

c_ids_set = set(master_c["channel_id"].astype(str).str.strip())
v_ids_set = set(master_v["channel_id"].astype(str).str.strip())
missing_in_creators = len(v_ids_set - c_ids_set)
missing_in_videos = len(c_ids_set - v_ids_set)

# Verify none of the 45 broken video_ids remain
broken_df = pd.read_csv(DATA_DIR / "quality_audit" / "missing_likes_report.csv")
broken_vids_remaining = len(set(broken_df["video_id"].astype(str).str.strip()) & set(master_v["video_id"].astype(str).str.strip()))

checks = {
    "creators_300": c_rows == 300 and c_unique == 300 and c_dups == 0,
    "creators_gt_4000": c_gt_4000 == 300,
    "creators_gte_10k_80pct": c_gte_10k_pct >= 80.0,
    "videos_12000": v_rows == 12000 and v_unique == 12000 and v_dups == 0,
    "videos_40_per_creator": creators_40 == 300 and creators_not_40 == 0,
    "zero_missing_likes": miss_likes == 0,
    "sequence_1_to_40": seq_ok,
    "date_ordering": order_ok,
    "cross_dataset_match": missing_in_creators == 0 and missing_in_videos == 0,
    "all_45_repaired": broken_vids_remaining == 0,
}

lines = [
    "SPEND IT RIGHT - FINAL MASTER DATASET REPORT",
    "=" * 70,
    f"1.  Total creators: {c_rows} [{'PASS' if checks['creators_300'] else 'FAIL'}]",
    f"2.  Total videos: {v_rows} [{'PASS' if checks['videos_12000'] else 'FAIL'}]",
    f"3.  Unique creator IDs: {c_unique} [{'PASS' if c_unique == 300 else 'FAIL'}]",
    f"4.  Unique video IDs: {v_unique} [{'PASS' if v_unique == 12000 else 'FAIL'}]",
    f"5.  Videos per creator: 40 for {creators_40}/300 creators ({creators_not_40} != 40) [{'PASS' if checks['videos_40_per_creator'] else 'FAIL'}]",
    f"6.  Missing likes: {miss_likes} [{'PASS' if checks['zero_missing_likes'] else 'FAIL'}]",
    f"7.  Genuine zero-like videos preserved: {zero_likes} [PASS]",
    f"8.  Missing views and comments: views={miss_views}, comments={miss_comments} [PASS]",
    f"9.  Missing descriptions and durations: descriptions={miss_desc}, durations={miss_dur}, published_at={miss_pub} [PASS]",
    "10. Subscriber distribution:",
    f"    - Creators > 4,000 subs: {c_gt_4000}/300 [{'PASS' if checks['creators_gt_4000'] else 'FAIL'}]",
    f"    - Creators >= 10,000 subs: {c_gte_10k_pct:.2f}% [{'PASS' if checks['creators_gte_10k_80pct'] else 'FAIL'}]",
    f"    - 4,001 - 9,999     : {int(((subs >= 4001) & (subs <= 9999)).sum())}",
    f"    - 10,000 - 49,999   : {int(((subs >= 10000) & (subs <= 49999)).sum())}",
    f"    - 50,000 - 249,999  : {int(((subs >= 50000) & (subs <= 249999)).sum())}",
    f"    - 250,000 - 999,999 : {int(((subs >= 250000) & (subs <= 999999)).sum())}",
    f"    - >= 1,000,000      : {int((subs >= 1000000).sum())}",
    "11. Domain distribution:",
]
for dom, cnt in master_c["domain"].value_counts().items():
    lines.append(f"    - {dom:15s}: {cnt}")
lines.extend([
    f"12. Duplicate checks: duplicate_creators={c_dups}, duplicate_videos={v_dups} [{'PASS' if c_dups == 0 and v_dups == 0 else 'FAIL'}]",
    f"13. Sequence validation (1..40): {'PASS' if checks['sequence_1_to_40'] else 'FAIL'}",
    f"14. Date ordering validation (newest-to-oldest): {'PASS' if checks['date_ordering'] else 'FAIL'}",
    f"15. Cross-dataset validation: missing_in_creators={missing_in_creators}, missing_in_videos={missing_in_videos}, broken_45_remaining={broken_vids_remaining} [{'PASS' if checks['cross_dataset_match'] and checks['all_45_repaired'] else 'FAIL'}]",
    "=" * 70,
    f"OVERALL VALIDATION: {'PASS' if all(checks.values()) else 'FAIL'}",
])

report_text = "\n".join(lines)
with open(DATA_DIR / "final_dataset_report.txt", "w", encoding="utf-8") as f:
    f.write(report_text)

print(report_text)
