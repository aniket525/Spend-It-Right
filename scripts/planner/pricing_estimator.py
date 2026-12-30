import math
from typing import Any
import numpy as np
from rate_card import get_rate_card_price

# Transparent, configurable category CPM multipliers (INR per 1,000 effective views).
# These are heuristic commercial estimation anchors, NOT verified creator quotations.
DOMAIN_BASE_CPM_INR: dict[str, float] = {
    "finance": 420.0,
    "technology": 340.0,
    "education": 240.0,
    "beauty": 290.0,
    "fashion": 280.0,
    "fitness": 230.0,
    "travel": 240.0,
    "food": 200.0,
    "lifestyle": 220.0,
    "gaming": 160.0,
    "sports": 190.0,
    "news": 175.0,
    "entertainment": 150.0,
}

DEFAULT_CPM_INR = 220.0


def _round_to_500(val: float) -> int:
    return max(2500, int(round(val / 500.0) * 500))


def estimate_creator_pricing(
    subscribers: int | float,
    domain: str,
    historical_views: list[float] | np.ndarray | None = None,
    usual_views: float | None = None,
    engagement_rate: float | None = None,
    low_80_views: float | None = None,
    high_80_views: float | None = None,
) -> dict[str, Any]:
    """
    Deterministic Individual Creator Pricing Estimator.
    Keeps the official 5-tier IITG challenge rate card untouched as `benchmark_price_inr`
    and computes an illustrative `estimated_price_inr` using verified historical metrics.
    """
    subs = max(0, int(subscribers))
    band, benchmark = get_rate_card_price(subs)
    dom_key = (domain or "").strip().lower()
    base_cpm = DOMAIN_BASE_CPM_INR.get(dom_key, DEFAULT_CPM_INR)

    views_arr = np.array(
        [float(v) for v in (historical_views or []) if v is not None and math.isfinite(float(v)) and float(v) >= 0],
        dtype=float,
    )
    n_posts = len(views_arr)
    med_views = float(np.median(views_arr)) if n_posts > 0 else float(usual_views or 0.0)
    avg_views = float(np.mean(views_arr)) if n_posts > 0 else med_views

    # Effective reach anchors heavily on median (resistant to viral outliers)
    effective_views = 0.75 * med_views + 0.25 * min(avg_views, 3.0 * med_views if med_views > 0 else avg_views)

    # Consistency score via robust IQR/median ratio when >= 5 posts exist
    if n_posts >= 5 and med_views > 0:
        q75, q25 = np.percentile(views_arr, [75, 25])
        rel_iqr = (q75 - q25) / max(med_views, 1.0)
        consistency_mult = float(np.clip(1.08 - 0.12 * min(rel_iqr, 2.0), 0.84, 1.08))
    else:
        consistency_mult = 0.96

    # Engagement multiplier (subtle bounded adjustment when actual engagement exists)
    if engagement_rate is not None and math.isfinite(float(engagement_rate)) and float(engagement_rate) >= 0:
        er = float(engagement_rate)
        # Expect engagement_rate as percentage (e.g., 3.5 for 3.5%)
        eng_mult = float(np.clip(0.92 + 0.03 * min(er, 12.0), 0.92, 1.25))
    else:
        eng_mult = 1.0

    # Raw reach-based estimate with mild concave scaling for very high view creators
    if effective_views > 0:
        reach_price = base_cpm * (effective_views / 1000.0)
        # Blend gently with a log-dampened curve so mega-creators don't produce extreme numbers
        if reach_price > 1_200_000:
            reach_price = 1_200_000 + (reach_price - 1_200_000) ** 0.75
        raw_est = reach_price * consistency_mult * eng_mult
        # Anchor 30% to benchmark tier to keep estimates realistic within channel scale
        blended = 0.70 * raw_est + 0.30 * float(benchmark)
    else:
        blended = float(benchmark) * 0.85

    est_price = _round_to_500(blended)

    # Uncertainty range from prediction interval or post count
    if low_80_views is not None and high_80_views is not None and med_views > 0:
        spread = min(0.35, max(0.12, (high_80_views - low_80_views) / (6.0 * max(med_views, 1.0))))
    else:
        spread = 0.25 if n_posts < 10 else 0.18

    range_low = _round_to_500(est_price * (1.0 - spread))
    range_high = _round_to_500(est_price * (1.0 + spread))

    if n_posts >= 20 and engagement_rate is not None:
        confidence = "high"
    elif n_posts >= 10:
        confidence = "medium"
    else:
        confidence = "low"

    diff_pct = ((est_price - benchmark) / benchmark) * 100.0 if benchmark > 0 else 0.0
    cmp_text = (
        f"{abs(diff_pct):.0f}% {'above' if diff_pct >= 0 else 'below'} challenge benchmark"
        if abs(diff_pct) >= 3.0 else "in line with challenge benchmark"
    )
    er_part = f", engagement {engagement_rate:.2f}%" if engagement_rate is not None else ""
    explanation = (
        f"Estimated from {n_posts} historical post(s) (median {med_views:,.0f} views, avg {avg_views:,.0f} views{er_part}, "
        f"{dom_key.title() or 'General'} CPM anchor ₹{base_cpm:.0f}/1K views, consistency ×{consistency_mult:.2f}); {cmp_text}."
    )

    return {
        "estimated_price_inr": est_price,
        "benchmark_price_inr": int(benchmark),
        "rate_card_band": band,
        "price_range_low_inr": range_low,
        "price_range_high_inr": range_high,
        "pricing_confidence": confidence,
        "pricing_explanation": explanation,
        "median_views": round(med_views, 2),
        "avg_views": round(avg_views, 2),
        "engagement_rate_pct": round(float(engagement_rate), 2) if engagement_rate is not None else None,
        "disclaimer": "Estimated commercial value derived from historical metrics; not a real market quotation. Official IITG challenge rate card benchmark remains unchanged.",
    }
