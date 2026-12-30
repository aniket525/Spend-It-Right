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

INPUT_FILE = BASE_DIR / "data" / "creator_batch11.csv"
OUTPUT_FILE = BASE_DIR / "data" / "verified_batch11.csv"

if OUTPUT_FILE.exists():
    raise FileExistsError(
        "verified_batch11.csv already exists. Do not overwrite it."
    )

youtube = build("youtube", "v3", developerKey=API_KEY)

creators = pd.read_csv(INPUT_FILE)

verified = []
failed = []

print("\nVERIFYING BATCH 11")
print("=" * 50)

for _, creator in creators.iterrows():

    channel_id = str(creator["channel_id"]).strip()

    try:
        response = youtube.channels().list(
            part="snippet,statistics,contentDetails",
            id=channel_id
        ).execute()

        items = response.get("items", [])

        if not items:
            failed.append({
                "creator_name": creator["creator_name"],
                "channel_id": channel_id,
                "reason": "Channel not found"
            })
            print("NOT FOUND:", creator["creator_name"])
            continue

        channel = items[0]
        statistics = channel.get("statistics", {})
        snippet = channel.get("snippet", {})

        if statistics.get("hiddenSubscriberCount", False) or "subscriberCount" not in statistics:
            failed.append({
                "creator_name": creator["creator_name"],
                "channel_id": channel_id,
                "reason": "Hidden subscriber count"
            })
            print("DISQUALIFIED (hidden subs):", creator["creator_name"])
            continue

        subs = int(statistics["subscriberCount"])
        avail_videos = int(statistics.get("videoCount", 0))
        uploads_playlist = channel.get("contentDetails", {}).get("relatedPlaylists", {}).get("uploads", "")

        if subs <= 4000 or avail_videos < 40 or not uploads_playlist:
            failed.append({
                "creator_name": creator["creator_name"],
                "channel_id": channel_id,
                "reason": f"Failed requirements: subs={subs}, available_videos={avail_videos}"
            })
            print("DISQUALIFIED:", creator["creator_name"])
            continue

        verified.append({
            "creator_name": snippet.get("title", "").strip(),
            "handle": creator["handle"],
            "domain": creator["domain"],
            "channel_id": channel["id"],
            "channel_title": snippet.get("title", "").strip(),
            "channel_url": "https://www.youtube.com/channel/" + channel["id"],
            "uploads_playlist": uploads_playlist,
            "subscribers": subs,
            "collected_at": pd.Timestamp.now(tz="UTC").isoformat(),
            "available_video_count": avail_videos,
        })

        print(
            "VERIFIED:",
            snippet.get("title"),
            "| Subscribers:", subs,
            "| Available videos:", avail_videos
        )

    except Exception:
        failed.append({
            "creator_name": creator["creator_name"],
            "channel_id": channel_id,
            "reason": "API request failed"
        })
        print("API ERROR:", creator["creator_name"])

if verified:
    pd.DataFrame(verified).to_csv(OUTPUT_FILE, index=False)
    print("\nSaved:", OUTPUT_FILE)

if failed:
    pd.DataFrame(failed).to_csv(
        BASE_DIR / "data" / "failed_batch11.csv",
        index=False
    )
    print("Failed records saved separately.")

print("\nVERIFICATION SUMMARY")
print("Input creators:", len(creators))
print("Verified creators:", len(verified))
print("Failed creators:", len(failed))
