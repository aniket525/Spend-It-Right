import os
import pandas as pd
from pathlib import Path
from dotenv import load_dotenv
from googleapiclient.discovery import build

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

API_KEY = os.getenv("YOUTUBE_API_KEY")
if not API_KEY:
    raise ValueError("YouTube API key missing from .env")

youtube = build("youtube", "v3", developerKey=API_KEY)

AUDIT_DIR = BASE_DIR / "data" / "quality_audit"
AUDIT_DIR.mkdir(parents=True, exist_ok=True)

# 1. Load all 300 creators
creator_frames = []
corr_c = pd.read_csv(BASE_DIR / "data" / "corrected_creators.csv")
creator_frames.append(corr_c[["creator_name", "channel_id", "domain", "subscribers", "uploads_playlist", "handle", "channel_url"]])
for i in range(7, 15):
    df_c = pd.read_csv(BASE_DIR / "data" / f"verified_batch{i}.csv").copy()
    if "subscriber_count" in df_c.columns and "subscribers" not in df_c.columns:
        df_c["subscribers"] = df_c["subscriber_count"]
    creator_frames.append(df_c[["creator_name", "channel_id", "domain", "subscribers", "uploads_playlist", "handle", "channel_url"]])

all_creators = pd.concat(creator_frames, ignore_index=True)
playlist_by_cid = dict(zip(all_creators["channel_id"].astype(str).str.strip(), all_creators["uploads_playlist"].astype(str).str.strip()))

# 2. Load all 12,000 videos
video_sources = [("corrected_videos", BASE_DIR / "data" / "corrected_videos.csv")] + [
    (f"batch{i}", BASE_DIR / "data" / "raw" / f"youtube_videos_batch{i}.csv") for i in range(7, 15)
]

video_frames = []
for src, path in video_sources:
    vdf = pd.read_csv(path).copy()
    vdf["_source"] = src
    video_frames.append(vdf)

all_videos = pd.concat(video_frames, ignore_index=True)
all_videos["likes_num"] = pd.to_numeric(all_videos["likes"], errors="coerce")

# Identify missing/null/invalid likes
missing_mask = all_videos["likes_num"].isna() | (all_videos["likes_num"] < 0)
missing_df = all_videos[missing_mask].copy()

report_cols = ["_source", "video_id", "creator_name", "channel_id", "title", "published_at", "likes", "video_sequence"]
missing_df[report_cols].rename(columns={"_source": "source"}).to_csv(
    AUDIT_DIR / "missing_likes_report.csv", index=False
)

print(f"Discovered {len(missing_df)} videos with missing/invalid likes across {missing_df['channel_id'].nunique()} creators.")
print(missing_df.groupby(["_source", "creator_name", "channel_id"]).size().to_string())

# 3. Repair each affected creator
existing_all_vids = set(all_videos["video_id"].astype(str).str.strip())
affected_cids = missing_df["channel_id"].astype(str).str.strip().unique().tolist()

repair_logs = []
repaired_creator_frames = []
unrepairable_count = 0

for cid in affected_cids:
    c_grp = all_videos[all_videos["channel_id"].astype(str).str.strip() == cid].copy()
    c_valid = c_grp[~missing_mask.loc[c_grp.index]].copy()
    c_invalid = c_grp[missing_mask.loc[c_grp.index]].copy()

    cname = c_grp["creator_name"].iloc[0]
    domain = c_grp["domain"].iloc[0]
    playlist_id = playlist_by_cid.get(cid, "")
    needed = 40 - len(c_valid)

    kept_ids = set(c_valid["video_id"].astype(str).str.strip())
    replacements = []
    next_page_token = None
    checked_ids = set()

    if playlist_id and needed > 0:
        while len(replacements) < needed:
            resp = youtube.playlistItems().list(
                part="contentDetails",
                playlistId=playlist_id,
                maxResults=50,
                pageToken=next_page_token,
            ).execute()

            batch_ids = []
            for item in resp.get("items", []):
                vid = item.get("contentDetails", {}).get("videoId")
                if vid and vid not in checked_ids and vid not in kept_ids and vid not in existing_all_vids:
                    batch_ids.append(vid)
                    checked_ids.add(vid)

            for start in range(0, len(batch_ids), 50):
                sub_ids = batch_ids[start:start + 50]
                if not sub_ids:
                    continue
                details = youtube.videos().list(
                    part="snippet,statistics,contentDetails",
                    id=",".join(sub_ids),
                ).execute()
                for v in details.get("items", []):
                    snip = v.get("snippet", {})
                    stats = v.get("statistics", {})
                    if snip.get("channelId") != cid:
                        continue
                    raw_likes = stats.get("likeCount")
                    if raw_likes is None:
                        continue
                    raw_views = stats.get("viewCount")
                    raw_comments = stats.get("commentCount")
                    replacements.append({
                        "creator_name": cname,
                        "channel_id": cid,
                        "domain": domain,
                        "video_id": v["id"],
                        "title": snip.get("title", ""),
                        "description": snip.get("description", ""),
                        "published_at": snip.get("publishedAt", ""),
                        "views": int(raw_views) if raw_views is not None else None,
                        "likes": int(raw_likes),
                        "comments": int(raw_comments) if raw_comments is not None else None,
                        "duration": v.get("contentDetails", {}).get("duration", ""),
                        "collected_at": pd.Timestamp.now(tz="UTC").isoformat(),
                        "_source": c_grp["_source"].iloc[0],
                    })
                    existing_all_vids.add(v["id"])
                    if len(replacements) >= needed:
                        break
                if len(replacements) >= needed:
                    break

            next_page_token = resp.get("nextPageToken")
            if not next_page_token:
                break

    if len(replacements) < needed:
        unrepairable_count += (needed - len(replacements))

    combined_c = pd.concat([c_valid, pd.DataFrame(replacements)], ignore_index=True)
    combined_c = combined_c.sort_values("published_at", ascending=False).head(40).reset_index(drop=True)
    combined_c["video_sequence"] = range(1, len(combined_c) + 1)
    repaired_creator_frames.append(combined_c)

    repair_logs.append({
        "creator_name": cname,
        "channel_id": cid,
        "source": c_grp["_source"].iloc[0],
        "missing_likes_found": len(c_invalid),
        "replacements_needed": needed,
        "replacements_collected": len(replacements),
        "final_video_count": len(combined_c),
        "status": "REPAIRED" if len(combined_c) == 40 and combined_c["likes"].isna().sum() == 0 else "INCOMPLETE",
    })
    print(f"  [{repair_logs[-1]['status']}] {cname}: replaced {len(replacements)}/{needed} -> final={len(combined_c)}")

# Combine unaffected creators + repaired creators
unaffected_videos = all_videos[~all_videos["channel_id"].astype(str).str.strip().isin(affected_cids)].copy()
repaired_all = pd.concat([unaffected_videos] + repaired_creator_frames, ignore_index=True)

final_cols = [
    "creator_name", "channel_id", "domain", "video_id", "title", "description",
    "published_at", "views", "likes", "comments", "duration", "collected_at", "video_sequence"
]
repaired_out = repaired_all[final_cols].copy()
repaired_out.to_csv(AUDIT_DIR / "repaired_videos.csv", index=False)
pd.DataFrame(repair_logs).to_csv(AUDIT_DIR / "repair_report.csv", index=False)

# 4. Complete Dataset Audit on 300 creators & 12,000 repaired videos
print("\n" + "=" * 65)
print("COMPLETE DATASET AUDIT (POST-REPAIR)")
print("=" * 65)
subs = pd.to_numeric(all_creators["subscribers"], errors="coerce")
print(f"Total unique creators: {all_creators['channel_id'].nunique()} / {len(all_creators)}")
print(f"Creators > 4,000 subs: {int((subs > 4000).sum())}/{len(all_creators)}")
print(f"Creators >= 10,000 subs: {float((subs >= 10000).mean()*100):.2f}%")
print("Subscriber distribution:")
print(f"  4,001 - 9,999     : {int(((subs >= 4001) & (subs <= 9999)).sum())}")
print(f"  10,000 - 49,999   : {int(((subs >= 10000) & (subs <= 49999)).sum())}")
print(f"  50,000 - 249,999  : {int(((subs >= 50000) & (subs <= 249999)).sum())}")
print(f"  250,000 - 999,999 : {int(((subs >= 250000) & (subs <= 999999)).sum())}")
print(f"  >= 1,000,000      : {int((subs >= 1000000).sum())}")

vpc = repaired_out.groupby("channel_id").size()
likes_num = pd.to_numeric(repaired_out["likes"], errors="coerce")
repaired_out["_pub"] = pd.to_datetime(repaired_out["published_at"], utc=True, errors="coerce")
seq_ok = all(sorted(g["video_sequence"].tolist()) == list(range(1, 41)) for _, g in repaired_out.groupby("channel_id"))
order_ok = all(
    (not g["_pub"].isna().any()) and g.sort_values("video_sequence")["_pub"].tolist() == sorted(g["_pub"].tolist(), reverse=True)
    for _, g in repaired_out.groupby("channel_id")
)

print(f"\nTotal videos: {len(repaired_out)}")
print(f"Unique video IDs: {repaired_out['video_id'].nunique()}")
print(f"Duplicate video IDs: {int(repaired_out['video_id'].duplicated().sum())}")
print(f"Creators with == 40 videos: {int((vpc == 40).sum())}")
print(f"Creators with != 40 videos: {int((vpc != 40).sum())}")
print(f"Missing/null likes after repair: {int(likes_num.isna().sum())}")
print(f"Genuine zero-like videos: {int((likes_num == 0).sum())}")
print(f"Missing views: {int(repaired_out['views'].isna().sum())}")
print(f"Missing comments: {int(repaired_out['comments'].isna().sum())}")
print(f"Missing descriptions: {int(repaired_out['description'].isna().sum())}")
print(f"Missing durations: {int(repaired_out['duration'].isna().sum())}")
print(f"Missing/invalid published_at: {int(repaired_out['_pub'].isna().sum())}")
print(f"Sequence 1..40 valid for all creators: {seq_ok}")
print(f"Newest-to-oldest ordering valid for all creators: {order_ok}")
print(f"Unrepairable video slots: {unrepairable_count}")
