import os
import pandas as pd
from pathlib import Path
from dotenv import load_dotenv
from googleapiclient.discovery import build

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")
api_key = os.getenv("YOUTUBE_API_KEY")
if not api_key:
    raise ValueError("Missing YOUTUBE_API_KEY")

youtube = build("youtube", "v3", developerKey=api_key)

check_files = [
    "data/verified_creators.csv", "data/creator_batch2.csv", "data/creator_batch3.csv",
    "data/creator_batch4.csv", "data/creator_batch5.csv", "data/verified_batch5.csv",
    "data/creator_batch6.csv", "data/verified_batch6.csv", "data/master_creators.csv",
    "data/corrected_creators.csv", "data/replacement_creators.csv",
    "data/creator_batch7.csv", "data/verified_batch7.csv",
    "data/creator_batch8.csv", "data/verified_batch8.csv",
    "data/creator_batch9.csv", "data/verified_batch9.csv",
    "data/creator_batch10.csv", "data/verified_batch10.csv",
    "data/creator_batch11.csv", "data/verified_batch11.csv",
    "data/creator_batch12.csv", "data/verified_batch12.csv",
    "data/creator_batch13.csv", "data/verified_batch13.csv",
]

ex_ids, ex_handles, ex_names, ex_urls = set(), set(), set(), set()
for rel in check_files:
    p = BASE_DIR / rel
    if p.exists():
        df = pd.read_csv(p)
        if "channel_id" in df.columns:
            ex_ids.update(df["channel_id"].dropna().astype(str).str.strip())
        if "handle" in df.columns:
            ex_handles.update(df["handle"].dropna().astype(str).str.strip().str.lower())
        for col in ("creator_name", "channel_title"):
            if col in df.columns:
                ex_names.update(df[col].dropna().astype(str).str.strip().str.lower())
        if "channel_url" in df.columns:
            ex_urls.update(df["channel_url"].dropna().astype(str).str.strip().str.lower())

b13 = pd.read_csv(BASE_DIR / "data/verified_batch13.csv")[["channel_id", "domain", "subscribers"]]
b12 = pd.read_csv(BASE_DIR / "data/verified_batch12.csv")[["channel_id", "domain", "subscribers"]]
b11 = pd.read_csv(BASE_DIR / "data/verified_batch11.csv")[["channel_id", "domain", "subscribers"]]
b10 = pd.read_csv(BASE_DIR / "data/verified_batch10.csv")[["channel_id", "domain", "subscribers"]]
b9 = pd.read_csv(BASE_DIR / "data/verified_batch9.csv")[["channel_id", "domain", "subscribers"]]
b8 = pd.read_csv(BASE_DIR / "data/verified_batch8.csv")[["channel_id", "domain", "subscribers"]]
b7 = pd.read_csv(BASE_DIR / "data/verified_batch7.csv")[["channel_id", "domain", "subscriber_count"]].rename(columns={"subscriber_count": "subscribers"})
corr = pd.read_csv(BASE_DIR / "data/corrected_creators.csv")[["channel_id", "domain", "subscribers"]]
all_q = pd.concat([corr, b7, b8, b9, b10, b11, b12, b13], ignore_index=True)

print("Existing qualified creators:", len(all_q), "unique:", all_q["channel_id"].nunique())
print("Domain counts:\n", all_q["domain"].value_counts().sort_values().to_string())

disc_cids = {}
seed_pool = all_q[(all_q["subscribers"] >= 10000) & (all_q["subscribers"] <= 499999)]
for scid, sdom in seed_pool[["channel_id", "domain"]].values.tolist():
    try:
        sec_resp = youtube.channelSections().list(part="contentDetails", channelId=scid).execute()
        for item in sec_resp.get("items", []):
            for fc in item.get("contentDetails", {}).get("channels", []):
                if fc not in ex_ids and fc not in disc_cids:
                    disc_cids[fc] = sdom
    except Exception:
        pass
    try:
        sub_resp = youtube.subscriptions().list(part="snippet", channelId=scid, maxResults=50).execute()
        for item in sub_resp.get("items", []):
            fc = item.get("snippet", {}).get("resourceId", {}).get("channelId")
            if fc and fc not in ex_ids and fc not in disc_cids:
                disc_cids[fc] = sdom
    except Exception:
        pass

# Also check Economic Times peer handles (known active IN channels in 10k-49k) and other Indian handles
extra_handles = [
    ("News", "ETRetail"), ("News", "ETRealty"), ("News", "ETEnergyworld"),
    ("News", "ETCIO"), ("News", "ETBFSI"), ("News", "ETCFO"),
    ("Sports", "BCCI"), ("Sports", "CricketAakash"), ("Food", "PapaMummyKitchen"),
    ("Sports", "SportskeedaCricket"), ("Travel", "DistanceBetween"),
    ("Travel", "MSK_Vlogs"), ("Fitness", "FitTuber"),
]

c_list = list(disc_cids.keys())
pool = []
seen = set()

for i in range(0, len(c_list), 50):
    resp = youtube.channels().list(part="snippet,statistics,contentDetails", id=",".join(c_list[i:i + 50])).execute()
    for ch in resp.get("items", []):
        cid = ch["id"]
        if cid in seen or cid in ex_ids:
            continue
        seen.add(cid)
        stats, snippet = ch.get("statistics", {}), ch.get("snippet", {})
        if stats.get("hiddenSubscriberCount", False) or "subscriberCount" not in stats:
            continue
        subs = int(stats["subscriberCount"])
        vids = int(stats.get("videoCount", 0))
        if subs <= 4000 or vids < 40:
            continue
        title = snippet.get("title", "").strip()
        handle = snippet.get("customUrl", "").strip()
        if not handle:
            continue
        if not handle.startswith("@"):
            handle = "@" + handle
        url = f"https://www.youtube.com/channel/{cid}"
        if handle.lower() in ex_handles or title.lower() in ex_names or url.lower() in ex_urls:
            continue
        uploads = ch.get("contentDetails", {}).get("relatedPlaylists", {}).get("uploads", "")
        if not uploads:
            continue
        country = snippet.get("country", "")
        if country not in ("IN", ""):
            continue
        band = "4k-9k" if subs < 10000 else ("10k-49k" if subs < 50000 else ("50k-249k" if subs < 250000 else ("250k-999k" if subs < 1000000 else ">=1M")))
        pool.append({
            "creator_name": title, "handle": handle, "domain": disc_cids[cid],
            "channel_id": cid, "channel_title": title, "channel_url": url,
            "uploads_playlist": uploads, "subscribers": subs,
            "available_video_count": vids, "band": band, "country": country,
            "collected_at": pd.Timestamp.now(tz="UTC").isoformat(),
        })

for dom, h in extra_handles:
    if ("@" + h).lower() in ex_handles:
        continue
    try:
        r = youtube.channels().list(part="snippet,statistics,contentDetails", forHandle=h).execute()
        for ch in r.get("items", []):
            cid = ch["id"]
            if cid in seen or cid in ex_ids:
                continue
            seen.add(cid)
            stats, snippet = ch.get("statistics", {}), ch.get("snippet", {})
            if stats.get("hiddenSubscriberCount", False) or "subscriberCount" not in stats:
                continue
            subs = int(stats["subscriberCount"])
            vids = int(stats.get("videoCount", 0))
            if subs <= 4000 or vids < 40:
                continue
            title = snippet.get("title", "").strip()
            handle = snippet.get("customUrl", "@" + h).strip()
            if not handle.startswith("@"):
                handle = "@" + handle
            url = f"https://www.youtube.com/channel/{cid}"
            if handle.lower() in ex_handles or title.lower() in ex_names or url.lower() in ex_urls:
                continue
            uploads = ch.get("contentDetails", {}).get("relatedPlaylists", {}).get("uploads", "")
            if not uploads:
                continue
            band = "4k-9k" if subs < 10000 else ("10k-49k" if subs < 50000 else ("50k-249k" if subs < 250000 else ("250k-999k" if subs < 1000000 else ">=1M")))
            pool.append({
                "creator_name": title, "handle": handle, "domain": dom,
                "channel_id": cid, "channel_title": title, "channel_url": url,
                "uploads_playlist": uploads, "subscribers": subs,
                "available_video_count": vids, "band": band, "country": snippet.get("country", ""),
                "collected_at": pd.Timestamp.now(tz="UTC").isoformat(),
            })
    except Exception:
        pass

# Select 23 creators following target distribution:
# 4k-9k: max 2, 10k-49k: 10, 50k-249k: 9, 250k-999k: 2, >=1M: max 2
targets = [("10k-49k", 10), ("50k-249k", 9), ("250k-999k", 2), (">=1M", 2), ("4k-9k", 2)]
selected = []
sel_ids = set()
band_counts = {k: 0 for k, _ in targets}

for band, limit in targets:
    for r in pool:
        if len(selected) >= 23:
            break
        if r["band"] == band and band_counts[band] < limit and r["channel_id"] not in sel_ids:
            selected.append(r)
            sel_ids.add(r["channel_id"])
            band_counts[band] += 1

# Top up from 50k-249k / 250k-999k if < 23
for band in ("50k-249k", "10k-49k", "250k-999k", ">=1M"):
    for r in pool:
        if len(selected) >= 23:
            break
        if r["band"] == band and r["channel_id"] not in sel_ids:
            selected.append(r)
            sel_ids.add(r["channel_id"])
            band_counts[band] += 1

print(f"\nSelected Batch 14 creators: {len(selected)}")
print("Band counts:", band_counts)
if len(selected) == 23:
    out_cols = ["creator_name", "handle", "domain", "channel_id", "channel_title", "channel_url", "uploads_playlist", "subscribers", "available_video_count", "collected_at"]
    pd.DataFrame(selected)[out_cols].to_csv(BASE_DIR / "data/creator_batch14.csv", index=False)
    print("Saved: data/creator_batch14.csv")
