import os
import pandas as pd
from datetime import datetime, timezone
from dotenv import load_dotenv
from googleapiclient.discovery import build

load_dotenv()

API_KEY = os.getenv("YOUTUBE_API_KEY")

if not API_KEY:
    raise ValueError("YouTube API key missing!")


def sanitize_error(error: Exception, api_key: str) -> str:
    msg = str(error)
    if api_key:
        msg = msg.replace(api_key, "[REDACTED]")
    return msg


output_file = "data/raw/youtube_videos_latest40.csv"

if os.path.exists(output_file):
    raise FileExistsError(
        f"Output file already exists and will not be overwritten: {output_file}"
    )

youtube = build("youtube", "v3", developerKey=API_KEY)

creators = pd.read_csv("data/verified_creators.csv")

all_videos = []

print("\nYOUTUBE VIDEO DATA COLLECTION")
print("=" * 60)

for _, creator in creators.iterrows():

    print(f"\nCollecting: {creator['channel_title']}")

    playlist_id = creator["uploads_playlist"]

    try:
        # Fetch latest 40 uploaded videos
        videos = []
        next_page_token = None

        while len(videos) < 40:

            response = youtube.playlistItems().list(
                part="snippet,contentDetails",
                playlistId=playlist_id,
                maxResults=min(50, 40 - len(videos)),
                pageToken=next_page_token
            ).execute()

            videos.extend(response.get("items", []))

            next_page_token = response.get("nextPageToken")

            if not next_page_token:
                break

        video_ids = [
            video["contentDetails"]["videoId"]
            for video in videos[:40]
            if video.get("contentDetails", {}).get("videoId")
        ]

        creator_videos = []
        collected_at = datetime.now(timezone.utc).isoformat()

        # Fetch video statistics in batches
        for start in range(0, len(video_ids), 50):

            batch_ids = video_ids[start:start + 50]

            stats_response = youtube.videos().list(
                part="snippet,statistics,contentDetails",
                id=",".join(batch_ids)
            ).execute()

            for video in stats_response.get("items", []):

                snippet = video.get("snippet", {})
                stats = video.get("statistics", {})
                details = video.get("contentDetails", {})

                creator_videos.append({
                    "creator_name": creator["channel_title"],
                    "channel_id": creator["channel_id"],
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

        # Sort newest first using published_at
        creator_videos.sort(
            key=lambda v: datetime.fromisoformat(
                v["published_at"].replace("Z", "+00:00")
            ) if v["published_at"] else datetime.min.replace(tzinfo=timezone.utc),
            reverse=True
        )

        # Keep at most 40 and number video_sequence 1 to 40
        creator_videos = creator_videos[:40]
        for seq, video_record in enumerate(creator_videos, start=1):
            video_record["video_sequence"] = seq

        all_videos.extend(creator_videos)

        print(f"Collected: {len(creator_videos)} videos")

    except Exception as error:
        print(
            f"Error collecting {creator['channel_title']}: "
            f"{sanitize_error(error, API_KEY)}"
        )

# Save dataset
if all_videos:

    df = pd.DataFrame(all_videos)

    os.makedirs("data/raw", exist_ok=True)

    if os.path.exists(output_file):
        raise FileExistsError(
            f"Output file already exists and will not be overwritten: {output_file}"
        )

    df.to_csv(output_file, index=False)

    print("\n" + "=" * 60)
    print("COLLECTION COMPLETED")
    print("=" * 60)

    print(f"Total videos collected: {len(df)}")
    print(f"Unique creators: {df['channel_id'].nunique()}")
    print(f"Domains: {df['domain'].nunique()}")
    print(f"Saved to: {output_file}")

else:
    print("\nNo video data collected.")