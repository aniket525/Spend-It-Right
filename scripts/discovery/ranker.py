"""Confidence-aware unified ranking across EXISTING and UNSEEN creators.

Uses Bayesian-smoothed engagement, audience scale, data completeness, and prediction confidence
while keeping the hard relevance gate so follower count alone can never push irrelevant creators up.
"""

from typing import Any
import numpy as np

DEFAULT_WEIGHTS = {
    "domain_relevance": 0.26,
    "topic_relevance": 0.22,
    "audience_scale": 0.10,
    "smoothed_engagement": 0.12,
    "content_performance": 0.10,
    "data_completeness": 0.06,
    "reliability": 0.08,
    "data_confidence": 0.06,
}

_CONF_SCORES = {
    "high": 1.0,
    "moderate": 0.72,
    "low": 0.40,
    "insufficient_data": 0.12,
}


def score_and_rank_creators(
    creators: list[dict[str, Any]],
    weights: dict[str, float] | None = None,
    min_relevance: float = 0.0,
) -> list[dict[str, Any]]:
    w = dict(DEFAULT_WEIGHTS)
    if weights:
        w.update(weights)
    w_sum = sum(w.values()) or 1.0
    w = {k: float(v) / w_sum for k, v in w.items()}

    ranked: list[dict[str, Any]] = []
    for c in creators:
        rec = dict(c)
        dom_r = float(rec.get("domain_relevance_score") or 0.0)
        top_r = float(rec.get("topic_relevance_score") or 0.0)
        best_rel = max(dom_r, top_r)
        if best_rel < min_relevance:
            continue

        # Audience scale (log-scaled, smoothly rewards reaching real audiences without letting 1M beat relevance)
        subs = rec.get("subscribers")
        aud_s = float(np.clip(np.log10(max(float(subs), 1.0)) / 6.5, 0.0, 1.0)) if subs is not None else 0.05

        # Smoothed engagement quality (NEVER uses raw inflated tiny-audience ER!)
        raw_er = rec.get("engagement_rate_pct")
        sm_er = rec.get("smoothed_engagement_rate_pct")
        eff_er = sm_er if sm_er is not None else raw_er
        if eff_er is None:
            eng_q = 0.18
        elif raw_er is not None and raw_er > 25.0:
            eng_q = 0.05
        else:
            eng_q = float(np.clip(float(eff_er) / 7.5, 0.0, 1.0))

        # Content performance (log-scaled predicted/observed views, bounded)
        pv = rec.get("predicted_views")
        perf_s = float(np.clip(np.log10(max(pv, 1.0)) / 6.5, 0.0, 1.0)) if pv is not None else 0.08

        # Data completeness
        comp_s = float(rec.get("data_completeness")) if rec.get("data_completeness") is not None else 0.50

        # Reliability (honest: verified high trust > unverified neutral > flagged low)
        ts = rec.get("trust_status")
        t_val = rec.get("trust_score")
        if ts == "flagged_for_review" or rec.get("validation_status") in ("suspicious", "rejected"):
            rel_s = 0.05
        elif ts == "verified_internal" and t_val is not None:
            rel_s = float(np.clip(float(t_val) / 100.0, 0.0, 1.0))
        else:
            rel_s = 0.50

        conf_s = _CONF_SCORES.get(str(rec.get("prediction_confidence")), 0.12)

        raw_score = (
            w["domain_relevance"] * dom_r
            + w["topic_relevance"] * top_r
            + w["audience_scale"] * aud_s
            + w["smoothed_engagement"] * eng_q
            + w["content_performance"] * perf_s
            + w["data_completeness"] * comp_s
            + w["reliability"] * rel_s
            + w["data_confidence"] * conf_s
        )
        # Hard relevance gate: irrelevant creators cannot climb via size/views alone!
        if best_rel < 0.25:
            raw_score *= 0.20
        # Penalize rejected/suspicious validation statuses
        if rec.get("validation_status") == "rejected":
            raw_score *= 0.05
        elif rec.get("validation_status") == "suspicious":
            raw_score *= 0.35
        # Demote below-minimum-audience creators so they stay discoverable but below qualified creators
        if rec.get("below_minimum_audience_threshold"):
            raw_score *= 0.55
        # Penalize insufficient prediction evidence so it cannot masquerade as high-confidence
        if rec.get("prediction_confidence") == "insufficient_data":
            raw_score *= 0.72

        cost = rec.get("estimated_cost_inr")
        score_100 = round(float(np.clip(raw_score * 100.0, 0.0, 100.0)), 2)
        rec["unified_rank_score"] = score_100
        rec["recommendation_explanation"] = (
            f"[{rec.get('classification', 'unseen').upper()}] Rank {score_100}/100 | "
            f"{rec.get('relevance_note', '')} | "
            f"Confidence: {rec.get('prediction_confidence')} | "
            f"Cost: est. INR {int(cost):,}/post (benchmark, not quote)."
            if cost is not None
            else f"[{rec.get('classification', 'unseen').upper()}] Rank {score_100}/100 | {rec.get('relevance_note', '')} | Missing cost/follower info."
        )
        ranked.append(rec)

    ranked.sort(key=lambda r: r["unified_rank_score"], reverse=True)
    return ranked
