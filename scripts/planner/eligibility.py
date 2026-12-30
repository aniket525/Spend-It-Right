import pandas as pd


def filter_eligible_creators(
    creators_df: pd.DataFrame,
    videos_df: pd.DataFrame,
    campaign_brief: dict,
    prediction_date: str | pd.Timestamp,
    min_posts_prev_28d: int = 3,
    min_earlier_posts_7d_lag: int = 10,
) -> tuple[pd.DataFrame, list[dict]]:
    """
    Fixed competition eligibility rule (frozen before evaluation):
    1. Published >= 3 posts in the previous 28 days strictly before prediction_date.
    2. Has >= 10 eligible earlier posts (published <= prediction_date - 7 days) for Influencer Intel.
    3. Fits campaign_brief['topics'] (via creator domain or historical title+description) and
       does not contain campaign_brief['avoid'] terms in historical text < prediction_date.
    4. Has valid follower count (>= 0).
    Returns (eligible_creators_df, rejected_list).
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
            rejected.append({"channel_id": cid, "creator_name": cname, "reason": "Missing or invalid subscriber count"})
            continue

        c_vids = v_hist[v_hist["channel_id"].astype(str).str.strip() == cid]
        n_prev_28d = int((c_vids["published_dt"] >= prev_28d_start).sum())
        if n_prev_28d < min_posts_prev_28d:
            rejected.append({"channel_id": cid, "creator_name": cname, "reason": f"Only {n_prev_28d} posts in prev 28d (need >= {min_posts_prev_28d})"})
            continue

        n_elig_hist = int((c_vids["published_dt"] <= lag_7d_cutoff).sum())
        if n_elig_hist < min_earlier_posts_7d_lag:
            rejected.append({"channel_id": cid, "creator_name": cname, "reason": f"Only {n_elig_hist} posts >=7d prior (need >= {min_earlier_posts_7d_lag})"})
            continue

        texts = (c_vids["title"].fillna("").astype(str) + " " + c_vids.get("description", pd.Series([""] * len(c_vids))).fillna("").astype(str)).str.lower()
        all_text = " ".join(texts.tolist())

        topic_match = (not brief_topics) or any(t in dom.lower() or t in all_text for t in brief_topics)
        avoid_hit = any(a in all_text for a in avoid_terms)

        if not topic_match:
            rejected.append({"channel_id": cid, "creator_name": cname, "reason": f"Does not match brief topics {brief_topics}"})
            continue
        if avoid_hit:
            rejected.append({"channel_id": cid, "creator_name": cname, "reason": "Triggered brief avoid terms in historical posts"})
            continue

        rec = crow.to_dict()
        rec["posts_prev_28d"] = n_prev_28d
        rec["eligible_history_count"] = n_elig_hist
        eligible_rows.append(rec)

    return pd.DataFrame(eligible_rows), rejected
