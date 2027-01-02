"""Authoritative Creator Availability Recommendation & Campaign Context Isolation helpers.

Handles all 3 creator-availability cases cleanly:
  - Case A (available >= requested): recommended = requested (status="sufficient").
  - Case B (0 < available < requested): recommended = available (status="insufficient"),
    with explicit shortage explanation & user-choice acceptance workflow.
  - Case C (available == 0): recommended = 0 (status="none_available"), never approves
    a zero-creator campaign and explains main exclusion reasons.

Note: Sufficient creator count does NOT guarantee campaign feasibility — budget, reach,
engagement, post limits, and all MILP constraints must still pass independently.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any


def compute_campaign_context_fingerprint(campaign_dict: dict[str, Any]) -> str:
    """Deterministic SHA-256 fingerprint isolating each campaign's exact inputs."""
    payload = {
        "campaign_id": campaign_dict.get("id"),
        "campaign_name": str(campaign_dict.get("campaign_name") or "").strip(),
        "domain": str(campaign_dict.get("domain") or "").strip().lower(),
        "topics": sorted(str(t).strip().lower() for t in (campaign_dict.get("topics") or []) if str(t).strip()),
        "avoid": sorted(str(a).strip().lower() for a in (campaign_dict.get("avoid") or []) if str(a).strip()),
        "budget_inr": float(campaign_dict.get("budget_inr") or 0.0),
        "max_creators": campaign_dict.get("max_creators"),
        "max_posts_per_creator": campaign_dict.get("max_posts_per_creator"),
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()[:16]


def build_creator_availability_recommendation(
    requested_creators: int | None,
    eligible_count: int,
    total_evaluated: int = 0,
    relevant_count: int = 0,
    selected_count: int = 0,
    top_exclusion_reasons: list[str] | None = None,
) -> dict[str, Any]:
    """Build deterministic Creator Availability Recommendation from ONE authoritative count."""
    avail = max(0, int(eligible_count))
    req = int(requested_creators) if requested_creators is not None else max(4, min(avail, 4))
    reasons = [str(r) for r in (top_exclusion_reasons or []) if str(r).strip()][:5]

    if avail == 0:
        explanation = (
            f"Your campaign requested {req} creators, but 0 creators currently meet the campaign's "
            "niche relevance, audience, data-quality, and eligibility requirements. "
            "A zero-creator campaign cannot be approved. Please revise your campaign targeting, "
            "niche keywords, or eligibility constraints."
        )
        if reasons:
            explanation += f" Main exclusion reasons: {'; '.join(reasons)}."
        return {
            "status": "none_available",
            "total_evaluated": int(total_evaluated),
            "relevant_count": int(relevant_count),
            "eligible_count": 0,
            "requested_creators": req,
            "recommended_creators": 0,
            "shortage": req,
            "selected_count": int(selected_count),
            "requires_user_action": True,
            "top_exclusion_reasons": reasons,
            "explanation": explanation,
        }

    if avail < req:
        shortage = req - avail
        explanation = (
            f"Your campaign requested {req} creators, but only {avail} creators currently meet "
            "the campaign's niche relevance, audience, data-quality and eligibility requirements. "
            f"We recommend proceeding with {avail} verified eligible creators rather than including "
            "irrelevant or unsuitable creators simply to meet the requested number."
        )
        return {
            "status": "insufficient",
            "total_evaluated": int(total_evaluated),
            "relevant_count": int(relevant_count),
            "eligible_count": avail,
            "requested_creators": req,
            "recommended_creators": avail,
            "shortage": shortage,
            "selected_count": int(selected_count),
            "requires_user_action": True,
            "top_exclusion_reasons": reasons,
            "explanation": explanation,
        }

    return {
        "status": "sufficient",
        "total_evaluated": int(total_evaluated),
        "relevant_count": int(relevant_count),
        "eligible_count": avail,
        "requested_creators": req,
        "recommended_creators": req,
        "shortage": 0,
        "selected_count": int(selected_count),
        "requires_user_action": False,
        "top_exclusion_reasons": reasons,
        "explanation": (
            f"{avail} verified eligible creators meet your campaign requirements "
            f"(requested: {req}). Proceeding with the requested creator target."
        ),
    }
