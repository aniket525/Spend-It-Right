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

INPUT_FILE = BASE_DIR / "data" / "creator_batch7.csv"
OUTPUT_FILE = BASE_DIR / "data" / "verified_batch7.csv"

if OUTPUT_FILE.exists():
    raise FileExistsError(
        "verified_batch7.csv already exists. Do not overwrite it."
    )

youtube = build("youtube", "v3", developerKey=API_KEY)

creators = pd.read_csv(INPUT_FILE)

verified = []
failed = []

print("\nVERIFYING BATCH 7")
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

        sub_count = statistics.get("subscriberCount", "Hidden")
        video_count = int(statistics.get("videoCount", 0))

        if sub_count == "Hidden" or int(sub_count) <= 4000 or video_count < 40:
            failed.append({
                "creator_name": creator["creator_name"],
                "channel_id": channel_id,
                "reason": f"Does not meet >4000 subs ({sub_count}) and >=40 videos ({video_count})"
            })
            print("DISQUALIFIED:", creator["creator_name"])
            continue

        verified.append({
            "creator_name": snippet.get("title", ""),
            "channel_id": channel["id"],
            "domain": creator["domain"],
            "subscriber_count": int(sub_count),
            "handle": snippet.get("customUrl", ""),
            "channel_url": "https://www.youtube.com/channel/" + channel["id"],
            "uploads_playlist": channel["contentDetails"]
                ["relatedPlaylists"]["uploads"],
            "collected_at": pd.Timestamp.now(tz="UTC").isoformat()
        })

        print(
            "VERIFIED:",
            snippet.get("title"),
            "| Subscribers:",
            sub_count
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
        BASE_DIR / "data" / "failed_batch7.csv",
        index=False
    )
    print("Failed records saved separately.")

print("\nVERIFICATION SUMMARY")
print("Input creators:", len(creators))
print("Verified creators:", len(verified))
print("Failed creators:", len(failed))
