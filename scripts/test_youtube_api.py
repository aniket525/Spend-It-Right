import os
from dotenv import load_dotenv
from googleapiclient.discovery import build

# Load API key
load_dotenv()

API_KEY = os.getenv("YOUTUBE_API_KEY")

if not API_KEY:
    raise ValueError("YouTube API key not found in .env file")

# Connect to YouTube API
youtube = build("youtube", "v3", developerKey=API_KEY)

# Test API using a sample public video
request = youtube.videos().list(
    part="snippet,statistics",
    id="M7lc1UVf-VE"
)

response = request.execute()

if response.get("items"):
    video = response["items"][0]

    print("\nYOUTUBE API CONNECTION SUCCESSFUL")
    print("---------------------------------")
    print("Video:", video["snippet"]["title"])
    print("Views:", video["statistics"].get("viewCount", "N/A"))
    print("Likes:", video["statistics"].get("likeCount", "N/A"))
else:
    print("No video found. Check your API configuration.")