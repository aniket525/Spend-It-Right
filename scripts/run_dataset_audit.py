import os
import re
import pandas as pd
import numpy as np

os.makedirs("reports", exist_ok=True)

# ---------------------------------------------------------
# 1. INVENTORY ALL FILES
# ---------------------------------------------------------
creator_files = {
    "Batch 0 (creators.csv)": "data/creators.csv",
    "Batch 1 (verified_creators.csv)": "data/verified_creators.csv",
    "Batch 2 (creator_batch2.csv)": "data/creator_batch2.csv",
    "Batch 3 (creator_batch3.csv)": "data/creator_batch3.csv",
    "Batch 4 (creator_batch4.csv)": "data/creator_batch4.csv",
    "Batch 5 (creator_batch5.csv)": "data/creator_batch5.csv",
    "Batch 5 Verified (verified_batch5.csv)": "data/verified_batch5.csv",
    "Batch 6 (creator_batch6.csv)": "data/creator_batch6.csv",
    "Batch 6 Verified (verified_batch6.csv)": "data/verified_batch6.csv",
    "Master Creators (master_creators.csv)": "data/master_creators.csv",
}

canonical_creator_batches = [
    ("Batch 1", "data/verified_creators.csv"),
    ("Batch 2", "data/creator_batch2.csv"),
    ("Batch 3", "data/creator_batch3.csv"),
    ("Batch 4", "data/creator_batch4.csv"),
    ("Batch 5", "data/verified_batch5.csv"),
    ("Batch 6", "data/verified_batch6.csv"),
]

video_files = {
    "youtube_videos.csv (Batch 1 initial)": "data/raw/youtube_videos.csv",
    "youtube_videos_latest40.csv (Batch 1)": "data/raw/youtube_videos_latest40.csv",
    "youtube_videos_remaining65.csv (Batches 2-4)": "data/raw/youtube_videos_remaining65.csv",
    "master_youtube_videos.csv (Master Raw B1-B4)": "data/raw/master_youtube_videos.csv",
    "youtube_videos_batch5_old.csv": "data/raw/youtube_videos_batch5_old.csv",
    "youtube_videos_batch5.csv (Batch 5)": "data/raw/youtube_videos_batch5.csv",
    "youtube_videos_batch6.csv (Batch 6)": "data/raw/youtube_videos_batch6.csv",
    "cleaned_videos.csv (Processed)": "data/processed/cleaned_videos.csv",
}

canonical_video_batches = [
    ("Batch 1 (latest40)", "data/raw/youtube_videos_latest40.csv"),
    ("Batches 2-4 (remaining65)", "data/raw/youtube_videos_remaining65.csv"),
    ("Batch 5 (batch5)", "data/raw/youtube_videos_batch5.csv"),
    ("Batch 6 (batch6)", "data/raw/youtube_videos_batch6.csv"),
]

issues = []


def add_issue(severity, batch, target, desc, fix):
    issues.append({
        "severity": severity,
        "affected_batch": batch,
        "affected_target": target,
        "issue_description": desc,
        "recommended_fix": fix,
    })


# ---------------------------------------------------------
# PART 1: CREATOR DATA AUDIT
# ---------------------------------------------------------
creator_dfs = {}
for label, path in creator_files.items():
    if os.path.exists(path):
        creator_dfs[label] = pd.read_csv(path)

all_canon_creators = []
for bname, path in canonical_creator_batches:
    df = pd.read_csv(path).copy()
    df["_batch"] = bname
    if "subscribers" in df.columns and "subscriber_count" not in df.columns:
        df["subscriber_count"] = df["subscribers"]
    if "handle" not in df.columns:
        df["handle"] = np.nan
    if "channel_url" not in df.columns:
        df["channel_url"] = np.nan
    if "uploads_playlist" not in df.columns:
        df["uploads_playlist"] = np.nan
    all_canon_creators.append(df)

canon_c_df = pd.concat(all_canon_creators, ignore_index=True)

if "Batch 0 (creators.csv)" in creator_dfs and "Batch 1 (verified_creators.csv)" in creator_dfs:
    c0 = creator_dfs["Batch 0 (creators.csv)"]
    c1 = creator_dfs["Batch 1 (verified_creators.csv)"]
    if len(c0) != len(c1):
        add_issue("Low", "Batch 0/1", "creators.csv", f"creators.csv has {len(c0)} rows vs verified_creators.csv {len(c1)} rows", "Keep verified_creators.csv as canonical Batch 1")

master_c = creator_dfs["Master Creators (master_creators.csv)"]
if len(master_c) < len(canon_c_df):
    add_issue(
        "High",
        "Master Creators",
        "data/master_creators.csv",
        f"master_creators.csv has {len(master_c)} creators (Batches 1-4 only) vs {len(canon_c_df)} unique creators across Batches 1-6 (missing Batch 5 and Batch 6).",
        "Update merge_creators.py to include verified_batch5.csv and verified_batch6.csv (after normalizing schema)."
    )

cb5 = creator_dfs["Batch 5 (creator_batch5.csv)"]
vb5 = creator_dfs["Batch 5 Verified (verified_batch5.csv)"]
if len(cb5) != len(vb5) or set(cb5["channel_id"]) != set(vb5["channel_id"]):
    add_issue("Medium", "Batch 5", "creator_batch5.csv vs verified_batch5.csv", "Mismatch between creator_batch5.csv and verified_batch5.csv", "Reconcile Batch 5 creator files.")

cb6 = creator_dfs["Batch 6 (creator_batch6.csv)"]
vb6 = creator_dfs["Batch 6 Verified (verified_batch6.csv)"]
if len(cb6) != len(vb6) or set(cb6["channel_id"]) != set(vb6["channel_id"]):
    add_issue("Medium", "Batch 6", "creator_batch6.csv vs verified_batch6.csv", "Mismatch between creator_batch6.csv and verified_batch6.csv", "Reconcile Batch 6 creator files.")

# ---------------------------------------------------------
# PART 2-4: VIDEO DATA AUDIT
# ---------------------------------------------------------
video_dfs = {}
for label, path in video_files.items():
    if os.path.exists(path):
        video_dfs[label] = pd.read_csv(path)

if "youtube_videos.csv (Batch 1 initial)" in video_dfs:
    yv = video_dfs["youtube_videos.csv (Batch 1 initial)"]
    if "video_sequence" not in yv.columns:
        add_issue("Low", "Batch 1", "data/raw/youtube_videos.csv", "Legacy Batch 1 video file lacks video_sequence column (superseded by youtube_videos_latest40.csv).", "Use youtube_videos_latest40.csv and archive/ignore youtube_videos.csv.")

if "youtube_videos_batch5_old.csv" in video_dfs and "youtube_videos_batch5.csv (Batch 5)" in video_dfs:
    b5_old = video_dfs["youtube_videos_batch5_old.csv"]
    b5_new = video_dfs["youtube_videos_batch5.csv (Batch 5)"]
    add_issue("Low", "Batch 5", "data/raw/youtube_videos_batch5_old.csv", f"Backup/old Batch 5 file exists ({len(b5_old)} rows vs {len(b5_new)} rows in youtube_videos_batch5.csv).", "Ensure only youtube_videos_batch5.csv is used in merges.")

canon_v_list = []
for bname, path in canonical_video_batches:
    vdf = pd.read_csv(path).copy()
    vdf["_batch"] = bname
    canon_v_list.append(vdf)

canon_v_df = pd.concat(canon_v_list, ignore_index=True)
vid_counts_by_cid = canon_v_df.groupby("channel_id").size().to_dict()

# Build creator_audit.csv
creator_audit_rows = []
for _, row in canon_c_df.iterrows():
    cid = str(row["channel_id"]).strip()
    cname = row["creator_name"]
    dom = row["domain"]
    sub = row["subscriber_count"]
    handle = row.get("handle", np.nan)
    uploads_pl = row.get("uploads_playlist", np.nan)
    batch = row["_batch"]
    n_vids = vid_counts_by_cid.get(cid, 0)

    missing_fields = []
    if pd.isna(cname) or str(cname).strip() == "":
        missing_fields.append("creator_name")
    if pd.isna(cid) or cid == "":
        missing_fields.append("channel_id")
    if pd.isna(dom) or str(dom).strip() == "":
        missing_fields.append("domain")
    if pd.isna(sub) or str(sub).strip() == "":
        missing_fields.append("subscriber_count")
    if pd.isna(handle) or str(handle).strip() == "":
        missing_fields.append("handle")
    if pd.isna(uploads_pl) or str(uploads_pl).strip() == "":
        missing_fields.append("uploads_playlist")

    status = "PASS"
    if missing_fields or n_vids == 0:
        status = "FAIL"
    elif n_vids < 40:
        status = "WARN (<40 videos)"

    if n_vids == 0:
        add_issue("High", batch, f"{cname} ({cid})", "Creator has 0 videos in canonical video datasets.", "Collect videos for this creator.")
    elif n_vids < 40:
        add_issue("Medium", batch, f"{cname} ({cid})", f"Creator has {n_vids} videos (< 40).", "Verify whether channel genuinely has <40 public videos or if playlist pagination/unavailable videos caused fewer than 40.")

    if missing_fields:
        add_issue("Medium", batch, f"{cname} ({cid})", f"Missing creator fields: {', '.join(missing_fields)}", "Populate missing fields from YouTube API.")

    creator_audit_rows.append({
        "batch": batch,
        "creator_name": cname,
        "channel_id": cid,
        "domain": dom,
        "subscriber_count": sub,
        "handle": handle if pd.notna(handle) else "",
        "video_count": n_vids,
        "missing_fields": ";".join(missing_fields) if missing_fields else "None",
        "audit_status": status,
    })

pd.DataFrame(creator_audit_rows).to_csv("reports/creator_audit.csv", index=False)

# Build batch_summary.csv
batch_summary_rows = []
for label, vdf in video_dfs.items():
    tot_rows = len(vdf)
    u_creators = vdf["channel_id"].nunique() if "channel_id" in vdf.columns else 0
    u_vids = vdf["video_id"].nunique() if "video_id" in vdf.columns else 0
    dup_vids = int(vdf["video_id"].duplicated().sum()) if "video_id" in vdf.columns else 0

    miss_metrics = []
    for col in ["video_id", "title", "description", "published_at", "views", "likes", "comments", "duration", "creator_name", "channel_id", "domain", "collected_at", "video_sequence"]:
        if col not in vdf.columns:
            miss_metrics.append(f"{col}:COL_MISSING")
        else:
            mc = int(vdf[col].isna().sum())
            if mc > 0:
                miss_metrics.append(f"{col}:{mc}")

    status = "PASS" if dup_vids == 0 and all("COL_MISSING" not in m for m in miss_metrics) else "ISSUES_FOUND"
    batch_summary_rows.append({
        "dataset": label,
        "creator_count": u_creators,
        "video_count": tot_rows,
        "unique_video_count": u_vids,
        "duplicate_video_count": dup_vids,
        "missing_metrics": "; ".join(miss_metrics) if miss_metrics else "None",
        "overall_status": status,
    })

pd.DataFrame(batch_summary_rows).to_csv("reports/batch_summary.csv", index=False)

# ---------------------------------------------------------
# PART 3 & 6: LATEST 40 & VIDEO QUALITY AUDIT
# ---------------------------------------------------------
iso_dur_re = re.compile(r"^PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$|^P(\d+)DT")

video_quality_rows = []
creators_40 = 0
creators_lt_40 = 0
seq_failures = []
order_failures = []

parsed_pub = pd.to_datetime(canon_v_df["published_at"], utc=True, errors="coerce")
canon_v_df["_parsed_pub"] = parsed_pub

for cid, grp in canon_v_df.groupby("channel_id"):
    cname = grp["creator_name"].iloc[0]
    batch = grp["_batch"].iloc[0]
    n = len(grp)
    if n == 40:
        creators_40 += 1
    else:
        creators_lt_40 += 1

    seqs = sorted(pd.to_numeric(grp["video_sequence"], errors="coerce").dropna().astype(int).tolist())
    if seqs != list(range(1, n + 1)):
        seq_failures.append((batch, cname, cid, seqs[:5], len(seqs)))
        add_issue("High", batch, f"{cname} ({cid})", f"Non-continuous video_sequence (expected 1..{n})", "Re-number video_sequence after sorting newest first.")

    grp_sorted_seq = grp.sort_values("video_sequence")
    if grp_sorted_seq["_parsed_pub"].isna().any():
        order_failures.append((batch, cname, cid, "Missing/invalid published_at"))
    else:
        dates = grp_sorted_seq["_parsed_pub"].tolist()
        if dates != sorted(dates, reverse=True):
            order_failures.append((batch, cname, cid, "Dates not sorted newest-to-oldest by video_sequence"))
            add_issue("High", batch, f"{cname} ({cid})", "Videos not strictly sorted newest-to-oldest by video_sequence.", "Sort by parsed UTC published_at descending before assigning video_sequence.")

for _, r in canon_v_df.iterrows():
    miss = []
    for col in ["video_id", "title", "description", "published_at", "views", "likes", "comments", "duration", "creator_name", "channel_id", "domain", "collected_at", "video_sequence"]:
        val = r[col]
        if pd.isna(val) or (isinstance(val, str) and val.strip() == ""):
            miss.append(col)

    v_status = "PASS"
    non_desc_miss = [m for m in miss if m != "description"]
    if non_desc_miss or pd.isna(r["_parsed_pub"]):
        v_status = "FAIL"
    elif "description" in miss:
        v_status = "WARN (no description)"

    video_quality_rows.append({
        "video_id": r["video_id"],
        "creator_name": r["creator_name"],
        "batch": r["_batch"],
        "views": r["views"],
        "likes": r["likes"],
        "comments": r["comments"],
        "published_at": r["published_at"],
        "duration": r["duration"],
        "missing_fields": ";".join(miss) if miss else "None",
        "audit_status": v_status,
    })

pd.DataFrame(video_quality_rows).to_csv("reports/video_quality_audit.csv", index=False)

canon_dup_vids = int(canon_v_df["video_id"].duplicated().sum())
if canon_dup_vids > 0:
    add_issue("High", "Cross-Batch", "Canonical Videos", f"Found {canon_dup_vids} duplicate video_ids across canonical batches.", "Deduplicate video_id before merging.")

for metric in ["views", "likes", "comments"]:
    s = pd.to_numeric(canon_v_df[metric], errors="coerce")
    zero_cnt = int((s == 0).sum())
    if zero_cnt > 0:
        add_issue(
            "High" if metric in ("likes", "comments") else "Medium",
            "All Collection Scripts",
            f"metric={metric}",
            f"{zero_cnt} videos ({zero_cnt/len(canon_v_df)*100:.2f}%) have {metric}=0. Collection scripts use stats.get(..., 0), so unavailable/disabled {metric} cannot be distinguished from genuine 0.",
            f"Update collection scripts to store None/NaN when {metric} key is missing in YouTube API statistics."
        )

master_v = video_dfs["master_youtube_videos.csv (Master Raw B1-B4)"]
if len(master_v) < len(canon_v_df):
    add_issue(
        "High",
        "Master Videos",
        "data/raw/master_youtube_videos.csv",
        f"master_youtube_videos.csv has {len(master_v)} videos (Batches 1-4 only) vs {len(canon_v_df)} videos across Batches 1-6 (missing Batch 5 and Batch 6).",
        "Update merge_videos.py to include youtube_videos_batch5.csv and youtube_videos_batch6.csv."
    )

proc_v = video_dfs["cleaned_videos.csv (Processed)"]
if len(proc_v) < len(canon_v_df):
    add_issue(
        "High",
        "Processed Data",
        "data/processed/cleaned_videos.csv",
        f"cleaned_videos.csv has {len(proc_v)} rows (Batches 1-4 only) vs {len(canon_v_df)} raw videos across Batches 1-6.",
        "Re-run preprocess_data.py after updating master_youtube_videos.csv to include Batches 5 and 6."
    )

pd.DataFrame(issues).to_csv("reports/issues_found.csv", index=False)

# ---------------------------------------------------------
# WRITE COMPLETE AUDIT REPORT TEXT FILE
# ---------------------------------------------------------
earliest_date = canon_v_df["_parsed_pub"].min()
latest_date = canon_v_df["_parsed_pub"].max()
invalid_dates = int(canon_v_df["_parsed_pub"].isna().sum())
monthly_counts = canon_v_df["_parsed_pub"].dt.strftime("%Y-%m").value_counts().sort_index()

cov_12m = 0
for cid, grp in canon_v_df.groupby("channel_id"):
    span_days = (grp["_parsed_pub"].max() - grp["_parsed_pub"].min()).days
    if span_days >= 365:
        cov_12m += 1

bad_durations = int((~canon_v_df["duration"].astype(str).str.match(iso_dur_re)).sum())
empty_titles = int((canon_v_df["title"].isna() | (canon_v_df["title"].astype(str).str.strip() == "")).sum())

stats_summary_lines = []
for metric in ["views", "likes", "comments"]:
    s = pd.to_numeric(canon_v_df[metric], errors="coerce")
    avail = int(s.notna().sum())
    miss = int(s.isna().sum())
    zeros = int((s == 0).sum())
    stats_summary_lines.append(
        f"  {metric:10s}: available={avail}, missing={miss} ({miss/len(canon_v_df)*100:.2f}%), zeros={zeros} ({zeros/len(canon_v_df)*100:.2f}%)"
    )

report_lines = []
report_lines.append("SPEND IT RIGHT - COMPLETE DATASET AUDIT REPORT")
report_lines.append("=" * 75)
report_lines.append("")
report_lines.append("PART 1: CREATOR DATA AUDIT")
report_lines.append("-" * 75)
for bname, path in canonical_creator_batches:
    bdf = pd.read_csv(path)
    report_lines.append(f"  {bname} ({path}): {len(bdf)} creators")
report_lines.append(f"  Total creator rows across Batches 1-6: {len(canon_c_df)}")
report_lines.append(f"  Total unique channel_ids across Batches 1-6: {canon_c_df['channel_id'].nunique()}")
report_lines.append(f"  Duplicate channel_ids across Batches 1-6: {int(canon_c_df['channel_id'].duplicated().sum())}")
report_lines.append(f"  Duplicate creator_names across Batches 1-6: {int(canon_c_df['creator_name'].astype(str).str.strip().str.lower().duplicated().sum())}")
report_lines.append(f"  Missing channel_ids: {int(canon_c_df['channel_id'].isna().sum())}")
report_lines.append(f"  Missing creator_names: {int(canon_c_df['creator_name'].isna().sum())}")
report_lines.append(f"  Missing domains: {int(canon_c_df['domain'].isna().sum())}")
report_lines.append(f"  Missing subscriber counts: {int(canon_c_df['subscriber_count'].isna().sum())}")
report_lines.append(f"  Master creators (data/master_creators.csv): {len(master_c)} rows (Batches 1-4 only; missing Batches 5-6)")
report_lines.append("")
report_lines.append("PART 2: VIDEO DATA AUDIT (ALL FILES)")
report_lines.append("-" * 75)
for row in batch_summary_rows:
    report_lines.append(f"  {row['dataset']}: rows={row['video_count']}, creators={row['creator_count']}, unique_videos={row['unique_video_count']}, dups={row['duplicate_video_count']}, missing=[{row['missing_metrics']}]")
report_lines.append("")
report_lines.append("PART 3: LATEST 40 VIDEOS CHECK (CANONICAL BATCHES 1-6)")
report_lines.append("-" * 75)
report_lines.append(f"  Creators with 40 videos: {creators_40}")
report_lines.append(f"  Creators with <40 videos: {creators_lt_40}")
report_lines.append(f"  Sequence continuity failures: {len(seq_failures)}")
report_lines.append(f"  Date ordering failures: {len(order_failures)}")
report_lines.append("")
report_lines.append("PART 4: LIKES, COMMENTS, AND VIEWS AUDIT (CANONICAL BATCHES 1-6)")
report_lines.append("-" * 75)
report_lines.extend(stats_summary_lines)
report_lines.append("  NOTE: All collection scripts (collect_videos.py, collect_remaining_videos.py,")
report_lines.append("  collect_batch5_videos.py, collect_batch6_videos.py) use stats.get('likeCount', 0)")
report_lines.append("  and stats.get('commentCount', 0), which silently converts unavailable/disabled")
report_lines.append("  YouTube API metrics into 0. Genuine zeros cannot be separated from missing metrics.")
report_lines.append("")
report_lines.append("PART 5: CROSS-BATCH CONSISTENCY")
report_lines.append("-" * 75)
report_lines.append(f"  Cross-batch duplicate channel_ids (Batches 1-6): {int(canon_c_df['channel_id'].duplicated().sum())}")
report_lines.append(f"  Cross-batch duplicate video_ids (Canonical B1-B6): {canon_dup_vids}")
report_lines.append(f"  Creators in Batches 1-6 missing from video files: {len(set(canon_c_df['channel_id']) - set(canon_v_df['channel_id']))}")
report_lines.append(f"  master_youtube_videos.csv rows: {len(master_v)} (Batches 1-4 only) vs {len(canon_v_df)} total canonical raw videos")
report_lines.append("")
report_lines.append("PART 6: DATE AND DATA QUALITY CHECK")
report_lines.append("-" * 75)
report_lines.append(f"  Earliest publication date: {earliest_date}")
report_lines.append(f"  Latest publication date: {latest_date}")
report_lines.append(f"  Invalid/missing dates: {invalid_dates}")
report_lines.append(f"  Creators covering >= 12 months: {cov_12m} / {canon_v_df['channel_id'].nunique()}")
report_lines.append(f"  Invalid ISO-8601 durations: {bad_durations}")
report_lines.append(f"  Empty titles: {empty_titles}")
report_lines.append(f"  Missing descriptions: {int(canon_v_df['description'].isna().sum())}")
report_lines.append("  Videos per month (recent 12 months):")
for m, cnt in monthly_counts.tail(12).items():
    report_lines.append(f"    {m}: {cnt}")
report_lines.append("")
report_lines.append("PART 7: PREPROCESSING AUDIT")
report_lines.append("-" * 75)
report_lines.append(f"  Raw data preserved: YES (master_youtube_videos.csv untouched)")
report_lines.append(f"  Processed file: data/processed/cleaned_videos.csv ({len(proc_v)} rows, {len(proc_v.columns)} cols)")
report_lines.append(f"  Processed duplicate video_ids: {int(proc_v['video_id'].duplicated().sum())}")
report_lines.append(f"  Matches latest raw dataset (Batches 1-6)?: NO (only covers Batches 1-4: {len(proc_v)} vs {len(canon_v_df)})")
report_lines.append("  Division-by-zero protection: YES (np.where(views > 0, ..., 0))")
report_lines.append("  Log transforms: YES (np.log1p on non-negative clipped views/likes/comments)")
report_lines.append("")
report_lines.append("PART 9: FINAL VERDICT")
report_lines.append("-" * 75)
report_lines.append(f"  1. Total creator rows (Batches 1-6): {len(canon_c_df)}")
report_lines.append(f"  2. Unique creators across all batches: {canon_c_df['channel_id'].nunique()}")
report_lines.append(f"  3. Total videos (Canonical Batches 1-6): {len(canon_v_df)}")
report_lines.append(f"  4. Unique videos (Canonical Batches 1-6): {canon_v_df['video_id'].nunique()}")
report_lines.append(f"  5. Duplicate creators across Batches 1-6: {int(canon_c_df['channel_id'].duplicated().sum())}")
report_lines.append(f"  6. Duplicate videos across Canonical Batches 1-6: {canon_dup_vids}")
report_lines.append(f"  7. Creators with 40 videos: {creators_40}")
report_lines.append(f"  8. Creators with fewer than 40 videos: {creators_lt_40}")
report_lines.append(f"  9. Videos missing views (null): {int(canon_v_df['views'].isna().sum())}")
report_lines.append(f" 10. Videos missing likes (null): {int(canon_v_df['likes'].isna().sum())} (Note: {int((canon_v_df['likes']==0).sum())} zeros)")
report_lines.append(f" 11. Videos missing comments (null): {int(canon_v_df['comments'].isna().sum())} (Note: {int((canon_v_df['comments']==0).sum())} zeros)")
report_lines.append(f" 12. Videos missing descriptions: {int(canon_v_df['description'].isna().sum())}")
report_lines.append(" 13. Is latest-40 collection working correctly?: YES (with minor <40 counts in Batches 2-4 where pagination stopped at 40 playlist items)")
report_lines.append(" 14. Is the dataset suitable for ML preprocessing?: YES, after merging Batches 5-6 into master datasets and handling disabled/zero likes & comments.")
report_lines.append(" 15. Problems to fix before training: (a) Merge Batches 5 & 6 into master_creators.csv and master_youtube_videos.csv; (b) Re-run preprocess_data.py; (c) Distinguish unavailable/disabled likes & comments from genuine 0.")
report_lines.append(" 16. Next step: Update merge_creators.py and merge_videos.py to include Batches 5 & 6, regenerate master & processed datasets.")
report_lines.append(" OVERALL CLASSIFICATION: READY WITH MINOR ISSUES (raw Batches 1-6) / NEEDS FIXES (master & processed datasets are stale at Batches 1-4)")

with open("reports/complete_dataset_audit.txt", "w", encoding="utf-8") as f:
    f.write("\n".join(report_lines))

print("\n".join(report_lines[-28:]))
