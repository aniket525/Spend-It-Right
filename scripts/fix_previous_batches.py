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

# Load all existing creators and videos
creators_df = pd.read_csv(BASE_DIR / "data" / "master_creators.csv")
video_files = [
    BASE_DIR / "data" / "raw" / "youtube_videos_latest40.csv",
    BASE_DIR / "data" / "raw" / "youtube_videos_remaining65.csv",
    BASE_DIR / "data" / "raw" / "youtube_videos_batch5.csv",
    BASE_DIR / "data" / "raw" / "youtube_videos_batch6.csv",
]
all_videos_df = pd.concat([pd.read_csv(f) for f in video_files], ignore_index=True)
vid_counts = all_videos_df.groupby("channel_id").size().to_dict()

# Audit all 116 creators via YouTube API
cids = creators_df["channel_id"].astype(str).str.strip().tolist()
api_info = {}
for i in range(0, len(cids), 50):
    resp = youtube.channels().list(
        part="snippet,statistics,contentDetails",
        id=",".join(cids[i:i + 50]),
    ).execute()
    for ch in resp.get("items", []):
        stats = ch.get("statistics", {})
        subs = None if stats.get("hiddenSubscriberCount", False) or "subscriberCount" not in stats else int(stats["subscriberCount"])
        api_info[ch["id"]] = {
            "accessible": True,
            "current_subs": subs,
            "public_videos": int(stats.get("videoCount", 0)),
        }

disqualified_rows = []
qualified_cids = set()

for _, row in creators_df.iterrows():
    cid = str(row["channel_id"]).strip()
    rec_vids = vid_counts.get(cid, 0)
    info = api_info.get(cid, {"accessible": False, "current_subs": None, "public_videos": 0})
    subs = info["current_subs"]

    reasons = []
    if not info["accessible"]:
        reasons.append("Channel inaccessible")
    if subs is None:
        reasons.append("Hidden subscriber count")
    elif subs <= 4000:
        reasons.append(f"Subscribers <= 4000 ({subs})")
    if rec_vids < 40:
        reasons.append(f"Recorded videos < 40 ({rec_vids})")

    if reasons:
        disqualified_rows.append({
            "source_batch": row["source_batch"],
            "creator_name": row["creator_name"],
            "channel_id": cid,
            "domain": row["domain"],
            "original_subscribers": subs,
            "recorded_videos": rec_vids,
            "disqualification_reason": "; ".join(reasons),
        })
    else:
        qualified_cids.add(cid)

print(f"Qualified: {len(qualified_cids)} | Disqualified: {len(disqualified_rows)}")

# Exclusion sets across all 116 original creators
excluded_ids = set(creators_df["channel_id"].astype(str).str.strip())
excluded_handles = set(creators_df["handle"].dropna().astype(str).str.strip().str.lower())
excluded_names = set(creators_df["creator_name"].dropna().astype(str).str.strip().str.lower())
existing_video_ids = set(all_videos_df["video_id"].astype(str).str.strip())

needed_domains = list({d["domain"] for d in disqualified_rows})
domain_handles = {
    "Sports": [
        "@Cricbaazi", "@SportsYaari", "@News24Sports", "@Vimalwa", "@CricketWallah",
        "@RizwanHaider", "@SaweraPasha", "@CricRockerz",
    ],
    "Beauty": [
        "@Corallista", "@KomalGudheniya", "@AnkitaChaturvedi", "@TariniPeshawaria",
        "@AanamC", "@KritiDS", "@RoshniBhatia", "@JovitaGeorge",
    ],
    "Travel": [
        "@MountainTrekker", "@DesiGirlTraveller", "@AnunaySood", "@Visa2explore",
        "@NomadShubham", "@YatriDoctor", "@DistanceBetween", "@MSK_Vlogs",
    ],
    "Education": [
        "@GauravSen", "@ApnaCollegeOfficial", "@CodeWithHarry", "@TakeUForward",
        "@GateSmashers", "@JennylecturesCSIT", "@KunalKushwaha", "@AbhinayMaths",
    ],
    "Fitness": [
        "@JeetSelalAesthetics", "@YatinderSingh", "@GuruMannFitness", "@GauravTaneja",
        "@AbhinavMahajan", "@TarunGill", "@SaketGokhale", "@FitMind",
    ],
    "Technology": [
        "@Beebom", "@GyanTherapy", "@VenomsTech", "@TechBar",
        "@GuidingTech", "@iGyaan", "@C4ETech", "@DhananjayBhosale",
    ],
    "Entertainment": [
        "@HarshBeniwal", "@TriggeredInsaan", "@SlayyPoint", "@MostlySane",
        "@Round2hell", "@AmitBhadana", "@FukraInsaan", "@SejalKumar",
        "@Mythpat", "@Thugesh", "@NischayMalhan", "@BeYouNick",
    ],
    "Food": [
        "@YourFoodLab", "@KunalKapur", "@BharatzkitchenHINDI", "@HebbarsKitchen",
        "@CookWithParul", "@RajshriFood", "@MadhurasRecipeMarathi", "@SpiceEats",
    ],
    "Finance": [
        "@CARachanaRanade", "@AkshatZayn", "@AssetYogi", "@FinanceWithSharan",
        "@Bekifaayati", "@NeerajJoshi", "@PushkarRajThakurOfficial", "@AnishSinghThakur",
    ],
    "Gaming": [
        "@ScoutOP", "@Mortal", "@JonathanGamingYT", "@DynamoGaming",
        "@LiveInsaan", "@PayalGaming", "@KrutikaPlays", "@BeastBoyShub",
    ],
}

pool_by_domain = {d: [] for d in needed_domains}
for dom in needed_domains:
    for raw_h in domain_handles.get(dom, []):
        h = raw_h.lstrip("@")
        if ("@" + h).lower() in excluded_handles:
            continue
        try:
            resp = youtube.channels().list(
                part="snippet,statistics,contentDetails",
                forHandle=h,
            ).execute()
            items = resp.get("items", [])
            if not items:
                continue
            ch = items[0]
            cid = ch["id"]
            if cid in excluded_ids:
                continue
            stats = ch.get("statistics", {})
            snippet = ch.get("snippet", {})
            if stats.get("hiddenSubscriberCount", False) or "subscriberCount" not in stats:
                continue
            subs = int(stats["subscriberCount"])
            pub_vids = int(stats.get("videoCount", 0))
            if subs <= 4000 or pub_vids < 45:
                continue
            title = snippet.get("title", "").strip()
            if title.lower() in excluded_names:
                continue
            uploads = ch.get("contentDetails", {}).get("relatedPlaylists", {}).get("uploads", "")
            if not uploads:
                continue
            pool_by_domain[dom].append({
                "creator_name": title,
                "handle": "@" + h,
                "domain": dom,
                "channel_id": cid,
                "channel_title": title,
                "uploads_playlist": uploads,
                "subscribers": subs,
                "channel_url": f"https://www.youtube.com/channel/{cid}",
                "collected_at": pd.Timestamp.now(tz="UTC").isoformat(),
            })
        except Exception as exc:
            print(f"Handle lookup error ({dom} @{h}): {str(exc).replace(API_KEY, '[REDACTED]')}")

# Sort each domain pool preferring 10k-250k range for balanced distribution
for d in pool_by_domain:
    pool_by_domain[d].sort(key=lambda r: (0 if 10000 <= r["subscribers"] <= 249999 else 1, -r["subscribers"]))


def collect_40_videos(creator_rec, source_batch):
    playlist_id = creator_rec["uploads_playlist"]
    creator_videos = []
    next_page_token = None
    checked = set()

    while len(creator_videos) < 40:
        resp = youtube.playlistItems().list(
            part="contentDetails",
            playlistId=playlist_id,
            maxResults=50,
            pageToken=next_page_token,
        ).execute()

        batch_ids = []
        for item in resp.get("items", []):
            vid = item.get("contentDetails", {}).get("videoId")
            if vid and vid not in checked and vid not in existing_video_ids:
                batch_ids.append(vid)
                checked.add(vid)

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
                st = v.get("statistics", {})
                creator_videos.append({
                    "creator_name": creator_rec["creator_name"],
                    "channel_id": creator_rec["channel_id"],
                    "domain": creator_rec["domain"],
                    "video_id": v["id"],
                    "title": snip.get("title", ""),
                    "description": snip.get("description", ""),
                    "published_at": snip.get("publishedAt", ""),
                    "views": int(st["viewCount"]) if st.get("viewCount") is not None else None,
                    "likes": int(st["likeCount"]) if st.get("likeCount") is not None else None,
                    "comments": int(st["commentCount"]) if st.get("commentCount") is not None else None,
                    "duration": v.get("contentDetails", {}).get("duration", ""),
                    "collected_at": pd.Timestamp.now(tz="UTC").isoformat(),
                })

        next_page_token = resp.get("nextPageToken")
        if not next_page_token:
            break

    creator_videos.sort(key=lambda x: x["published_at"], reverse=True)
    creator_videos = creator_videos[:40]
    for seq, v in enumerate(creator_videos, start=1):
        v["video_sequence"] = seq
    return creator_videos


replacement_creators = []
replacement_reports = []
replacement_videos = []
used_rep_ids = set()

for disq in disqualified_rows:
    dom = disq["domain"]
    chosen = None
    chosen_vids = None

    for cand in pool_by_domain.get(dom, []):
        if cand["channel_id"] in used_rep_ids:
            continue
        vids = collect_40_videos(cand, disq["source_batch"])
        if len(vids) == 40:
            chosen = cand
            chosen_vids = vids
            used_rep_ids.add(cand["channel_id"])
            for v in vids:
                existing_video_ids.add(v["video_id"])
            break

    if not chosen:
        raise RuntimeError(f"Could not find qualified 40-video replacement for {disq['creator_name']} ({dom})")

    chosen["source_batch"] = disq["source_batch"]
    replacement_creators.append(chosen)
    replacement_videos.extend(chosen_vids)
    replacement_reports.append({
        "source_batch": disq["source_batch"],
        "disqualified_creator": disq["creator_name"],
        "disqualified_channel_id": disq["channel_id"],
        "domain": dom,
        "disqualification_reason": disq["disqualification_reason"],
        "replacement_creator": chosen["creator_name"],
        "replacement_channel_id": chosen["channel_id"],
        "replacement_handle": chosen["handle"],
        "replacement_subscribers": chosen["subscribers"],
        "replacement_videos_collected": len(chosen_vids),
    })
    print(f"[REPLACED] {disq['creator_name']} -> {chosen['creator_name']} ({chosen['handle']}, subs={chosen['subscribers']}, vids=40)")

# Build corrected_creators.csv and corrected_videos.csv
qual_creators_df = creators_df[creators_df["channel_id"].isin(qualified_cids)].copy()
rep_creators_df = pd.DataFrame(replacement_creators)
corrected_creators_df = pd.concat([qual_creators_df, rep_creators_df], ignore_index=True)

qual_videos_df = all_videos_df[all_videos_df["channel_id"].isin(qualified_cids)].copy()
rep_videos_df = pd.DataFrame(replacement_videos)
corrected_videos_df = pd.concat([qual_videos_df, rep_videos_df], ignore_index=True)

rep_creators_df.to_csv(BASE_DIR / "data" / "replacement_creators.csv", index=False)
pd.DataFrame(replacement_reports).to_csv(BASE_DIR / "data" / "replacement_report.csv", index=False)
corrected_creators_df.to_csv(BASE_DIR / "data" / "corrected_creators.csv", index=False)
corrected_videos_df.to_csv(BASE_DIR / "data" / "corrected_videos.csv", index=False)

print("\nSTAGE 2 COMPLETED")
print("corrected_creators.csv:", len(corrected_creators_df), "unique:", corrected_creators_df["channel_id"].nunique())
print("corrected_videos.csv:", len(corrected_videos_df), "unique:", corrected_videos_df["video_id"].nunique())
