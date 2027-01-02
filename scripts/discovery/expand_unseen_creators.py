"""Project Phoenix: Resumable Unseen YouTube Creator Expansion System.

Target: 50 genuinely unseen YouTube creators per domain across 10 domains
(500 domain-level placements). Never fabricates creators or metrics.

Design principles:
  - Reuses existing YouTubeDataAPIProvider, InternalDatasetProvider,
    CreatorDeduplicator, validate_and_predict_creator, score_and_rank_creators.
  - Canonical YouTube channel_id is the primary deduplication key.
  - One canonical creator record per globally unique channel; cross-domain
    creators carry multiple entries in `domain_tags` (placements != unique count).
  - Domain relevance is verified from recent publicly observable YouTube video
    titles & descriptions — channel name or bio alone is NEVER sufficient.
  - Strictly separates observed metrics, calculated engagement (raw + Bayesian
    smoothed), and model-generated estimates. Missing metrics stay None.
  - Tracks YouTube Data API v3 quota units explicitly (search=100, others=1),
    caches search results, checkpoints progress after every query, and stops
    cleanly on HTTP 403/429 quota errors without marking failed runs as empty.
  - Preserves MIN_SUBSCRIBERS=4000 for campaign eligibility while retaining
    smaller creators flagged `below_minimum_audience_threshold`.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(BASE_DIR))

from scripts.discovery.deduplicator import (
    CreatorDeduplicator,
    compute_identity_key,
    normalize_handle,
    normalize_text,
    normalize_url,
)
from scripts.discovery.providers import DiscoveryProviderError, InternalDatasetProvider, YouTubeDataAPIProvider
from scripts.discovery.ranker import score_and_rank_creators
from scripts.discovery.validator_and_predictor import (
    DEFAULT_MIN_SUBSCRIBERS,
    validate_and_predict_creator,
)

# Paths (isolated under data/discovery/ — never modifies master_creators.csv or processed datasets)
DISCOVERY_DIR = BASE_DIR / "data" / "discovery"
CHECKPOINT_PATH = DISCOVERY_DIR / "expansion_checkpoint.json"
CACHE_PATH = DISCOVERY_DIR / "expansion_query_cache.json"
REGISTRY_PATH = DISCOVERY_DIR / "unseen_creators_registry.json"
PLACEMENTS_PATH = DISCOVERY_DIR / "domain_placements.json"
MASTER_CREATORS_PATH = BASE_DIR / "data" / "master_creators.csv"
PROCESSED_VIDEOS_PATH = BASE_DIR / "data" / "processed" / "processed_videos.csv"
DB_PATH = BASE_DIR / "database" / "spend_it_right.db"

# Standard YouTube Data API v3 quota unit costs (official documentation)
QUOTA_COST_SEARCH = 100
QUOTA_COST_CHANNELS = 1
QUOTA_COST_PLAYLIST_ITEMS = 1
QUOTA_COST_VIDEOS = 1
DEFAULT_DAILY_QUOTA_BUDGET = 9_500  # Leave safety headroom below 10,000 free daily units

# 10 Target Domains with focused discovery queries, unambiguous domain-specific signals,
# and strong multi-word phrases. Ambiguous single words (e.g., reel, iso, class, gate,
# course, explained, learn, english, history, growth, brand, business, guide, home, routine,
# live, pro, stream, standalone camera/photo/shoot/creative) are intentionally excluded.
DOMAIN_SPECS: dict[str, dict[str, Any]] = {
    "Technology & Gadgets": {
        "target": 50,
        "core_domain": "Technology",
        "queries": [
            "India smartphone unboxing review hindi",
            "Indian tech gadget reviewer channel",
            "India laptop review tech channel",
            "Indian android phone camera test",
            "India earbuds smartwatch review",
            "Indian tech news AI tools channel",
        ],
        "content_keywords": [
            "smartphone", "smartphones", "iphone", "android", "samsung", "oneplus", "xiaomi",
            "redmi", "realme", "pixel", "iqoo", "vivo", "oppo", "laptop", "laptops", "macbook",
            "gadget", "gadgets", "unboxing", "earbuds", "tws", "smartwatch", "tablet", "ipad",
            "gpu", "processor", "snapdragon", "pc build", "monitor", "keyboard", "headphones",
            "charger", "chipset", "motherboard", "ryzen", "intel", "tech review",
        ],
        "strong_phrases": [
            "camera test", "battery test", "speed test", "full review", "phone unboxing",
            "smartphone review", "laptop review", "pc build", "budget smartphone", "gaming phone",
        ],
    },
    "Finance & Investment": {
        "target": 50,
        "core_domain": "Finance",
        "queries": [
            "India personal finance channel hindi",
            "Indian stock market investing education",
            "India mutual fund SIP explained",
            "Indian tax planning wealth management",
            "India financial literacy nifty sensex",
            "India ETF index fund investing",
        ],
        "content_keywords": [
            "finance", "investing", "investment", "stocks", "mutual fund", "mutual funds",
            "sip", "nifty", "sensex", "share market", "stock market", "portfolio", "wealth",
            "savings", "tax", "itr", "etf", "index fund", "dividend", "compound interest",
            "retirement", "pension", "ppf", "nps", "demat", "trading", "credit card",
            "emi", "insurance", "inflation", "equity", "bonds", "sebi",
        ],
        "strong_phrases": [
            "personal finance", "stock market", "mutual fund", "index fund", "share market",
            "tax planning", "wealth management", "financial freedom", "financial literacy",
            "compound interest", "nifty 50", "credit card", "income tax",
        ],
    },
    "Fitness & Nutrition": {
        "target": 50,
        "core_domain": "Fitness",
        "queries": [
            "India gym workout fitness channel",
            "Indian nutrition diet fat loss",
            "India muscle building strength training",
            "Indian calisthenics home workout",
            "India yoga mobility fitness coach",
            "Indian sports nutrition protein guide",
        ],
        "content_keywords": [
            "workout", "workouts", "fitness", "gym", "exercise", "exercises", "muscle",
            "fat loss", "weight loss", "diet", "nutrition", "protein", "calories", "bulking",
            "cutting", "cardio", "strength training", "yoga", "pilates", "calisthenics",
            "abs", "hypertrophy", "mobility", "stretching", "marathon", "transformation",
            "supplement", "supplements", "creatine", "whey", "biceps", "deadlift", "squat",
        ],
        "strong_phrases": [
            "fat loss", "weight loss", "muscle building", "strength training", "home workout",
            "gym workout", "diet plan", "protein intake", "calorie deficit", "push pull",
            "full body workout", "workout routine", "body transformation",
        ],
    },
    "Beauty & Skincare": {
        "target": 50,
        "core_domain": "Beauty",
        "queries": [
            "India skincare routine dermatologist",
            "Indian makeup tutorial beauty channel",
            "India skincare product review hindi",
            "Indian haircare natural skincare",
            "India sunscreen serum moisturizer review",
            "Indian bridal makeup beauty tips",
        ],
        "content_keywords": [
            "skincare", "skin care", "makeup", "beauty", "serum", "sunscreen", "moisturizer",
            "cleanser", "toner", "retinol", "niacinamide", "vitamin c", "acne", "pigmentation",
            "haircare", "hair care", "shampoo", "hairfall", "lipstick", "foundation",
            "concealer", "eyeshadow", "mascara", "blush", "cosmetics", "facial", "dermatologist",
            "grooming", "paraben", "spf", "kbeauty", "exfoliate", "salicylic", "hyaluronic",
        ],
        "strong_phrases": [
            "skincare routine", "skin care", "makeup tutorial", "haircare routine",
            "bridal makeup", "sunscreen review", "acne treatment", "vitamin c serum",
            "beauty tips", "sensitive skin", "oily skin", "dry skin",
        ],
    },
    "Travel & Tourism": {
        "target": 50,
        "core_domain": "Travel",
        "queries": [
            "India travel vlogs solo backpacker",
            "Indian budget travel itinerary guide",
            "India hill station road trip vlog",
            "Indian international travel vlog hindi",
            "India hidden places tourism guide",
            "India trekking camping adventure vlog",
        ],
        "content_keywords": [
            "travel", "tourism", "itinerary", "destination", "resort", "road trip",
            "solo travel", "backpack", "backpacking", "backpacker", "budget travel",
            "trek", "trekking", "camping", "kashmir", "ladakh", "goa", "kerala", "himachal",
            "rajasthan", "europe", "thailand", "bali", "vietnam", "dubai", "visa",
            "hostel", "homestay", "sightseeing", "flight", "manali", "rishikesh",
        ],
        "strong_phrases": [
            "travel vlog", "travel guide", "budget travel", "solo travel", "road trip",
            "places to visit", "travel itinerary", "hill station", "things to do",
            "backpacking india", "hidden places", "complete itinerary",
        ],
    },
    "Food & Lifestyle": {
        "target": 50,
        "core_domain": "Food",
        "queries": [
            "India cooking recipes home chef",
            "Indian street food vlog channel",
            "India vegetarian recipe healthy meals",
            "Indian kitchen hacks meal prep",
            "India regional food lifestyle vlog",
            "Indian dessert baking recipe channel",
        ],
        "content_keywords": [
            "recipe", "recipes", "cooking", "street food", "kitchen", "chef", "breakfast",
            "lunch", "dinner", "snack", "snacks", "curry", "biryani", "paneer", "masala",
            "dessert", "cake", "baking", "tiffin", "thali", "restaurant", "cafe", "foodie",
            "homemade", "chutney", "roti", "dosa", "meal prep", "paratha", "sambar",
        ],
        "strong_phrases": [
            "street food", "easy recipe", "healthy recipe", "meal prep", "home chef",
            "indian food", "food vlog", "cooking recipe", "kitchen hacks", "paneer recipe",
            "dessert recipe", "breakfast recipe",
        ],
    },
    "Education & Learning": {
        "target": 50,
        "core_domain": "Education",
        "queries": [
            "India education science explainer channel",
            "Indian UPSC JEE NEET preparation",
            "India coding programming tutorial hindi",
            "Indian mathematics physics teacher",
            "India english learning study tips",
            "Indian history geography explainer",
        ],
        "content_keywords": [
            "upsc", "jee", "neet", "ssc", "ncert", "syllabus", "maths", "mathematics",
            "physics", "chemistry", "biology", "geography", "coding", "programming",
            "python", "java", "grammar", "vocabulary", "lecture", "lesson", "exam",
            "tuition", "calculus", "algebra", "trigonometry", "dsa", "algorithm",
            "textbook", "revision", "mock test", "aptitude",
        ],
        "strong_phrases": [
            "exam preparation", "upsc preparation", "jee mains", "neet preparation",
            "ncert class", "full course", "crash course", "study tips", "step by step tutorial",
            "coding tutorial", "python tutorial", "english grammar", "mock test",
            "cbse class", "board exam",
        ],
    },
    "Gaming & Entertainment": {
        "target": 50,
        "core_domain": "Gaming",
        "queries": [
            "India gaming channel BGMI gameplay",
            "Indian PC gaming live stream",
            "India minecraft GTA V gameplay hindi",
            "Indian esports valorant gaming",
            "India console game review hindi",
            "Indian gaming comedy entertainment",
        ],
        "content_keywords": [
            "gaming", "gamer", "gameplay", "bgmi", "pubg", "free fire", "minecraft",
            "gta", "gta v", "gta 5", "valorant", "cod", "call of duty", "fortnite",
            "esports", "tournament", "livestream", "clutch", "rank push", "ps5", "xbox",
            "nintendo", "steam", "pc game", "indie game", "horror game", "walkthrough",
            "playthrough", "controller", "multiplayer", "fps", "headshot",
        ],
        "strong_phrases": [
            "bgmi gameplay", "gta 5", "gta v", "free fire", "call of duty", "rank push",
            "funny moments", "pc game", "horror game", "indie game", "esports tournament",
            "gameplay walkthrough", "mobile gaming",
        ],
    },
    "Business & Entrepreneurship": {
        "target": 50,
        "core_domain": "Business",
        "queries": [
            "India startup business case study",
            "Indian entrepreneurship podcast channel",
            "India ecommerce D2C brand building",
            "Indian small business ideas hindi",
            "India marketing growth strategy channel",
            "India founder interview business story",
        ],
        "content_keywords": [
            "startup", "startups", "entrepreneur", "entrepreneurship", "founder", "founders",
            "case study", "marketing", "revenue", "ecommerce", "d2c", "dropshipping", "saas",
            "funding", "investor", "vc", "pitch", "shark tank", "side hustle", "agency",
            "freelance", "freelancing", "small business", "franchise", "manufacturing",
            "export", "b2b", "b2c", "bootstrap", "unit economics",
        ],
        "strong_phrases": [
            "case study", "business model", "business ideas", "small business",
            "startup story", "shark tank", "side hustle", "brand building",
            "digital marketing", "founder interview", "revenue model", "d2c brand",
        ],
    },
    "Photography & Creativity": {
        "target": 50,
        "core_domain": "Photography",
        "queries": [
            "India photography tutorial camera tips",
            "Indian filmmaking cinematography channel",
            "India photo editing lightroom tutorial",
            "Indian video editing premiere pro",
            "India portrait street photography",
            "Indian mobile photography creative reels",
        ],
        "content_keywords": [
            "photography", "dslr", "mirrorless", "fujifilm", "lightroom", "photoshop",
            "color grading", "cinematography", "filmmaking", "video editing", "premiere pro",
            "davinci", "after effects", "shutter speed", "aperture", "gimbal", "broll",
            "wedding photography", "mobile photography", "street photography",
            "portrait photography", "product photography", "bokeh", "composition",
            "lighting setup", "lens review", "raw photo",
        ],
        "strong_phrases": [
            "street photography", "portrait photography", "wedding photography",
            "mobile photography", "photo editing", "video editing", "color grading",
            "lightroom tutorial", "photoshop tutorial", "premiere pro", "after effects",
            "davinci resolve", "photography tutorial", "photography tips", "camera settings",
            "lighting setup", "cinematic broll", "lens review",
        ],
    },
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _load_json(path: Path, default: Any) -> Any:
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return default
    return default


def _save_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


class QuotaTracker:
    """Tracks exact YouTube Data API v3 quota units consumed in this run & cumulatively."""

    def __init__(self, initial_units: int = 0, max_units: int = DEFAULT_DAILY_QUOTA_BUDGET):
        self.used_units = int(initial_units)
        self.run_units = 0
        self.max_units = int(max_units)
        self.calls: dict[str, int] = {"search": 0, "channels": 0, "playlistItems": 0, "videos": 0}
        self.errors: list[str] = []

    def can_spend(self, units: int) -> bool:
        return (self.used_units + units) <= self.max_units

    def record(self, endpoint: str, units: int) -> None:
        self.used_units += units
        self.run_units += units
        self.calls[endpoint] = self.calls.get(endpoint, 0) + 1

    def to_dict(self) -> dict[str, Any]:
        return {
            "total_units_used": self.used_units,
            "run_units_used": self.run_units,
            "budget_limit": self.max_units,
            "estimated_remaining": max(0, self.max_units - self.used_units),
            "calls_by_endpoint": self.calls,
            "error_count": len(self.errors),
            "recent_errors": self.errors[-10:],
        }


class QuotaAwareYouTubeProvider(YouTubeDataAPIProvider):
    """Subclasses existing YouTubeDataAPIProvider to add quota accounting and full video stats."""

    def __init__(
        self,
        quota: QuotaTracker,
        api_key: str | None = None,
        timeout_sec: float = 12.0,
        max_retries: int = 2,
    ):
        super().__init__(api_key=api_key, timeout_sec=timeout_sec, max_retries=max_retries)
        self.quota = quota

    def _get_json_tracked(self, endpoint: str, params: dict[str, Any], cost: int) -> dict[str, Any]:
        if not self.quota.can_spend(cost):
            raise DiscoveryProviderError(
                f"Local quota budget reached ({self.quota.used_units}/{self.quota.max_units} units) before {endpoint}."
            )
        data = super()._get_json(endpoint, params)
        self.quota.record(endpoint, cost)
        return data

    def search_channels(self, query: str, max_results: int = 25, region_code: str = "IN") -> list[str]:
        """Single search.list call (100 quota units) returning canonical channel IDs."""
        data = self._get_json_tracked(
            "search",
            {
                "part": "snippet",
                "type": "channel",
                "q": query,
                "maxResults": max(1, min(50, max_results)),
                "regionCode": region_code,
            },
            QUOTA_COST_SEARCH,
        )
        cids: list[str] = []
        for item in data.get("items", []):
            cid = str((item.get("id") or {}).get("channelId") or "").strip()
            if cid and cid not in cids:
                cids.append(cid)
        return cids

    def fetch_channel_profiles(
        self,
        channel_ids: list[str],
        discovery_query: str = "",
        domain_hint: str = "",
        recent_video_limit: int = 12,
    ) -> list[dict[str, Any]]:
        """Batch-fetches channels (1 unit per 50) + recent video titles, descriptions & real metrics."""
        if not channel_ids:
            return []

        results: list[dict[str, Any]] = []
        for i in range(0, len(channel_ids), 50):
            batch = channel_ids[i : i + 50]
            ch_data = self._get_json_tracked(
                "channels",
                {"part": "snippet,statistics,contentDetails", "id": ",".join(batch)},
                QUOTA_COST_CHANNELS,
            )
            for ch in ch_data.get("items", []):
                cid = str(ch.get("id") or "").strip()
                if not cid:
                    continue
                snip = ch.get("snippet") or {}
                stats = ch.get("statistics") or {}
                uploads_pl = ((ch.get("contentDetails") or {}).get("relatedPlaylists") or {}).get("uploads")
                subs_hidden = bool(stats.get("hiddenSubscriberCount", False))
                subs = int(stats["subscriberCount"]) if (not subs_hidden and "subscriberCount" in stats) else None
                total_vids = int(stats["videoCount"]) if "videoCount" in stats else None
                custom_url = str(snip.get("customUrl") or "").strip()
                thumbs = snip.get("thumbnails") or {}
                img_url = str((thumbs.get("medium") or thumbs.get("default") or {}).get("url") or "")

                avg_v = med_v = er_pct = None
                total_likes_obs = total_comments_obs = None
                recent_titles: list[str] = []
                recent_descriptions: list[str] = []
                recent_video_ids: list[str] = []
                recent_upload_dates: list[str] = []
                recent_n = 0
                last_pub = None

                if uploads_pl:
                    try:
                        pl_data = self._get_json_tracked(
                            "playlistItems",
                            {
                                "part": "contentDetails,snippet",
                                "playlistId": uploads_pl,
                                "maxResults": max(1, min(20, recent_video_limit)),
                            },
                            QUOTA_COST_PLAYLIST_ITEMS,
                        )
                        vids_ids = [
                            str((it.get("contentDetails") or {}).get("videoId") or "").strip()
                            for it in pl_data.get("items", [])
                        ]
                        vids_ids = [v for v in vids_ids if v]
                        if vids_ids:
                            v_data = self._get_json_tracked(
                                "videos",
                                {"part": "snippet,statistics", "id": ",".join(vids_ids)},
                                QUOTA_COST_VIDEOS,
                            )
                            vs: list[float] = []
                            ers: list[float] = []
                            likes_list: list[int] = []
                            comments_list: list[int] = []
                            for v_item in v_data.get("items", []):
                                v_st = v_item.get("statistics") or {}
                                v_sn = v_item.get("snippet") or {}
                                vid = str(v_item.get("id") or "").strip()
                                if vid:
                                    recent_video_ids.append(vid)
                                recent_titles.append(str(v_sn.get("title") or ""))
                                recent_descriptions.append(str(v_sn.get("description") or "")[:300])
                                pub = v_sn.get("publishedAt")
                                if pub:
                                    recent_upload_dates.append(str(pub))
                                    if last_pub is None or str(pub) > str(last_pub):
                                        last_pub = str(pub)
                                if "viewCount" in v_st:
                                    vc = float(v_st["viewCount"])
                                    vs.append(vc)
                                    has_l = "likeCount" in v_st
                                    has_c = "commentCount" in v_st
                                    lc = float(v_st["likeCount"]) if has_l else None
                                    cc = float(v_st["commentCount"]) if has_c else None
                                    if has_l and lc is not None:
                                        likes_list.append(int(lc))
                                    if has_c and cc is not None:
                                        comments_list.append(int(cc))
                                    # Compute ER only when likes are actually observed (never treat missing likes as 0)
                                    if vc > 0 and lc is not None:
                                        ers.append(((lc + (cc if cc is not None else 0.0)) / vc) * 100.0)
                            recent_n = len(vs)
                            if vs:
                                avg_v = round(float(np.mean(vs)), 2)
                                med_v = round(float(np.median(vs)), 2)
                            if ers:
                                er_pct = round(float(np.median(ers)), 3)
                            if likes_list:
                                total_likes_obs = int(sum(likes_list))
                            if comments_list:
                                total_comments_obs = int(sum(comments_list))
                    except DiscoveryProviderError as exc:
                        # Record quota/video error explicitly; leave missing stats as None
                        self.quota.errors.append(f"{cid}: {exc}")
                        if "HTTP 403" in str(exc) or "HTTP 429" in str(exc) or "quota budget reached" in str(exc).lower():
                            raise

                results.append({
                    "platform": "YouTube",
                    "channel_id": cid,
                    "username": custom_url,
                    "profile_url": f"https://www.youtube.com/channel/{cid}",
                    "creator_name": str(snip.get("title") or cid),
                    "profile_image_url": img_url,
                    "domain": domain_hint,
                    "subscribers": subs,
                    "avg_views": avg_v,
                    "median_views": med_v,
                    "engagement_rate_pct": er_pct,
                    "recent_posts_count": recent_n,
                    "total_video_count": total_vids,
                    "last_published_at": last_pub,
                    "recent_titles": recent_titles,
                    "recent_descriptions": recent_descriptions,
                    "recent_video_ids": recent_video_ids,
                    "recent_upload_dates": recent_upload_dates,
                    "observed_recent_likes_sum": total_likes_obs,
                    "observed_recent_comments_sum": total_comments_obs,
                    "channel_description": str(snip.get("description") or "")[:400],
                    "discovery_source": self.name,
                    "discovery_query": discovery_query,
                    "classification": "unseen",
                })
        return results


def verify_video_content_relevance(
    creator: dict[str, Any],
    target_domain: str,
    min_matching_videos: int = 2,
    min_ratio: float = 0.25,
    min_distinct_signals: int = 2,
) -> tuple[bool, dict[str, Any]]:
    """Verify domain relevance from RECENT VIDEO TITLES & DESCRIPTIONS ONLY.

    Strict two-signal policy:
      - Channel name and channel bio alone CANNOT qualify a creator.
      - Ambiguous single words are excluded from DOMAIN_SPECS.
      - To earn `validated_relevant`, a creator must have:
          (a) >= min_matching_videos recent videos matching (>= min_ratio), AND
          (b) >= min_distinct_signals distinct domain-specific keywords OR at least
              one strong multi-word phrase appearing in >= 2 recent videos.
      - Partial/borderline matches (1 signal in 2+ videos, or below ratio with strong
        phrase evidence) are flagged `needs_manual_review` (never auto-counted as validated).
      - Everything else is `rejected_irrelevant`.
    """
    spec = DOMAIN_SPECS.get(target_domain)
    if not spec:
        return False, {
            "audit_status": "rejected_irrelevant",
            "reason": f"Unknown domain '{target_domain}'",
            "videos_checked": 0,
            "matching_videos": 0,
            "match_ratio": 0.0,
            "matched_keywords": [],
            "matched_phrases": [],
            "distinct_keywords": 0,
        }

    keywords = spec["content_keywords"]
    strong_phrases = spec.get("strong_phrases") or []
    titles = creator.get("recent_titles") or []
    descs = creator.get("recent_descriptions") or []
    n_videos = len(titles)
    if n_videos == 0:
        return False, {
            "audit_status": "rejected_irrelevant",
            "reason": "No recent public videos available to verify domain relevance.",
            "videos_checked": 0,
            "matching_videos": 0,
            "match_ratio": 0.0,
            "matched_keywords": [],
            "matched_phrases": [],
            "distinct_keywords": 0,
        }

    kw_patterns = [(kw, re.compile(rf"(?<!\w){re.escape(kw)}(?!\w)")) for kw in keywords]
    ph_patterns = [(ph, re.compile(rf"(?<!\w){re.escape(ph)}(?!\w)")) for ph in strong_phrases]

    matching_videos = 0
    matched_kw_counts: dict[str, int] = {}
    matched_ph_counts: dict[str, int] = {}
    for idx, title in enumerate(titles):
        desc = descs[idx] if idx < len(descs) else ""
        text = f"{title} {desc}".lower()
        hits = [kw for kw, pat in kw_patterns if pat.search(text)]
        ph_hits = [ph for ph, pat in ph_patterns if pat.search(text)]
        if hits or ph_hits:
            matching_videos += 1
            for h in hits:
                matched_kw_counts[h] = matched_kw_counts.get(h, 0) + 1
            for ph in ph_hits:
                matched_ph_counts[ph] = matched_ph_counts.get(ph, 0) + 1

    match_ratio = matching_videos / n_videos
    req_matches = min(min_matching_videos, n_videos)
    distinct_kws = len(matched_kw_counts)
    strong_phrase_hits = [ph for ph, cnt in matched_ph_counts.items() if cnt >= min(2, n_videos)]

    two_signal_ok = distinct_kws >= min_distinct_signals
    phrase_ok = len(strong_phrase_hits) >= 1
    top_kws = [k for k, _ in sorted(matched_kw_counts.items(), key=lambda x: -x[1])[:8]]
    top_phs = [p for p, _ in sorted(matched_ph_counts.items(), key=lambda x: -x[1])[:5]]

    if (matching_videos >= req_matches) and (match_ratio >= min_ratio) and (two_signal_ok or phrase_ok):
        audit_status = "validated_relevant"
        passed = True
        reason = (
            f"Verified {matching_videos}/{n_videos} recent videos ({match_ratio:.0%}) "
            f"with {distinct_kws} distinct keyword(s) {top_kws}"
            + (f" and strong phrase(s) {top_phs}." if top_phs else ".")
        )
    elif (matching_videos >= req_matches and distinct_kws == 1) or (len(matched_ph_counts) >= 1 and matching_videos >= 1):
        audit_status = "needs_manual_review"
        passed = False
        reason = (
            f"Borderline: {matching_videos}/{n_videos} recent videos ({match_ratio:.0%}) matched "
            f"single/weak signal {top_kws or top_phs}; requires manual review."
        )
    else:
        audit_status = "rejected_irrelevant"
        passed = False
        reason = (
            f"Rejected: only {matching_videos}/{n_videos} recent videos ({match_ratio:.0%}) "
            f"match '{target_domain}' ({top_kws})."
        )

    return passed, {
        "audit_status": audit_status,
        "reason": reason,
        "videos_checked": n_videos,
        "matching_videos": matching_videos,
        "match_ratio": round(match_ratio, 3),
        "matched_keywords": top_kws,
        "matched_phrases": top_phs,
        "distinct_keywords": distinct_kws,
    }


def load_baseline_deduplicator(db_path: Path = DB_PATH) -> tuple[CreatorDeduplicator, int]:
    """Build baseline deduplicator from master_creators.csv + existing rows in discovery DB."""
    creators_df = pd.read_csv(MASTER_CREATORS_PATH)
    videos_df = pd.read_csv(PROCESSED_VIDEOS_PATH) if PROCESSED_VIDEOS_PATH.exists() else pd.DataFrame(columns=["channel_id", "views", "likes", "comments", "published_at", "title"])
    internal = InternalDatasetProvider(creators_df, videos_df).get_all_internal()

    if db_path.exists():
        try:
            con = sqlite3.connect(str(db_path))
            cur = con.cursor()
            cur.execute(
                "SELECT channel_id, username, profile_url, creator_name, platform FROM discovered_creators WHERE classification = 'existing'"
            )
            for cid, usern, purl, cname, plat in cur.fetchall():
                internal.append({
                    "platform": plat or "YouTube",
                    "channel_id": cid or "",
                    "username": usern or "",
                    "profile_url": purl or "",
                    "creator_name": cname or "",
                    "classification": "existing",
                })
            con.close()
        except Exception:
            pass

    return CreatorDeduplicator(internal), len(creators_df)


def sync_to_sqlite(registry: dict[str, dict[str, Any]], db_path: Path = DB_PATH) -> int:
    """Idempotently persist canonical unseen creator records to discovered_creators table."""
    if not db_path.exists() or not registry:
        return 0
    con = sqlite3.connect(str(db_path))
    cur = con.cursor()
    upserted = 0
    now = _now_iso()
    for cid, rec in registry.items():
        ikey = rec.get("identity_key") or compute_identity_key(rec)
        cur.execute("SELECT id FROM discovered_creators WHERE identity_key = ?", (ikey,))
        row = cur.fetchone()
        primary_domain = (rec.get("domain_tags") or [rec.get("domain", "")])[0]
        flags_json = json.dumps(rec.get("flags") or [])
        breakdown_json = json.dumps(rec.get("data_breakdown") or {})
        if row:
            cur.execute(
                """UPDATE discovered_creators SET
                   validation_status=?, domain=?, subscribers=?, avg_views=?, median_views=?,
                   engagement_rate_pct=?, recent_posts_count=?, total_video_count=?,
                   last_published_at=?, domain_relevance_score=?, topic_relevance_score=?,
                   trust_status=?, trust_score=?, prediction_confidence=?, predicted_views=?,
                   prediction_note=?, estimated_cost_inr=?, unified_rank_score=?,
                   recommendation_explanation=?, flags_json=?, data_breakdown_json=?, updated_at=?
                   WHERE identity_key=?""",
                (
                    rec.get("validation_status", "incomplete"),
                    primary_domain,
                    rec.get("subscribers"),
                    rec.get("avg_views"),
                    rec.get("median_views"),
                    rec.get("engagement_rate_pct"),
                    rec.get("recent_posts_count"),
                    rec.get("total_video_count"),
                    rec.get("last_published_at"),
                    float(rec.get("domain_relevance_score") or 0.0),
                    float(rec.get("topic_relevance_score") or 0.0),
                    rec.get("trust_status", "unverified_external"),
                    rec.get("trust_score"),
                    rec.get("prediction_confidence", "insufficient_data"),
                    rec.get("predicted_views"),
                    rec.get("prediction_note", ""),
                    rec.get("estimated_cost_inr"),
                    float(rec.get("unified_rank_score") or 0.0),
                    rec.get("recommendation_explanation", ""),
                    flags_json,
                    breakdown_json,
                    now,
                    ikey,
                ),
            )
        else:
            cur.execute(
                """INSERT INTO discovered_creators (
                   identity_key, platform, channel_id, username, profile_url, creator_name,
                   profile_image_url, classification, validation_status, discovery_source,
                   discovery_query, domain, subscribers, avg_views, median_views,
                   engagement_rate_pct, recent_posts_count, total_video_count, last_published_at,
                   domain_relevance_score, topic_relevance_score, trust_status, trust_score,
                   prediction_confidence, predicted_views, prediction_note, estimated_cost_inr,
                   unified_rank_score, recommendation_explanation, flags_json, data_breakdown_json,
                   discovered_at, updated_at
                   ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    ikey,
                    rec.get("platform", "YouTube"),
                    cid,
                    rec.get("username", ""),
                    rec.get("profile_url", ""),
                    rec.get("creator_name", cid),
                    rec.get("profile_image_url", ""),
                    "unseen",
                    rec.get("validation_status", "incomplete"),
                    rec.get("discovery_source", "youtube_data_api_v3"),
                    rec.get("discovery_query", ""),
                    primary_domain,
                    rec.get("subscribers"),
                    rec.get("avg_views"),
                    rec.get("median_views"),
                    rec.get("engagement_rate_pct"),
                    rec.get("recent_posts_count"),
                    rec.get("total_video_count"),
                    rec.get("last_published_at"),
                    float(rec.get("domain_relevance_score") or 0.0),
                    float(rec.get("topic_relevance_score") or 0.0),
                    rec.get("trust_status", "unverified_external"),
                    rec.get("trust_score"),
                    rec.get("prediction_confidence", "insufficient_data"),
                    rec.get("predicted_views"),
                    rec.get("prediction_note", ""),
                    rec.get("estimated_cost_inr"),
                    float(rec.get("unified_rank_score") or 0.0),
                    rec.get("recommendation_explanation", ""),
                    flags_json,
                    breakdown_json,
                    rec.get("discovered_at", now),
                    now,
                ),
            )
        upserted += 1
    con.commit()
    con.close()
    return upserted


def build_summary_report(
    registry: dict[str, dict[str, Any]],
    placements: dict[str, list[str]],
    checkpoint: dict[str, Any],
    baseline_count: int,
    target_per_domain: int = 50,
) -> dict[str, Any]:
    """Compute exact per-domain and global metrics — never inflates cross-domain counts."""
    domain_stats_ck = checkpoint.get("domain_stats") or {}
    rows = []
    total_placements = 0
    for dom in DOMAIN_SPECS:
        cids = placements.get(dom, [])
        unique_dom_cids = list(dict.fromkeys(cids))
        validated_unseen = len(unique_dom_cids)
        total_placements += validated_unseen
        eligible = sum(1 for c in unique_dom_cids if registry.get(c, {}).get("eligible_for_recommendations"))
        below_4k = sum(1 for c in unique_dom_cids if registry.get(c, {}).get("below_minimum_audience_threshold"))
        ds = domain_stats_ck.get(dom, {})
        rows.append({
            "domain": dom,
            "target": target_per_domain,
            "existing_baseline_excluded": int(ds.get("existing_excluded", 0)),
            "validated_unseen": validated_unseen,
            "campaign_eligible": eligible,
            "below_4k": below_4k,
            "rejected": int(ds.get("rejected_relevance", 0)) + int(ds.get("rejected_validation", 0)),
            "rejected_relevance": int(ds.get("rejected_relevance", 0)),
            "incomplete": int(ds.get("incomplete", 0)),
            "duplicates_prevented": int(ds.get("duplicates_prevented", 0)),
            "remaining": max(0, target_per_domain - validated_unseen),
        })

    cross_domain = [cid for cid, r in registry.items() if len(r.get("domain_tags") or []) > 1]
    n_unique = len(registry)
    obs_cov = {
        "subscribers": sum(1 for r in registry.values() if r.get("subscribers") is not None),
        "avg_views": sum(1 for r in registry.values() if r.get("avg_views") is not None),
        "engagement_rate_pct": sum(1 for r in registry.values() if r.get("engagement_rate_pct") is not None),
        "observed_recent_likes_sum": sum(1 for r in registry.values() if r.get("observed_recent_likes_sum") is not None),
        "observed_recent_comments_sum": sum(1 for r in registry.values() if r.get("observed_recent_comments_sum") is not None),
    }

    return {
        "generated_at": _now_iso(),
        "baseline_master_creators": baseline_count,
        "target_per_domain": target_per_domain,
        "total_target_placements": target_per_domain * len(DOMAIN_SPECS),
        "global_unique_unseen_creators": n_unique,
        "total_domain_placements": total_placements,
        "cross_domain_creators_count": len(cross_domain),
        "observed_metric_coverage": obs_cov,
        "domains": rows,
        "quota": checkpoint.get("quota", {}),
        "completed_queries_count": len(checkpoint.get("completed_queries") or []),
        "failed_queries": checkpoint.get("failed_queries") or [],
    }


def run_expansion(
    target_per_domain: int = 10,
    domains: list[str] | None = None,
    max_quota_units: int = DEFAULT_DAILY_QUOTA_BUDGET,
    max_results_per_query: int = 25,
    min_subscribers: int = DEFAULT_MIN_SUBSCRIBERS,
    dry_run: bool = False,
    sync_db: bool = True,
) -> dict[str, Any]:
    """Run resumable incremental unseen creator expansion."""
    DISCOVERY_DIR.mkdir(parents=True, exist_ok=True)
    registry: dict[str, dict[str, Any]] = _load_json(REGISTRY_PATH, {})
    placements: dict[str, list[str]] = _load_json(PLACEMENTS_PATH, {d: [] for d in DOMAIN_SPECS})
    query_cache: dict[str, list[str]] = _load_json(CACHE_PATH, {})
    checkpoint: dict[str, Any] = _load_json(
        CHECKPOINT_PATH,
        {"completed_queries": [], "failed_queries": [], "domain_stats": {}, "quota": {"total_units_used": 0}},
    )

    for d in DOMAIN_SPECS:
        placements.setdefault(d, [])

    dedup, baseline_count = load_baseline_deduplicator(DB_PATH)
    # Track canonical channel IDs & normalized handles/URLs/names from already-collected unseen creators
    unseen_handles: set[str] = {normalize_handle(r.get("username")) for r in registry.values() if r.get("username")}
    unseen_urls: set[str] = {normalize_url(r.get("profile_url")) for r in registry.values() if r.get("profile_url")}
    unseen_names: set[str] = {normalize_text(r.get("creator_name")) for r in registry.values() if r.get("creator_name")}

    quota = QuotaTracker(
        initial_units=int((checkpoint.get("quota") or {}).get("total_units_used", 0)),
        max_units=max_quota_units,
    )
    provider = QuotaAwareYouTubeProvider(quota=quota)

    target_domains = domains if domains else list(DOMAIN_SPECS.keys())
    completed_set: set[str] = set(checkpoint.get("completed_queries") or [])
    quota_halted = False

    def _persist_all() -> None:
        checkpoint["quota"] = quota.to_dict()
        checkpoint["completed_queries"] = sorted(completed_set)
        checkpoint["updated_at"] = _now_iso()
        _save_json(REGISTRY_PATH, registry)
        _save_json(PLACEMENTS_PATH, placements)
        _save_json(CACHE_PATH, query_cache)
        _save_json(CHECKPOINT_PATH, checkpoint)

    for dom in target_domains:
        if dom not in DOMAIN_SPECS:
            continue
        spec = DOMAIN_SPECS[dom]
        ds = checkpoint.setdefault("domain_stats", {}).setdefault(
            dom,
            {
                "existing_excluded": 0,
                "duplicates_prevented": 0,
                "rejected_relevance": 0,
                "rejected_validation": 0,
                "incomplete": 0,
            },
        )
        current_count = len(set(placements[dom]))
        if current_count >= target_per_domain:
            print(f"[SKIP] {dom}: already at {current_count}/{target_per_domain}")
            continue

        print(f"\n[DOMAIN] {dom} (current={current_count}, target={target_per_domain}, remaining={target_per_domain - current_count})")
        camp_input = {
            "campaign_name": f"Phoenix Expansion - {dom}",
            "domain": spec["core_domain"],
            "topics": spec["content_keywords"][:12],
            "target_location": "India",
        }

        # 1. Run THIS domain's own YouTube discovery queries FIRST (never pre-fill via cross-domain!)
        for q in spec["queries"]:
            if len(set(placements[dom])) >= target_per_domain or quota_halted:
                break
            q_key = f"{dom}||{q.lower().strip()}"
            if q_key in completed_set and q_key in query_cache:
                continue

            if dry_run:
                print(f"  [DRY-RUN] Would run query: {q}")
                continue

            # Retrieve canonical channel IDs (cache-first)
            if q_key in query_cache:
                cids = query_cache[q_key]
            else:
                try:
                    cids = provider.search_channels(q, max_results=max_results_per_query, region_code="IN")
                    query_cache[q_key] = cids
                except DiscoveryProviderError as exc:
                    msg = f"{q_key}: {exc}"
                    checkpoint.setdefault("failed_queries", []).append({"query": q_key, "error": str(exc), "at": _now_iso()})
                    quota.errors.append(msg)
                    print(f"  [ERROR] {msg}")
                    if "HTTP 403" in str(exc) or "HTTP 429" in str(exc) or "quota budget reached" in str(exc).lower():
                        quota_halted = True
                    _persist_all()
                    break

            # Split candidate IDs into: baseline existing (exclude), already in registry (check cross-domain), brand new (fetch)
            new_cids: list[str] = []
            for cid in cids:
                if dedup.is_existing({"platform": "YouTube", "channel_id": cid}):
                    ds["existing_excluded"] += 1
                    continue
                if cid in registry:
                    if cid in placements[dom]:
                        ds["duplicates_prevented"] += 1
                    else:
                        ok, rel_meta = verify_video_content_relevance(registry[cid], dom)
                        if ok and len(set(placements[dom])) < target_per_domain:
                            placements[dom].append(cid)
                            tags = registry[cid].setdefault("domain_tags", [])
                            if dom not in tags:
                                tags.append(dom)
                            registry[cid].setdefault("domain_relevance_evidence", {})[dom] = rel_meta
                    continue
                new_cids.append(cid)

            if new_cids:
                try:
                    profiles = provider.fetch_channel_profiles(
                        new_cids, discovery_query=q, domain_hint=spec["core_domain"], recent_video_limit=12
                    )
                except DiscoveryProviderError as exc:
                    msg = f"{q_key} (profiles): {exc}"
                    checkpoint.setdefault("failed_queries", []).append({"query": q_key, "error": str(exc), "at": _now_iso()})
                    quota.errors.append(msg)
                    print(f"  [ERROR] {msg}")
                    if "HTTP 403" in str(exc) or "HTTP 429" in str(exc) or "quota budget reached" in str(exc).lower():
                        quota_halted = True
                    _persist_all()
                    break

                for prof in profiles:
                    if len(set(placements[dom])) >= target_per_domain:
                        break
                    cid = prof["channel_id"]
                    # Final deduplication across baseline AND unseen handle/URL/name
                    if dedup.is_existing(prof):
                        ds["existing_excluded"] += 1
                        continue
                    h_norm = normalize_handle(prof.get("username"))
                    u_norm = normalize_url(prof.get("profile_url"))
                    n_norm = normalize_text(prof.get("creator_name"))
                    if cid in registry or (h_norm and h_norm in unseen_handles) or (u_norm and u_norm in unseen_urls) or (n_norm and n_norm in unseen_names):
                        ds["duplicates_prevented"] += 1
                        continue

                    # Mandatory recent-video-content domain relevance check
                    rel_ok, rel_meta = verify_video_content_relevance(prof, dom)
                    if not rel_ok:
                        ds["rejected_relevance"] += 1
                        continue

                    # Reuse existing validator & predictor (Bayesian ER smoothing + min 4K eligibility + suspicious checks)
                    evaluated = validate_and_predict_creator(prof, camp_input, min_subscribers=min_subscribers)
                    if evaluated["validation_status"] == "rejected":
                        ds["rejected_validation"] += 1
                        continue
                    if evaluated["validation_status"] == "incomplete":
                        ds["incomplete"] += 1

                    ranked = score_and_rank_creators([evaluated], min_relevance=0.0)[0]
                    ranked["identity_key"] = compute_identity_key(ranked)
                    ranked["domain_tags"] = [dom]
                    ranked["domain_relevance_evidence"] = {dom: rel_meta}
                    ranked["discovered_at"] = _now_iso()
                    # Keep observed likes/comments explicitly separate in data_breakdown
                    ranked["data_breakdown"]["externally_observed_public_metrics"]["observed_recent_likes_sum"] = prof.get("observed_recent_likes_sum")
                    ranked["data_breakdown"]["externally_observed_public_metrics"]["observed_recent_comments_sum"] = prof.get("observed_recent_comments_sum")

                    registry[cid] = ranked
                    placements[dom].append(cid)
                    if h_norm:
                        unseen_handles.add(h_norm)
                    if u_norm:
                        unseen_urls.add(u_norm)
                    if n_norm:
                        unseen_names.add(n_norm)

            completed_set.add(q_key)
            _persist_all()
            print(
                f"  query='{q}' -> domain_count={len(set(placements[dom]))}/{target_per_domain} "
                f"| global_unique={len(registry)} | quota_used={quota.used_units}/{quota.max_units}"
            )

        # 2. ONLY AFTER own discovery queries finish, consider cross-domain tagging with independent evidence
        if (not dry_run) and (not quota_halted) and len(set(placements[dom])) < target_per_domain:
            for cid, existing_rec in list(registry.items()):
                if len(set(placements[dom])) >= target_per_domain:
                    break
                if cid in placements[dom]:
                    continue
                ok, rel_meta = verify_video_content_relevance(existing_rec, dom)
                if ok:
                    placements[dom].append(cid)
                    tags = existing_rec.setdefault("domain_tags", [])
                    if dom not in tags:
                        tags.append(dom)
                    existing_rec.setdefault("domain_relevance_evidence", {})[dom] = rel_meta
            _persist_all()

        if quota_halted:
            print("[HALT] Stopped cleanly due to quota limit. Progress checkpointed for resume.")
            break

    if sync_db and not dry_run:
        synced = sync_to_sqlite(registry, DB_PATH)
        print(f"\n[SQLITE] Synced {synced} canonical unseen creators into discovered_creators.")

    report = build_summary_report(registry, placements, checkpoint, baseline_count, target_per_domain=target_per_domain)
    report_path = DISCOVERY_DIR / f"expansion_report_t{target_per_domain}.json"
    if not dry_run:
        _save_json(report_path, report)
        print(f"[REPORT] Saved {report_path}")
    return report


def print_report(report: dict[str, Any]) -> None:
    print("\n" + "=" * 102)
    print(f"PROJECT PHOENIX UNSEEN YOUTUBE CREATOR EXPANSION REPORT (target={report['target_per_domain']}/domain)")
    print("=" * 102)
    print(
        f"{'Domain':<30} {'Tgt':>4} {'BaseEx':>6} {'Unseen':>6} {'Elig4K':>6} {'<4K':>5} {'Rej':>5} {'Rem':>4}"
    )
    print("-" * 102)
    for d in report["domains"]:
        print(
            f"{d['domain']:<30} {d['target']:>4} {d['existing_baseline_excluded']:>6} "
            f"{d['validated_unseen']:>6} {d['campaign_eligible']:>6} {d['below_4k']:>5} "
            f"{d['rejected']:>5} {d['remaining']:>4}"
        )
    print("-" * 102)
    print(f"Global Unique Unseen Creators : {report['global_unique_unseen_creators']}")
    print(f"Total Domain Placements       : {report['total_domain_placements']} / {report['total_target_placements']}")
    print(f"Cross-Domain Creators         : {report['cross_domain_creators_count']}")
    print(f"Observed Metric Coverage      : {report['observed_metric_coverage']}")
    print(f"Quota Summary                 : {report['quota']}")
    if report.get("failed_queries"):
        print(f"Failed Queries ({len(report['failed_queries'])})         : {report['failed_queries'][-3:]}")
    print("=" * 102)


def reaudit_existing_placements(
    target_per_domain: int = 50,
    sync_db: bool = True,
) -> dict[str, Any]:
    """Re-audit all canonical unseen creators & domain placements under tightened rules.

    ZERO YouTube API calls. NEVER deletes canonical creator records from registry.
    Removes only invalid domain placements (and keeps `needs_manual_review` out of
    validated counts while logging every decision in data/discovery/reaudit_report.json).
    """
    backup_dir = DISCOVERY_DIR / "backup_pre_reaudit"
    backup_dir.mkdir(parents=True, exist_ok=True)
    for src in (REGISTRY_PATH, PLACEMENTS_PATH, CHECKPOINT_PATH):
        if src.exists():
            dst = backup_dir / src.name
            if not dst.exists():
                dst.write_text(src.read_text(encoding="utf-8"), encoding="utf-8")

    registry: dict[str, dict[str, Any]] = _load_json(REGISTRY_PATH, {})
    old_placements: dict[str, list[str]] = _load_json(PLACEMENTS_PATH, {d: [] for d in DOMAIN_SPECS})
    checkpoint: dict[str, Any] = _load_json(CHECKPOINT_PATH, {})
    _, baseline_count = load_baseline_deduplicator(DB_PATH)

    new_placements: dict[str, list[str]] = {d: [] for d in DOMAIN_SPECS}
    removed_placements: list[dict[str, Any]] = []
    review_queue: list[dict[str, Any]] = []
    old_total_placements = 0

    # Reset domain_tags & rebuild strictly from validated_relevant placements
    for rec in registry.values():
        rec["domain_tags"] = []
        rec["domain_relevance_evidence"] = {}

    for dom in DOMAIN_SPECS:
        cids = list(dict.fromkeys(old_placements.get(dom, [])))
        old_total_placements += len(cids)
        for cid in cids:
            rec = registry.get(cid)
            if not rec:
                continue
            ok, meta = verify_video_content_relevance(rec, dom)
            status = meta["audit_status"]
            if ok and status == "validated_relevant":
                new_placements[dom].append(cid)
                rec["domain_tags"].append(dom)
                rec["domain_relevance_evidence"][dom] = meta
            else:
                entry = {
                    "channel_id": cid,
                    "creator_name": rec.get("creator_name", cid),
                    "domain": dom,
                    "subscribers": rec.get("subscribers"),
                    "audit_status": status,
                    "reason": meta.get("reason", ""),
                    "matched_keywords": meta.get("matched_keywords", []),
                    "matched_phrases": meta.get("matched_phrases", []),
                }
                removed_placements.append(entry)
                if status == "needs_manual_review":
                    review_queue.append(entry)

    # Save updated placements & registry (canonical records NEVER deleted!)
    _save_json(REGISTRY_PATH, registry)
    _save_json(PLACEMENTS_PATH, new_placements)

    if sync_db:
        sync_to_sqlite(registry, DB_PATH)

    validated_unique = sum(1 for r in registry.values() if len(r.get("domain_tags") or []) > 0)
    cross_domain_valid = sum(1 for r in registry.values() if len(r.get("domain_tags") or []) > 1)
    unplaced_preserved = sum(1 for r in registry.values() if len(r.get("domain_tags") or []) == 0)
    below_4k_validated = sum(
        1 for r in registry.values()
        if len(r.get("domain_tags") or []) > 0 and r.get("below_minimum_audience_threshold")
    )
    eligible_validated = sum(
        1 for r in registry.values()
        if len(r.get("domain_tags") or []) > 0 and r.get("eligible_for_recommendations")
    )

    domain_rows = []
    for dom in DOMAIN_SPECS:
        valid_cids = new_placements[dom]
        rem_dom = [x for x in removed_placements if x["domain"] == dom]
        domain_rows.append({
            "domain": dom,
            "old_placements": len(list(dict.fromkeys(old_placements.get(dom, [])))),
            "validated_relevant": len(valid_cids),
            "rejected_irrelevant": sum(1 for x in rem_dom if x["audit_status"] == "rejected_irrelevant"),
            "needs_manual_review": sum(1 for x in rem_dom if x["audit_status"] == "needs_manual_review"),
            "campaign_eligible_4k": sum(1 for c in valid_cids if registry[c].get("eligible_for_recommendations")),
            "below_4k": sum(1 for c in valid_cids if registry[c].get("below_minimum_audience_threshold")),
            "remaining_to_50": max(0, target_per_domain - len(valid_cids)),
        })

    audit_report = {
        "audited_at": _now_iso(),
        "baseline_master_creators": baseline_count,
        "total_canonical_records_preserved": len(registry),
        "old_total_placements": old_total_placements,
        "validated_total_placements": sum(len(v) for v in new_placements.values()),
        "removed_invalid_placements": len(removed_placements),
        "needs_manual_review_count": len(review_queue),
        "globally_unique_validated_creators": validated_unique,
        "unplaced_canonical_records_preserved": unplaced_preserved,
        "valid_cross_domain_creators": cross_domain_valid,
        "campaign_eligible_validated_unique": eligible_validated,
        "below_4k_validated_unique": below_4k_validated,
        "domains": domain_rows,
        "removed_details": removed_placements,
        "manual_review_queue": review_queue,
        "quota_preserved": checkpoint.get("quota", {}),
    }
    _save_json(DISCOVERY_DIR / "reaudit_report.json", audit_report)
    summary = build_summary_report(registry, new_placements, checkpoint, baseline_count, target_per_domain=target_per_domain)
    _save_json(DISCOVERY_DIR / "expansion_report_t10_reaudited.json", summary)
    return audit_report


def print_reaudit_report(audit: dict[str, Any]) -> None:
    print("\n" + "=" * 112)
    print("PROJECT PHOENIX PHASE 1 RE-AUDIT REPORT (STRICT TWO-SIGNAL VIDEO RELEVANCE — ZERO API CALLS)")
    print("=" * 112)
    print(f"{'Domain':<29} {'Old':>4} {'Valid':>6} {'RejIrr':>6} {'Review':>6} {'Elig4K':>6} {'<4K':>5} {'Rem50':>6}")
    print("-" * 112)
    for d in audit["domains"]:
        print(
            f"{d['domain']:<29} {d['old_placements']:>4} {d['validated_relevant']:>6} "
            f"{d['rejected_irrelevant']:>6} {d['needs_manual_review']:>6} "
            f"{d['campaign_eligible_4k']:>6} {d['below_4k']:>5} {d['remaining_to_50']:>6}"
        )
    print("-" * 112)
    print(f"Total Canonical Records Preserved  : {audit['total_canonical_records_preserved']}")
    print(f"Globally Unique Validated Creators : {audit['globally_unique_validated_creators']}")
    print(f"Unplaced Preserved Records         : {audit['unplaced_canonical_records_preserved']}")
    print(f"Valid Cross-Domain Creators        : {audit['valid_cross_domain_creators']}")
    print(f"Old -> Validated Placements        : {audit['old_total_placements']} -> {audit['validated_total_placements']} (removed {audit['removed_invalid_placements']}, review queue {audit['needs_manual_review_count']})")
    print(f"Unique Validated >=4K / <4K        : {audit['campaign_eligible_validated_unique']} eligible / {audit['below_4k_validated_unique']} below 4K")
    print("=" * 112)


def main() -> int:
    try:
        from dotenv import load_dotenv
        load_dotenv(BASE_DIR / ".env")
    except Exception:
        pass

    parser = argparse.ArgumentParser(description="Project Phoenix Unseen YouTube Creator Expansion")
    parser.add_argument("--phase", choices=["1", "3"], default="1", help="Phase 1 (10/domain) or Phase 3 (50/domain)")
    parser.add_argument("--target", type=int, default=None, help="Explicit per-domain target override")
    parser.add_argument("--domain", action="append", help="Limit to specific domain(s)")
    parser.add_argument("--max-quota", type=int, default=DEFAULT_DAILY_QUOTA_BUDGET)
    parser.add_argument("--max-results", type=int, default=25)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--report-only", action="store_true")
    parser.add_argument("--reaudit", action="store_true", help="Re-audit existing placements with zero API calls")
    args = parser.parse_args()

    target = args.target if args.target is not None else (10 if args.phase == "1" else 50)
    if args.reaudit:
        audit = reaudit_existing_placements(target_per_domain=50, sync_db=True)
        print_reaudit_report(audit)
        return 0
    if args.report_only:
        registry = _load_json(REGISTRY_PATH, {})
        placements = _load_json(PLACEMENTS_PATH, {d: [] for d in DOMAIN_SPECS})
        checkpoint = _load_json(CHECKPOINT_PATH, {})
        _, base_cnt = load_baseline_deduplicator(DB_PATH)
        print_report(build_summary_report(registry, placements, checkpoint, base_cnt, target_per_domain=target))
        return 0

    report = run_expansion(
        target_per_domain=target,
        domains=args.domain,
        max_quota_units=args.max_quota,
        max_results_per_query=args.max_results,
        dry_run=args.dry_run,
    )
    print_report(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
