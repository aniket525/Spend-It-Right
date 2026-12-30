import os
import pandas as pd
from datetime import datetime, timezone
from dotenv import load_dotenv
from googleapiclient.discovery import build

load_dotenv()

API_KEY = os.getenv("YOUTUBE_API_KEY")

if not API_KEY:
    raise ValueError("YouTube API key missing!")

MASTER_FILE = "data/master_creators.csv"
EXISTING_FILE = "data/raw/youtube_videos_latest40.csv"
OUTPUT_FILE = "data/raw/youtube_videos_remaining65.csv"

youtube = build("youtube", "v3", developerKey=API_KEY)

creators = pd.read_csv(MASTER_FILE)
existing = pd.read_csv(EXISTING_FILE)

# Skip creators whose videos are already collected
existing_ids = set(existing["channel_id"].astype(str))
creators = creators[
    ~creators["channel_id"].astype(str).isin(existing_ids)
]

print("Creators remaining:", len(creators))

all_videos = []

for _, creator in creators.iterrows():

    name = creator["creator_name"]
    channel_id = creator["channel_id"]

    print(f"\nCollecting: {name}")

    try:
        videos = []
        next_page_token = None

        while len(videos) < 40:

            response = youtube.playlistItems().list(
                part="snippet,contentDetails",
                playlistId=creator["uploads_playlist"],
                maxResults=min(50, 40 - len(videos)),
                pageToken=next_page_token
            ).execute()

            videos.extend(response.get("items", []))
            next_page_token = response.get("nextPageToken")

            if not next_page_token:
                break

        video_ids = [
            v["contentDetails"]["videoId"]
            for v in videos[:40]
            if v.get("contentDetails", {}).get("videoId")
        ]

        creator_videos = []
        collected_at = datetime.now(timezone.utc).isoformat()

        for start in range(0, len(video_ids), 50):

            batch = video_ids[start:start + 50]

            result = youtube.videos().list(
                part="snippet,statistics,contentDetails",
                id=",".join(batch)
            ).execute()

            for video in result.get("items", []):

                snippet = video.get("snippet", {})
                stats = video.get("statistics", {})
                details = video.get("contentDetails", {})

                creator_videos.append({
                    "creator_name": name,
                    "channel_id": channel_id,
                    "domain": creator["domain"],
                    "video_id": video["id"],
                    "title": snippet.get("title", ""),
                    "description": snippet.get("description", ""),
                    "published_at": snippet.get("publishedAt", ""),
                    "views": int(stats["viewCount"]) if stats.get("viewCount") is not None else None,
                    "likes": int(stats["likeCount"]) if stats.get("likeCount") is not None else None,
                    "comments": int(stats["commentCount"]) if stats.get("commentCount") is not None else None,
                    "duration": details.get("duration", ""),
                    "collected_at": collected_at
                })

        creator_videos.sort(
            key=lambda v: v["published_at"],
            reverse=True
        )

        creator_videos = creator_videos[:40]

        for seq, record in enumerate(creator_videos, start=1):
            record["video_sequence"] = seq

        all_videos.extend(creator_videos)

        print("Videos collected:", len(creator_videos))

    except Exception:
        print("Collection failed for:", name)

if all_videos:

    df = pd.DataFrame(all_videos)

    if os.path.exists(OUTPUT_FILE):
        raise FileExistsError("Output already exists. Not overwriting.")

    df.to_csv(OUTPUT_FILE, index=False)

    print("\nCOLLECTION COMPLETED")
    print("Total videos:", len(df))
    print("Creators:", df["channel_id"].nunique())
    print("Saved:", OUTPUT_FILE)

else:
    print("No new videos collected.")