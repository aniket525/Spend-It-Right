"""Normalized creator identity matching and EXISTING vs UNSEEN classification."""

import re
from typing import Any


def normalize_text(val: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(val or "").strip().lower())


def normalize_url(url: Any) -> str:
    s = str(url or "").strip().lower()
    s = re.sub(r"^https?://(www\.)?", "", s)
    return s.rstrip("/")


def normalize_handle(handle: Any) -> str:
    s = str(handle or "").strip().lower().lstrip("@")
    return re.sub(r"[^a-z0-9._-]+", "", s)


def compute_identity_key(creator: dict[str, Any]) -> str:
    """Stable unique identity key preferring platform:channel_id > platform:handle > platform:url > platform:name."""
    platform = str(creator.get("platform") or "YouTube").strip().lower()
    cid = str(creator.get("channel_id") or "").strip()
    if cid:
        return f"{platform}:id:{cid.lower()}"
    handle = normalize_handle(creator.get("username") or creator.get("handle") or "")
    if handle:
        return f"{platform}:handle:{handle}"
    url = normalize_url(creator.get("profile_url") or creator.get("channel_url") or "")
    if url:
        return f"{platform}:url:{url}"
    name = normalize_text(creator.get("creator_name") or "")
    return f"{platform}:name:{name}"


class CreatorDeduplicator:
    """Builds identity lookup indexes from internal DB records to classify EXISTING vs UNSEEN creators."""

    def __init__(self, internal_creators: list[dict[str, Any]]):
        self.by_channel_id: set[str] = set()
        self.by_handle: set[str] = set()
        self.by_url: set[str] = set()
        self.by_name: set[str] = set()
        self.internal_map: dict[str, dict[str, Any]] = {}

        for c in internal_creators:
            self._index(c)

    def _index(self, c: dict[str, Any]):
        plat = str(c.get("platform") or "YouTube").strip().lower()
        cid = str(c.get("channel_id") or "").strip().lower()
        if cid:
            self.by_channel_id.add(f"{plat}:{cid}")
            self.internal_map[f"{plat}:id:{cid}"] = c
        handle = normalize_handle(c.get("username") or c.get("handle") or "")
        if handle:
            self.by_handle.add(f"{plat}:{handle}")
        url = normalize_url(c.get("profile_url") or c.get("channel_url") or "")
        if url:
            self.by_url.add(f"{plat}:{url}")
        name = normalize_text(c.get("creator_name") or "")
        if name:
            self.by_name.add(f"{plat}:{name}")

    def is_existing(self, candidate: dict[str, Any]) -> bool:
        plat = str(candidate.get("platform") or "YouTube").strip().lower()
        cid = str(candidate.get("channel_id") or "").strip().lower()
        if cid and f"{plat}:{cid}" in self.by_channel_id:
            return True
        handle = normalize_handle(candidate.get("username") or candidate.get("handle") or "")
        if handle and f"{plat}:{handle}" in self.by_handle:
            return True
        url = normalize_url(candidate.get("profile_url") or candidate.get("channel_url") or "")
        if url and f"{plat}:{url}" in self.by_url:
            return True
        name = normalize_text(candidate.get("creator_name") or "")
        if name and f"{plat}:{name}" in self.by_name:
            return True
        return False

    def deduplicate_and_classify(
        self,
        internal_candidates: list[dict[str, Any]],
        external_candidates: list[dict[str, Any]],
    ) -> tuple[list[dict[str, Any]], int]:
        """
        Merges internal and external candidates with zero duplicates.
        Existing records always take priority over duplicate external entries.
        Returns (merged_unique_list, duplicates_removed_count).
        """
        merged: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        seen_handles: set[str] = set()
        seen_urls: set[str] = set()
        seen_names: set[str] = set()
        duplicates = 0

        def _keys(c: dict[str, Any]):
            plat = str(c.get("platform") or "YouTube").strip().lower()
            cid = str(c.get("channel_id") or "").strip().lower()
            h = normalize_handle(c.get("username") or c.get("handle") or "")
            u = normalize_url(c.get("profile_url") or c.get("channel_url") or "")
            n = normalize_text(c.get("creator_name") or "")
            return (
                f"{plat}:{cid}" if cid else "",
                f"{plat}:{h}" if h else "",
                f"{plat}:{u}" if u else "",
                f"{plat}:{n}" if n else "",
            )

        def _seen(k_id, k_h, k_u, k_n) -> bool:
            return bool(
                (k_id and k_id in seen_ids)
                or (k_h and k_h in seen_handles)
                or (k_u and k_u in seen_urls)
                or (k_n and k_n in seen_names)
            )

        def _mark(k_id, k_h, k_u, k_n):
            if k_id:
                seen_ids.add(k_id)
            if k_h:
                seen_handles.add(k_h)
            if k_u:
                seen_urls.add(k_u)
            if k_n:
                seen_names.add(k_n)

        for c in internal_candidates:
            ks = _keys(c)
            if _seen(*ks):
                duplicates += 1
                continue
            _mark(*ks)
            rec = dict(c)
            rec["identity_key"] = compute_identity_key(rec)
            rec["classification"] = "existing"
            merged.append(rec)

        for c in external_candidates:
            ks = _keys(c)
            if _seen(*ks) or self.is_existing(c):
                duplicates += 1
                continue
            _mark(*ks)
            rec = dict(c)
            rec["identity_key"] = compute_identity_key(rec)
            rec["classification"] = "unseen"
            merged.append(rec)

        return merged, duplicates
