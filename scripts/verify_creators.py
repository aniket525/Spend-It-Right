import os
import pandas as pd
from dotenv import load_dotenv
from googleapiclient.discovery import build

load_dotenv()

API_KEY = os.getenv("YOUTUBE_API_KEY")

if not API_KEY:
    raise ValueError("API key missing from .env")

youtube = build("youtube", "v3", developerKey=API_KEY)

creators = pd.read_csv("data/creators.csv")

verified = []

print("\nVERIFYING YOUTUBE CREATORS")
print("=" * 50)

for _, creator in creators.iterrows():
    handle = creator["handle"].strip().lstrip("@")

    try:
        response = youtube.channels().list(
            part="snippet,statistics,contentDetails",
            forHandle=handle
        ).execute()

        items = response.get("items", [])

        if not items:
            print(f"NOT FOUND: {creator['creator_name']} (@{handle})")
            continue

        channel = items[0]

        verified.append({
            "creator_name": creator["creator_name"],
            "handle": "@" + handle,
            "domain": creator["domain"],
            "channel_id": channel["id"],
            "channel_title": channel["snippet"]["title"],
            "uploads_playlist": channel["contentDetails"]
                ["relatedPlaylists"]["uploads"],
            "subscribers": channel["statistics"].get(
                "subscriberCount", "Hidden"
            )
        })

        print(f"\nVERIFIED: {channel['snippet']['title']}")
        print(f"Channel ID: {channel['id']}")
        print(f"Subscribers: {channel['statistics'].get('subscriberCount', 'Hidden')}")

    except Exception as error:
        print(f"ERROR: {creator['creator_name']} - {error}")

if verified:
    pd.DataFrame(verified).to_csv(
        "data/verified_creators.csv",
        index=False
    )

    print("\nSaved: data/verified_creators.csv")

print(f"\nVerified creators: {len(verified)}/{len(creators)}")