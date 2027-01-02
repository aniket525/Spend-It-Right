"""Extensible creator discovery providers (Internal DB + Official YouTube Data API v3).

Never fabricates creators, follower counts, engagement rates, or metrics.
Never prints, logs, or exposes API keys.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Protocol
import numpy as np
import pandas as pd


class DiscoveryProviderError(RuntimeError):
    """Raised when an external discovery provider is unavailable or fails."""


class DiscoveryProvider(Protocol):
    name: str

    def discover(self, queries: list[str], max_results: int = 10, region_code: str = "IN") -> list[dict[str, Any]]:
        ...


class InternalDatasetProvider:
    """Reads verified internal creators and causal video stats from master_creators.csv / processed_videos.csv."""

    name = "internal_dataset"

    def __init__(self, creators_df: pd.DataFrame, videos_df: pd.DataFrame):
        self.creators_df = creators_df
        self.videos_df = videos_df
        self._stats_by_cid: dict[str, dict[str, Any]] | None = None

    def _build_stats(self) -> dict[str, dict[str, Any]]:
        if self._stats_by_cid is not None:
            return self._stats_by_cid
        stats: dict[str, dict[str, Any]] = {}
        vdf = self.videos_df
        for cid, grp in vdf.groupby(vdf["channel_id"].astype(str).str.strip()):
            vs = pd.to_numeric(grp["views"], errors="coerce").dropna().values.astype(float)
            ls = pd.to_numeric(grp["likes"], errors="coerce").values.astype(float)
            cs = pd.to_numeric(grp["comments"], errors="coerce").values.astype(float) if "comments" in grp.columns else np.full(len(grp), np.nan)
            vv = pd.to_numeric(grp["views"], errors="coerce").values.astype(float)
            valid_er = np.isfinite(vv) & (vv > 0) & np.isfinite(ls) & (ls >= 0)
            er_list = []
            for i in np.where(valid_er)[0]:
                num = ls[i] + (cs[i] if (np.isfinite(cs[i]) and cs[i] >= 0) else 0.0)
                er_list.append((num / vv[i]) * 100.0)
            titles = grp.sort_values("published_at", ascending=False)["title"].fillna("").astype(str).head(15).tolist()
            last_pub = str(grp["published_at"].max()) if "published_at" in grp.columns and len(grp) > 0 else None
            stats[cid] = {
                "avg_views": float(np.mean(vs)) if len(vs) > 0 else None,
                "median_views": float(np.median(vs)) if len(vs) > 0 else None,
                "engagement_rate_pct": float(np.median(er_list)) if er_list else None,
                "recent_posts_count": int(len(grp)),
                "recent_titles": titles,
                "last_published_at": last_pub,
            }
        self._stats_by_cid = stats
        return stats

    def get_all_internal(self) -> list[dict[str, Any]]:
        stats = self._build_stats()
        out: list[dict[str, Any]] = []
        for _, r in self.creators_df.iterrows():
            cid = str(r["channel_id"]).strip()
            st = stats.get(cid, {})
            handle = str(r.get("handle") or "").strip() if pd.notna(r.get("handle")) else ""
            url = str(r.get("channel_url") or "").strip() if pd.notna(r.get("channel_url")) else f"https://www.youtube.com/channel/{cid}"
            out.append({
                "platform": "YouTube",
                "channel_id": cid,
                "username": handle,
                "profile_url": url,
                "creator_name": str(r.get("creator_name") or cid),
                "profile_image_url": "",
                "domain": str(r.get("domain") or ""),
                "subscribers": int(r["subscribers"]) if pd.notna(r.get("subscribers")) else None,
                "avg_views": st.get("avg_views"),
                "median_views": st.get("median_views"),
                "engagement_rate_pct": st.get("engagement_rate_pct"),
                "recent_posts_count": st.get("recent_posts_count"),
                "total_video_count": int(r["available_video_count"]) if "available_video_count" in r and pd.notna(r["available_video_count"]) else st.get("recent_posts_count"),
                "last_published_at": st.get("last_published_at"),
                "recent_titles": st.get("recent_titles", []),
                "channel_description": "",
                "discovery_source": self.name,
                "discovery_query": "internal_verified_dataset",
                "classification": "existing",
            })
        return out


class YouTubeDataAPIProvider:
    """Official YouTube Data API v3 discovery provider with timeout, retry, and safe credential handling."""

    name = "youtube_data_api_v3"
    BASE_URL = "https://www.googleapis.com/youtube/v3"

    def __init__(self, api_key: str | None = None, timeout_sec: float = 10.0, max_retries: int = 2):
        self.api_key = api_key if api_key is not None else os.getenv("YOUTUBE_API_KEY", "").strip()
        self.timeout_sec = timeout_sec
        self.max_retries = max_retries

    def _get_json(self, endpoint: str, params: dict[str, Any]) -> dict[str, Any]:
        if not self.api_key:
            raise DiscoveryProviderError("YOUTUBE_API_KEY is not configured; external YouTube discovery unavailable.")
        q = dict(params)
        q["key"] = self.api_key
        url = f"{self.BASE_URL}/{endpoint}?{urllib.parse.urlencode(q)}"
        last_err: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                req = urllib.request.Request(url, headers={"Accept": "application/json"})
                with urllib.request.urlopen(req, timeout=self.timeout_sec) as resp:
                    return json.loads(resp.read().decode("utf-8"))
            except urllib.error.HTTPError as exc:
                # Never expose full URL (contains key query param) in error messages!
                if exc.code in (429, 500, 502, 503, 504) and attempt < self.max_retries:
                    time.sleep(0.5 * (attempt + 1))
                    continue
                raise DiscoveryProviderError(f"YouTube API HTTP {exc.code} on {endpoint} (quota or availability limit).")
            except Exception as exc:
                last_err = exc
                if attempt < self.max_retries:
                    time.sleep(0.4 * (attempt + 1))
                    continue
                raise DiscoveryProviderError(f"YouTube API request failed on {endpoint}: {type(last_err).__name__}.")
        raise DiscoveryProviderError(f"YouTube API failed on {endpoint}.")

    def discover(
        self,
        queries: list[str],
        max_results_per_query: int = 5,
        region_code: str = "IN",
        domain_hint: str = "",
    ) -> list[dict[str, Any]]:
        if not self.api_key:
            raise DiscoveryProviderError("YOUTUBE_API_KEY is not configured.")

        found_cids: dict[str, str] = {}
        for q in queries[:4]:  # cap search.list calls to preserve free daily quota (100 units each)
            data = self._get_json("search", {
                "part": "snippet",
                "type": "channel",
                "q": q,
                "maxResults": max(1, min(10, max_results_per_query)),
                "regionCode": region_code,
            })
            for item in data.get("items", []):
                cid = str((item.get("id") or {}).get("channelId") or "").strip()
                if cid and cid not in found_cids:
                    found_cids[cid] = q

        if not found_cids:
            return []

        cids_list = list(found_cids.keys())[:50]
        ch_data = self._get_json("channels", {
            "part": "snippet,statistics,contentDetails",
            "id": ",".join(cids_list),
        })

        results: list[dict[str, Any]] = []
        for ch in ch_data.get("items", []):
            cid = str(ch.get("id") or "").strip()
            snip = ch.get("snippet") or {}
            stats = ch.get("statistics") or {}
            uploads_pl = ((ch.get("contentDetails") or {}).get("relatedPlaylists") or {}).get("uploads")
            subs_hidden = bool(stats.get("hiddenSubscriberCount", False))
            subs = int(stats["subscriberCount"]) if (not subs_hidden and "subscriberCount" in stats) else None
            total_vids = int(stats["videoCount"]) if "videoCount" in stats else None
            custom_url = str(snip.get("customUrl") or "").strip()
            thumbs = snip.get("thumbnails") or {}
            img_url = str((thumbs.get("medium") or thumbs.get("default") or {}).get("url") or "")

            # Fetch latest up to 10 public videos for real observed cold-start metrics (only 2 quota units per channel!)
            avg_v = med_v = er_pct = None
            recent_titles: list[str] = []
            recent_n = 0
            last_pub = None
            if uploads_pl:
                try:
                    pl_data = self._get_json("playlistItems", {
                        "part": "contentDetails,snippet",
                        "playlistId": uploads_pl,
                        "maxResults": 10,
                    })
                    vids_ids = [
                        str((it.get("contentDetails") or {}).get("videoId") or "").strip()
                        for it in pl_data.get("items", [])
                    ]
                    vids_ids = [v for v in vids_ids if v]
                    if vids_ids:
                        v_data = self._get_json("videos", {
                            "part": "snippet,statistics",
                            "id": ",".join(vids_ids),
                        })
                        vs, ers = [], []
                        for v_item in v_data.get("items", []):
                            v_st = v_item.get("statistics") or {}
                            v_sn = v_item.get("snippet") or {}
                            recent_titles.append(str(v_sn.get("title") or ""))
                            pub = v_sn.get("publishedAt")
                            if pub and (last_pub is None or pub > last_pub):
                                last_pub = pub
                            if "viewCount" in v_st:
                                vc = float(v_st["viewCount"])
                                vs.append(vc)
                                if vc > 0 and "likeCount" in v_st:
                                    lc = float(v_st["likeCount"])
                                    cc = float(v_st["commentCount"]) if "commentCount" in v_st else 0.0
                                    ers.append(((lc + cc) / vc) * 100.0)
                        recent_n = len(vs)
                        if vs:
                            avg_v = float(np.mean(vs))
                            med_v = float(np.median(vs))
                        if ers:
                            er_pct = float(np.median(ers))
                except DiscoveryProviderError:
                    # Preserve channel metadata cleanly if video lookup hits quota; never fabricate stats!
                    pass

            results.append({
                "platform": "YouTube",
                "channel_id": cid,
                "username": custom_url,
                "profile_url": f"https://www.youtube.com/channel/{cid}",
                "creator_name": str(snip.get("title") or cid),
                "profile_image_url": img_url,
                "domain": domain_hint or "Unknown",
                "subscribers": subs,
                "avg_views": avg_v,
                "median_views": med_v,
                "engagement_rate_pct": er_pct,
                "recent_posts_count": recent_n,
                "total_video_count": total_vids,
                "last_published_at": last_pub,
                "recent_titles": recent_titles,
                "channel_description": str(snip.get("description") or "")[:400],
                "discovery_source": self.name,
                "discovery_query": found_cids.get(cid, ""),
                "classification": "unseen",
            })

        return results
