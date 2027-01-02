import re
import pandas as pd

_STOPWORDS = {"a", "an", "and", "at", "by", "for", "from", "in", "of", "on", "or", "the", "to", "with", "launch", "campaign", "2026", "2027"}

# Domain-general category relevance map for multi-word product/campaign topics (zero creator names!)
_TOKEN_CATEGORY_MAP: dict[str, set[str]] = {
    "gaming": {"gaming", "technology"},
    "game": {"gaming"},
    "games": {"gaming"},
    "esports": {"gaming"},
    "bgmi": {"gaming"},
    "laptop": {"technology", "gaming"},
    "laptops": {"technology", "gaming"},
    "pc": {"technology", "gaming"},
    "gpu": {"technology", "gaming"},
    "hardware": {"technology", "gaming"},
    "headset": {"technology", "gaming"},
    "headsets": {"technology", "gaming"},
    "smartphone": {"technology"},
    "smartphones": {"technology"},
    "phone": {"technology"},
    "phones": {"technology"},
    "gadget": {"technology"},
    "gadgets": {"technology"},
    "tech": {"technology"},
    "technology": {"technology"},
    "software": {"technology", "education"},
    "ai": {"technology", "education"},
    "fitness": {"fitness"},
    "workout": {"fitness"},
    "gym": {"fitness"},
    "protein": {"fitness"},
    "diet": {"fitness", "food"},
    "finance": {"finance"},
    "stock": {"finance"},
    "stocks": {"finance"},
    "mutual": {"finance"},
    "tax": {"finance"},
    "credit": {"finance"},
    "food": {"food"},
    "recipe": {"food"},
    "recipes": {"food"},
    "cooking": {"food"},
    "beauty": {"beauty"},
    "makeup": {"beauty"},
    "skincare": {"beauty"},
    "travel": {"travel"},
    "trip": {"travel"},
    "education": {"education"},
    "exam": {"education"},
    "coding": {"education", "technology"},
    "course": {"education"},
    "sports": {"sports"},
    "cricket": {"sports"},
    "news": {"news"},
    "entertainment": {"entertainment"},
    "comedy": {"entertainment"},
    "lifestyle": {"lifestyle"},
}


def _word_match(term: str, text: str) -> bool:
    t = str(term).strip().lower()
    if not t:
        return False
    return re.search(rf"(?<!\w){re.escape(t)}(?!\w)", text) is not None


def match_brief_topics(
    brief_topics: list[str],
    creator_domain: str,
    historical_text: str,
) -> dict:
    """
    Safe word-boundary and category-aware topic matching for single- and multi-word topics.
    Distinguishes:
      - exact_product_match: full multi-word phrase found in creator content or domain
      - domain_exact_match: single-word topic matches creator domain
      - category_relevance: multi-word topic tokens map to creator's domain category
      - content_keyword_match: single-word topic found via word boundary in historical text
    Unrelated categories (e.g., Fitness for a Gaming Laptop campaign) do NOT match via stray tokens.
    """
    cleaned_topics = [str(t).strip().lower() for t in brief_topics if str(t).strip()]
    if not cleaned_topics:
        return {
            "matched": True,
            "matched_topics": [],
            "match_types": {},
            "match_reason": "No topic restriction specified in campaign brief.",
        }

    dom_l = str(creator_domain or "").strip().lower()
    text_l = str(historical_text or "").lower()

    matched_topics = []
    match_types: dict[str, str] = {}

    for topic in cleaned_topics:
        tokens = [tok for tok in re.findall(r"[a-z0-9]+", topic) if tok not in _STOPWORDS and len(tok) >= 2]
        is_multi = len(tokens) >= 2

        # 1. Exact phrase match in content or domain (strongest evidence)
        if _word_match(topic, text_l):
            matched_topics.append(topic)
            match_types[topic] = "exact_product_match" if is_multi else "content_keyword_match"
            continue

        if _word_match(topic, dom_l):
            matched_topics.append(topic)
            match_types[topic] = "domain_exact_match"
            continue

        # 2. Multi-word topic: allow safe category-level relevance ONLY when creator's domain
        #    belongs to a mapped related category for one of the topic's substantive tokens.
        if is_multi and dom_l:
            related_domains: set[str] = set()
            for tok in tokens:
                related_domains.update(_TOKEN_CATEGORY_MAP.get(tok, set()))
            if dom_l in related_domains:
                matched_topics.append(topic)
                match_types[topic] = "category_relevance"
                continue
        elif not is_multi and tokens:
            # Single-word topic: category relevance if domain is explicitly mapped
            if dom_l in _TOKEN_CATEGORY_MAP.get(tokens[0], set()):
                matched_topics.append(topic)
                match_types[topic] = "category_relevance"
                continue

    if matched_topics:
        reasons = [f"'{t}' ({match_types[t]})" for t in matched_topics]
        return {
            "matched": True,
            "matched_topics": matched_topics,
            "match_types": match_types,
            "match_reason": f"Matched topics: {', '.join(reasons)}",
        }

    return {
        "matched": False,
        "matched_topics": [],
        "match_types": {},
        "match_reason": f"Does not match brief topics {cleaned_topics} (creator domain='{creator_domain}')",
    }


def filter_eligible_creators(
    creators_df: pd.DataFrame,
    videos_df: pd.DataFrame,
    campaign_brief: dict,
    prediction_date: str | pd.Timestamp,
    min_posts_prev_28d: int = 3,
    min_earlier_posts_7d_lag: int = 10,
) -> tuple[pd.DataFrame, list[dict]]:
    """
    Fixed competition eligibility rule (constraints unchanged):
    1. Published >= 3 posts in the previous 28 days strictly before prediction_date.
    2. Has >= 10 eligible earlier posts (published <= prediction_date - 7 days) for Influencer Intel.
    3. Fits campaign_brief['topics'] via safe word-boundary & category-aware matching, and
       does not contain campaign_brief['avoid'] terms in historical text < prediction_date.
    4. Has valid follower count (>= 0).
    Returns (eligible_creators_df, rejected_list) with explicit rejection 'stage' metadata.
    """
    pred_dt = pd.to_datetime(prediction_date, utc=True)
    prev_28d_start = pred_dt - pd.Timedelta(days=28)
    lag_7d_cutoff = pred_dt - pd.Timedelta(days=7)

    brief_topics = [str(t).strip().lower() for t in campaign_brief.get("topics", []) if str(t).strip()]
    avoid_terms = [str(a).strip().lower() for a in campaign_brief.get("avoid", []) if str(a).strip()]

    v = videos_df.copy()
    if "published_dt" not in v.columns:
        v["published_dt"] = pd.to_datetime(v["published_at"], utc=True, errors="coerce")
    v_hist = v[v["published_dt"] < pred_dt]

    eligible_rows = []
    rejected = []

    for _, crow in creators_df.iterrows():
        cid = str(crow["channel_id"]).strip()
        cname = crow.get("creator_name", cid)
        dom = str(crow.get("domain", "")).strip()
        subs = pd.to_numeric(crow.get("subscribers"), errors="coerce")

        if pd.isna(subs) or subs < 0:
            rejected.append({
                "channel_id": cid,
                "creator_name": cname,
                "stage": "invalid_subscriber",
                "reason": "Missing or invalid subscriber count",
            })
            continue

        c_vids = v_hist[v_hist["channel_id"].astype(str).str.strip() == cid]
        if len(c_vids) == 0:
            c_all = v[v["channel_id"].astype(str).str.strip() == cid]
            if len(c_all) > 0:
                earliest_dt = c_all["published_dt"].min()
                reason = (
                    f"No historical posts before prediction_date {pred_dt.date().isoformat()} "
                    f"(earliest collected post is {earliest_dt.date().isoformat()}; missing pre-cutoff coverage, not zero activity)."
                )
            else:
                reason = f"No collected historical posts available before {pred_dt.date().isoformat()}."
            rejected.append({
                "channel_id": cid,
                "creator_name": cname,
                "stage": "recency",
                "reason": reason,
            })
            continue

        n_prev_28d = int((c_vids["published_dt"] >= prev_28d_start).sum())
        if n_prev_28d < min_posts_prev_28d:
            rejected.append({
                "channel_id": cid,
                "creator_name": cname,
                "stage": "recency",
                "reason": f"Only {n_prev_28d} posts in prev 28d before {pred_dt.date().isoformat()} (need >= {min_posts_prev_28d})",
            })
            continue

        n_elig_hist = int((c_vids["published_dt"] <= lag_7d_cutoff).sum())
        if n_elig_hist < min_earlier_posts_7d_lag:
            rejected.append({
                "channel_id": cid,
                "creator_name": cname,
                "stage": "history",
                "reason": f"Only {n_elig_hist} posts >=7d prior to {pred_dt.date().isoformat()} (need >= {min_earlier_posts_7d_lag})",
            })
            continue

        texts = (
            c_vids["title"].fillna("").astype(str)
            + " "
            + c_vids.get("description", pd.Series([""] * len(c_vids))).fillna("").astype(str)
        ).str.lower()
        all_text = " ".join(texts.tolist())

        match_res = match_brief_topics(brief_topics, dom, all_text)
        avoid_hit = any(_word_match(a, all_text) for a in avoid_terms)

        # Strict niche gate BEFORE MILP for EV / Automotive Mobility campaigns:
        # Generic Technology/Gadgets/Innovation labels CANNOT bypass EV niche verification!
        raw_ev_check = " ".join(brief_topics).lower()
        niche_ev = None
        if any(x in raw_ev_check for x in ("electric mobility", "electric vehicle", "electric scooter", "automotive", "e-mobility")):
            from scripts.planner.domain_taxonomy import score_campaign_niche_relevance
            c_sorted = c_vids.sort_values("published_dt", ascending=False).head(15)
            ev_ok, niche_ev = score_campaign_niche_relevance(
                {
                    "creator_name": cname,
                    "domain": dom,
                    "recent_titles": c_sorted["title"].fillna("").astype(str).tolist(),
                    "recent_descriptions": c_sorted.get("description", pd.Series([""] * len(c_sorted))).fillna("").astype(str).tolist(),
                },
                campaign_domain=str(campaign_brief.get("domain") or dom),
                niche_text="Automotive & Electric Mobility",
                topics=brief_topics,
            )
            if not ev_ok:
                rejected.append({
                    "channel_id": cid,
                    "creator_name": cname,
                    "stage": "topic",
                    "reason": niche_ev.get("classification_reason", niche_ev.get("reason", "Failed strict EV/automotive niche relevance check.")),
                })
                continue

        if not match_res["matched"] and niche_ev is None:
            rejected.append({
                "channel_id": cid,
                "creator_name": cname,
                "stage": "topic",
                "reason": match_res["match_reason"],
            })
            continue
        if avoid_hit:
            rejected.append({
                "channel_id": cid,
                "creator_name": cname,
                "stage": "avoid",
                "reason": "Triggered brief avoid terms in historical posts",
            })
            continue

        rec = crow.to_dict()
        rec["posts_prev_28d"] = n_prev_28d
        rec["eligible_history_count"] = n_elig_hist
        rec["topic_match_types"] = match_res["match_types"]
        rec["topic_match_reason"] = niche_ev["classification_reason"] if niche_ev else match_res["match_reason"]
        if niche_ev:
            rec["niche_evidence"] = niche_ev
        eligible_rows.append(rec)

    return pd.DataFrame(eligible_rows), rejected
