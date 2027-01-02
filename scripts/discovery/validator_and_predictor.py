"""Profile validation, relevance scoring, and cold-start prediction for discovered creators.

Strictly separates:
  1. verified_historical_data (from internal DB)
  2. externally_observed_public_metrics (from authorized API)
  3. model_generated_estimates (cold-start / heuristic pricing)
  4. missing_information (never fabricated or replaced with zero!)
"""

import re
from datetime import datetime, timezone
from typing import Any
import numpy as np
import pandas as pd
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(BASE_DIR / "scripts" / "planner"))
from rate_card import get_rate_card_price

DEFAULT_MIN_SUBSCRIBERS = 4000
PLATFORM_ENGAGEMENT_PRIORS = {
    "youtube": {"prior_er_pct": 3.0, "prior_views_weight": 5_000.0, "prior_posts_weight": 5.0},
    "instagram": {"prior_er_pct": 4.0, "prior_views_weight": 2_500.0, "prior_posts_weight": 5.0},
}


def compute_bayesian_smoothed_engagement(
    raw_er_pct: float | None,
    subscribers: int | None,
    avg_views: float | None,
    recent_posts_count: int | None,
    platform: str = "YouTube",
    min_audience_ref: int = 4000,
) -> float | None:
    """Bayesian-smoothed engagement rate preventing tiny-audience / small-sample inflation.

    Formula:
        w_obs = (min(recent_n, 20) / prior_posts_weight)
                * (max(avg_views, 1.0) / prior_views_weight)
                * min(1.0, max(subscribers, 0) / min_audience_ref)
        smoothed_er = (w_obs * raw_er_pct + prior_er_pct) / (w_obs + 1.0)

    Never converts missing engagement into zero: returns None if raw_er_pct is None.
    """
    if raw_er_pct is None or not np.isfinite(raw_er_pct) or raw_er_pct < 0:
        return None
    plat_cfg = PLATFORM_ENGAGEMENT_PRIORS.get(str(platform or "youtube").lower(), PLATFORM_ENGAGEMENT_PRIORS["youtube"])
    prior_er = float(plat_cfg["prior_er_pct"])
    p_views = float(plat_cfg["prior_views_weight"])
    p_posts = float(plat_cfg["prior_posts_weight"])

    n_posts = min(int(recent_posts_count), 20) if recent_posts_count is not None and recent_posts_count > 0 else 1
    obs_v = max(float(avg_views), 1.0) if avg_views is not None and avg_views > 0 else 1.0
    aud_scale = min(1.0, max(float(subscribers), 0.0) / float(max(min_audience_ref, 1))) if subscribers is not None else 0.25

    w_obs = (n_posts / p_posts) * (obs_v / p_views) * aud_scale
    smoothed = (w_obs * float(raw_er_pct) + prior_er) / (w_obs + 1.0)
    return round(float(smoothed), 3)

_STOPWORDS = {"a", "an", "and", "the", "for", "of", "in", "on", "to", "with", "by", "launch", "campaign", "2026", "2027", "reviews", "review"}

_RELATED_CATEGORIES: dict[str, set[str]] = {
    "technology": {"technology", "consumer electronics", "gadgets", "smartphones", "ai", "gaming"},
    "consumer electronics": {"technology", "consumer electronics", "gadgets", "smartphones", "gaming"},
    "gaming": {"gaming", "technology", "esports"},
    "education": {"education", "technology", "ai", "coding"},
    "finance": {"finance", "investing", "economics"},
    "fitness": {"fitness", "health", "wellness", "nutrition"},
    "food": {"food", "cooking", "culinary"},
    "travel": {"travel", "vlogs"},
    "beauty": {"beauty", "skincare", "makeup", "fashion"},
    "fashion": {"fashion", "beauty", "lifestyle"},
    "lifestyle": {"lifestyle", "fashion", "beauty", "travel"},
    "sports": {"sports", "cricket", "fitness"},
    "news": {"news", "current affairs"},
    "entertainment": {"entertainment", "comedy", "pop culture"},
}


def _extract_tokens(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]+", str(text or "").lower()) if len(t) >= 2 and t not in _STOPWORDS}


def assess_relevance(creator: dict[str, Any], campaign_input: dict[str, Any]) -> tuple[float, float, str]:
    """Compute domain_relevance_score [0,1] and topic_relevance_score [0,1] without relying on follower count."""
    camp_dom = str(campaign_input.get("domain") or "").strip().lower()
    camp_sub = str(campaign_input.get("subdomain") or "").strip().lower()
    camp_topics = [str(t).strip().lower() for t in (campaign_input.get("topics") or []) if str(t).strip()]
    avoid_terms = [str(a).strip().lower() for a in (campaign_input.get("avoid") or []) if str(a).strip()]

    cr_dom = str(creator.get("domain") or "").strip().lower()
    cr_text = " ".join([
        str(creator.get("creator_name") or ""),
        str(creator.get("domain") or ""),
        str(creator.get("channel_description") or ""),
        " ".join(creator.get("recent_titles") or []),
    ]).lower()

    # Check avoid terms strictly with word boundaries
    avoid_hits = [a for a in avoid_terms if a and re.search(rf"(?<!\w){re.escape(a)}(?!\w)", cr_text)]
    if avoid_hits:
        return 0.0, 0.0, f"Rejected: matched campaign avoid term(s) {avoid_hits}."

    # Domain relevance
    related = _RELATED_CATEGORIES.get(camp_dom, {camp_dom} if camp_dom else set())
    if camp_dom and cr_dom == camp_dom:
        dom_score = 1.0
    elif camp_dom and cr_dom in related:
        dom_score = 0.72
    elif camp_sub and camp_sub in cr_text:
        dom_score = 0.65
    else:
        dom_score = 0.0

    # Topic relevance (word-boundary token overlap across topics + content)
    if not camp_topics:
        topic_score = dom_score
        matched_topics: list[str] = []
    else:
        hits = 0.0
        matched_topics = []
        cr_tokens = _extract_tokens(cr_text)
        for t in camp_topics:
            if re.search(rf"(?<!\w){re.escape(t)}(?!\w)", cr_text):
                hits += 1.0
                matched_topics.append(t)
            else:
                t_toks = _extract_tokens(t)
                if t_toks:
                    ov = len(t_toks & cr_tokens) / len(t_toks)
                    if ov >= 0.5:
                        hits += 0.6 * ov
                        matched_topics.append(f"{t} (partial)")
        topic_score = min(1.0, hits / len(camp_topics))

    # Boost domain relevance slightly only when strong direct content evidence exists (never for 1 unrelated token)
    if dom_score == 0.0 and topic_score >= 0.50:
        dom_score = min(0.60, topic_score)

    parts = []
    if cr_dom:
        parts.append(f"domain='{creator.get('domain')}' (score={dom_score:.2f})")
    if matched_topics:
        parts.append(f"matched topics={matched_topics[:4]} (score={topic_score:.2f})")
    else:
        parts.append(f"no topic overlap (score={topic_score:.2f})")
    return round(dom_score, 4), round(topic_score, 4), "; ".join(parts)


def validate_and_predict_creator(
    creator: dict[str, Any],
    campaign_input: dict[str, Any],
    min_subscribers: int = DEFAULT_MIN_SUBSCRIBERS,
) -> dict[str, Any]:
    """Validate profile authenticity/completeness and compute honest cold-start prediction."""
    rec = dict(creator)
    flags: list[str] = []
    missing_fields: list[str] = []

    name = str(rec.get("creator_name") or "").strip()
    cid = str(rec.get("channel_id") or "").strip()
    url = str(rec.get("profile_url") or rec.get("channel_url") or "").strip()
    subs_raw = rec.get("subscribers")
    avg_v_raw = rec.get("avg_views")
    med_v_raw = rec.get("median_views")
    er_raw = rec.get("engagement_rate_pct")
    recent_n = rec.get("recent_posts_count")
    is_existing = rec.get("classification") == "existing"

    # Profile existence & identity checks
    if not name or (not cid and not url):
        flags.append("missing_profile_identity")
        missing_fields.append("channel_id_or_profile_url")

    subs = None
    if subs_raw is not None:
        try:
            s_val = int(float(subs_raw))
            if s_val >= 0:
                subs = s_val
            else:
                flags.append("negative_subscribers")
        except (TypeError, ValueError):
            flags.append("invalid_subscribers")
    else:
        missing_fields.append("subscribers")

    avg_views = None
    if avg_v_raw is not None:
        try:
            av = float(avg_v_raw)
            if np.isfinite(av) and av >= 0:
                avg_views = round(av, 2)
            else:
                flags.append("invalid_avg_views")
        except (TypeError, ValueError):
            flags.append("invalid_avg_views")
    else:
        missing_fields.append("avg_views")

    median_views = None
    if med_v_raw is not None:
        try:
            mv = float(med_v_raw)
            if np.isfinite(mv) and mv >= 0:
                median_views = round(mv, 2)
        except (TypeError, ValueError):
            flags.append("invalid_median_views")
    else:
        missing_fields.append("median_views")

    er_pct = None
    if er_raw is not None:
        try:
            ev = float(er_raw)
            if np.isfinite(ev) and ev >= 0:
                er_pct = round(ev, 3)
            else:
                flags.append("invalid_engagement_rate")
        except (TypeError, ValueError):
            flags.append("invalid_engagement_rate")
    else:
        missing_fields.append("engagement_rate_pct")

    # Suspicious engagement / metric anomalies (NEVER assign fake trust scores!)
    if er_pct is not None and er_pct > 25.0:
        flags.append(f"suspicious_high_engagement_rate ({er_pct:.1f}%)")
    if er_pct is not None and subs is not None and subs >= 50_000 and avg_views is not None and avg_views > subs * 10:
        flags.append("suspicious_views_to_followers_ratio")

    # Minimum subscriber eligibility (kept discoverable; excluded from standard recs unless overridden)
    below_min_audience = (subs is not None) and (subs < int(min_subscribers))
    if below_min_audience:
        flags.append("below_minimum_audience_threshold")

    # Recent content validation (minimum sample & recent publishing activity)
    if recent_n is not None and recent_n == 0:
        flags.append("no_recent_public_posts")
    elif recent_n is not None and recent_n < 3:
        flags.append("insufficient_recent_videos")

    last_pub = rec.get("last_published_at")
    if last_pub:
        lp_dt = pd.to_datetime(last_pub, utc=True, errors="coerce")
        if pd.notna(lp_dt):
            age_days = (datetime.now(timezone.utc) - lp_dt.to_pydatetime()).days
            if age_days > 90:
                flags.append(f"inactive_recent_publishing ({age_days}d)")

    # Bayesian-smoothed engagement rate (preserves raw engagement_rate_pct untouched!)
    smoothed_er_pct = compute_bayesian_smoothed_engagement(
        raw_er_pct=er_pct,
        subscribers=subs,
        avg_views=avg_views if avg_views is not None else median_views,
        recent_posts_count=recent_n,
        platform=str(rec.get("platform") or "YouTube"),
        min_audience_ref=max(int(min_subscribers), 1),
    )

    # Data completeness score [0, 1]
    present_core = sum(1 for x in (subs, avg_views if avg_views is not None else median_views, er_pct, recent_n) if x is not None)
    data_completeness = round(present_core / 4.0, 2)

    # Relevance scoring
    dom_score, topic_score, rel_note = assess_relevance(rec, campaign_input)
    is_avoid_rejected = rel_note.startswith("Rejected:")

    # Trust assessment (honest — NEVER fabricate high trust for unseen creators!)
    if is_avoid_rejected or any(f.startswith("suspicious_") for f in flags):
        trust_status = "flagged_for_review"
        trust_score = rec.get("trust_score")  # keep existing verified score if any, else None
    elif is_existing and rec.get("trust_score") is not None:
        trust_status = "verified_internal"
        trust_score = round(float(rec["trust_score"]), 2)
    else:
        trust_status = "unverified_external"
        trust_score = None  # Never invent artificial trust scores!

    # Validation status
    has_suspicious = any(f.startswith("suspicious_") for f in flags)
    if is_avoid_rejected or "missing_profile_identity" in flags or "negative_subscribers" in flags:
        validation_status = "rejected"
    elif has_suspicious:
        validation_status = "suspicious"
    elif subs is None or (avg_views is None and median_views is None):
        validation_status = "incomplete"
    else:
        validation_status = "validated"

    # Cold-start prediction (strictly separating verified vs observed vs estimated vs missing)
    obs_views = median_views if median_views is not None else avg_views
    if obs_views is not None and (recent_n is None or recent_n >= 3):
        predicted_views = round(obs_views, 2)
        if is_existing and recent_n is not None and recent_n >= 10:
            pred_confidence = "high"
            pred_note = "Grounded in verified internal historical median views (>=10 posts)."
        elif recent_n is not None and recent_n >= 5:
            pred_confidence = "moderate"
            pred_note = f"Cold-start estimate from {recent_n} externally observed public videos (not verified historical campaign data)."
        else:
            pred_confidence = "low"
            pred_note = "Low-confidence cold-start estimate from limited public observations."
    else:
        predicted_views = None
        pred_confidence = "insufficient_data"
        pred_note = "Insufficient data for reliable prediction."

    # Estimated collaboration cost (clearly benchmark estimate, NOT creator quotation!)
    estimated_cost = None
    if subs is not None:
        _, estimated_cost = get_rate_card_price(subs)
        estimated_cost = float(estimated_cost)

    eligible_for_recommendations = (
        validation_status in ("validated", "incomplete")
        and (not below_min_audience)
        and (not has_suspicious)
        and (not is_avoid_rejected)
    )

    rec.update({
        "subscribers": subs,
        "avg_views": avg_views,
        "median_views": median_views,
        "engagement_rate_pct": er_pct,
        "smoothed_engagement_rate_pct": smoothed_er_pct,
        "data_completeness": data_completeness,
        "below_minimum_audience_threshold": below_min_audience,
        "min_subscribers_threshold": int(min_subscribers),
        "eligible_for_recommendations": eligible_for_recommendations,
        "domain_relevance_score": dom_score,
        "topic_relevance_score": topic_score,
        "relevance_note": rel_note,
        "trust_status": trust_status,
        "trust_score": trust_score,
        "validation_status": validation_status,
        "prediction_confidence": pred_confidence,
        "predicted_views": predicted_views,
        "prediction_note": pred_note,
        "estimated_cost_inr": estimated_cost,
        "cost_type": "estimated_benchmark_not_quotation",
        "flags": flags,
        "data_breakdown": {
            "verified_historical_data": is_existing,
            "externally_observed_public_metrics": {
                "subscribers": subs,
                "avg_views": avg_views,
                "median_views": median_views,
                "engagement_rate_pct": er_pct,
                "recent_posts_count": recent_n,
            },
            "model_generated_estimates": {
                "predicted_views": predicted_views,
                "smoothed_engagement_rate_pct": smoothed_er_pct,
                "estimated_cost_inr": estimated_cost,
            },
            "missing_information": missing_fields,
        },
    })
    return rec
