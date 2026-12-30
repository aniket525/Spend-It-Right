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


def sanitize_error(error: Exception, api_key: str) -> str:
    msg = str(error)
    if api_key:
        msg = msg.replace(api_key, "[REDACTED]")
    return msg


INPUT_FILE = BASE_DIR / "data" / "verified_batch6.csv"
OUTPUT_FILE = BASE_DIR / "data" / "raw" / "youtube_videos_batch6.csv"

if OUTPUT_FILE.exists():
    raise FileExistsError(
        "Batch 6 video file already exists. Do not overwrite it."
    )

youtube = build("youtube", "v3", developerKey=API_KEY)

creators = pd.read_csv(INPUT_FILE)

all_videos = []

print("\nCOLLECTING BATCH 6 VIDEOS")
print("=" * 50)

for _, creator in creators.iterrows():

    creator_name = creator["creator_name"]
    channel_id = creator["channel_id"]
    domain = creator["domain"]
    playlist_id = creator["uploads_playlist"]

    print(f"\nCollecting: {creator_name}")

    creator_videos = []
    next_page_token = None
    checked_video_ids = set()

    try:
        # Continue until 40 available videos are collected
        # or the uploads playlist ends.
        while len(creator_videos) < 40:

            response = youtube.playlistItems().list(
                part="contentDetails",
                playlistId=playlist_id,
                maxResults=50,
                pageToken=next_page_token
            ).execute()

            video_ids = []

            for item in response.get("items", []):
                video_id = item.get("contentDetails", {}).get("videoId")

                if video_id and video_id not in checked_video_ids:
                    video_ids.append(video_id)
                    checked_video_ids.add(video_id)

            # Fetch details for this playlist page
            for start in range(0, len(video_ids), 50):

                batch_ids = video_ids[start:start + 50]
                if not batch_ids:
                    continue

                details = youtube.videos().list(
                    part="snippet,statistics,contentDetails",
                    id=",".join(batch_ids)
                ).execute()

                for video in details.get("items", []):

                    snippet = video.get("snippet", {})
                    statistics = video.get("statistics", {})

                    creator_videos.append({
                        "creator_name": creator_name,
                        "channel_id": channel_id,
                        "domain": domain,
                        "video_id": video["id"],
                        "title": snippet.get("title", ""),
                        "description": snippet.get("description", ""),
                        "published_at": snippet.get("publishedAt", ""),
                        "views": int(statistics["viewCount"]) if statistics.get("viewCount") is not None else None,
                        "likes": int(statistics["likeCount"]) if statistics.get("likeCount") is not None else None,
                        "comments": int(statistics["commentCount"]) if statistics.get("commentCount") is not None else None,
                        "duration": video.get("contentDetails", {}).get("duration", ""),
                        "collected_at": pd.Timestamp.now(tz="UTC").isoformat()
                    })

            next_page_token = response.get("nextPageToken")

            if not next_page_token:
                break

        # Keep only the latest 40 available videos
        creator_videos.sort(
            key=lambda x: x["published_at"],
            reverse=True
        )

        creator_videos = creator_videos[:40]

        # Assign video sequence
        for sequence, video in enumerate(creator_videos, start=1):
            video["video_sequence"] = sequence

        all_videos.extend(creator_videos)

        print("Videos collected:", len(creator_videos))

    except Exception as error:
        print(f"Error collecting {creator_name}: {sanitize_error(error, API_KEY)}")

# Create final dataframe
df = pd.DataFrame(all_videos)

# Save separately
OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
df.to_csv(OUTPUT_FILE, index=False)

print("\nBATCH 6 COLLECTION COMPLETED")
print("Total creators:", df["creator_name"].nunique() if not df.empty else 0)
print("Total videos:", len(df))
print("Saved to:", OUTPUT_FILE)
