"""FastAPI endpoints for Project Phoenix: Unseen Creator Discovery System."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from typing import Any
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.auth import get_current_user
from backend.config import BASE_DIR, MIN_CREATOR_SUBSCRIBERS
from backend.database import get_db
from backend.models import DiscoveredCreator, DiscoverySession, User
from backend.services.ai_service import ai_service

sys.path.insert(0, str(BASE_DIR / "scripts"))
from discovery.discovery_engine import UnseenCreatorDiscoveryEngine
from discovery.providers import InternalDatasetProvider

router = APIRouter(prefix="/api/discovery", tags=["Unseen Creator Discovery"])

# Canonical BASE_DIR-anchored runtime paths (independent of process working directory)
REGISTRY_PATH = BASE_DIR / "data" / "discovery" / "unseen_creators_registry.json"
PLACEMENTS_PATH = BASE_DIR / "data" / "discovery" / "domain_placements.json"

PHOENIX_DOMAINS = (
    "Technology & Gadgets",
    "Finance & Investment",
    "Fitness & Nutrition",
    "Beauty & Skincare",
    "Travel & Tourism",
    "Food & Lifestyle",
    "Education & Learning",
    "Gaming & Entertainment",
    "Business & Entrepreneurship",
    "Photography & Creativity",
)

_ENGINE: UnseenCreatorDiscoveryEngine | None = None


def ensure_registry_hydrated(db: Session) -> int:
    """Idempotently hydrate SQLite from canonical Project Phoenix JSON files when empty.

    Never makes external YouTube API calls, never overwrites existing creator rows,
    and preserves both the 500 placed creators and the 7 unplaced canonical records.
    """
    has_phoenix = (
        db.query(DiscoveredCreator.id)
        .filter(
            DiscoveredCreator.classification == "unseen",
            DiscoveredCreator.domain.in_(PHOENIX_DOMAINS),
        )
        .limit(1)
        .first()
    )
    if has_phoenix is not None:
        return 0

    if not REGISTRY_PATH.exists():
        raise HTTPException(
            status_code=503,
            detail=f"Canonical creator registry not found at {REGISTRY_PATH.relative_to(BASE_DIR).as_posix()}.",
        )
    if not PLACEMENTS_PATH.exists():
        raise HTTPException(
            status_code=503,
            detail=f"Canonical domain placements file not found at {PLACEMENTS_PATH.relative_to(BASE_DIR).as_posix()}.",
        )

    try:
        registry = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
        placements = json.loads(PLACEMENTS_PATH.read_text(encoding="utf-8"))
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Failed to read canonical creator registry JSON: {exc}",
        ) from exc

    placed_domain_by_cid: dict[str, str] = {}
    if isinstance(placements, dict):
        for dom_name, cids in placements.items():
            if isinstance(cids, list):
                for cid in cids:
                    placed_domain_by_cid[str(cid)] = str(dom_name)

    existing_keys = {
        row[0] for row in db.query(DiscoveredCreator.identity_key).all()
    }
    now = datetime.now(timezone.utc)
    inserted = 0
    for cid, rec in registry.items():
        if not isinstance(rec, dict):
            continue
        ikey = str(rec.get("identity_key") or f"youtube:{cid}").strip()
        if not ikey or ikey in existing_keys:
            continue
        cid_str = str(rec.get("channel_id") or cid)
        # Placed creators take their canonical Project Phoenix compound domain;
        # unplaced records retain their original domain and validation status unchanged.
        resolved_domain = (
            placed_domain_by_cid.get(cid_str)
            or str(rec.get("primary_domain") or "").strip()
            or str((rec.get("domain_tags") or [""])[0] or "").strip()
            or str(rec.get("domain") or "")
        )
        db.add(DiscoveredCreator(
            identity_key=ikey,
            platform=str(rec.get("platform") or "YouTube"),
            channel_id=cid_str,
            username=str(rec.get("username") or ""),
            profile_url=str(rec.get("profile_url") or ""),
            creator_name=str(rec.get("creator_name") or cid_str),
            profile_image_url=str(rec.get("profile_image_url") or ""),
            classification=str(rec.get("classification") or "unseen"),
            validation_status=str(rec.get("validation_status") or "incomplete"),
            discovery_source=str(rec.get("discovery_source") or "youtube_data_api_v3"),
            discovery_query=str(rec.get("discovery_query") or ""),
            domain=resolved_domain,
            subscribers=rec.get("subscribers"),
            avg_views=rec.get("avg_views"),
            median_views=rec.get("median_views"),
            engagement_rate_pct=rec.get("engagement_rate_pct"),
            recent_posts_count=rec.get("recent_posts_count"),
            total_video_count=rec.get("total_video_count"),
            last_published_at=rec.get("last_published_at"),
            domain_relevance_score=float(rec.get("domain_relevance_score") or 0.0),
            topic_relevance_score=float(rec.get("topic_relevance_score") or 0.0),
            trust_status=str(rec.get("trust_status") or "unverified_external"),
            trust_score=rec.get("trust_score"),
            prediction_confidence=str(rec.get("prediction_confidence") or "insufficient_data"),
            predicted_views=rec.get("predicted_views"),
            prediction_note=str(rec.get("prediction_note") or ""),
            estimated_cost_inr=rec.get("estimated_cost_inr"),
            unified_rank_score=float(rec.get("unified_rank_score") or 0.0),
            recommendation_explanation=str(rec.get("recommendation_explanation") or ""),
            flags_json=json.dumps(rec.get("flags") or []),
            data_breakdown_json=json.dumps(rec.get("data_breakdown") or {}),
            discovered_at=now,
            updated_at=now,
        ))
        existing_keys.add(ikey)
        inserted += 1

    if inserted > 0:
        db.commit()
    return inserted


def _get_engine() -> UnseenCreatorDiscoveryEngine:
    global _ENGINE
    if _ENGINE is None:
        tk = ai_service.get_toolkit()
        _ENGINE = UnseenCreatorDiscoveryEngine(
            internal_provider=InternalDatasetProvider(tk.creators_df, tk.videos_df),
        )
    return _ENGINE


class DiscoverySearchRequest(BaseModel):
    campaign_name: str = Field(default="Campaign Discovery", max_length=200)
    domain: str = Field(min_length=2, max_length=80)
    subdomain: str = Field(default="", max_length=120)
    topics: list[str] = Field(default_factory=list)
    avoid: list[str] = Field(default_factory=list)
    target_location: str = Field(default="India", max_length=120)
    language: str = Field(default="", max_length=60)
    target_audience: str = Field(default="", max_length=200)
    include_external: bool = True
    refresh: bool = False
    persist: bool = True
    max_external_per_query: int = Field(default=5, ge=1, le=10)
    min_relevance: float = Field(default=0.25, ge=0.0, le=1.0)
    min_subscribers: int | None = Field(default=None, ge=0)


class DiscoveryBudgetPlanRequest(BaseModel):
    domain: str = Field(min_length=2, max_length=80)
    topics: list[str] = Field(default_factory=list)
    budget_inr: float = Field(gt=0)
    min_creators: int = Field(default=4, ge=1, le=50)
    target_posts: int = Field(default=12, ge=1, le=200)
    max_posts_per_creator: int = Field(default=3, ge=1, le=10)
    include_external: bool = True


def _serialize_db_creator(row: DiscoveredCreator) -> dict[str, Any]:
    flags = json.loads(row.flags_json or "[]")
    breakdown = json.loads(row.data_breakdown_json or "{}")
    model_est = (breakdown.get("model_generated_estimates") or {}) if isinstance(breakdown, dict) else {}
    return {
        "id": row.id,
        "identity_key": row.identity_key,
        "platform": row.platform,
        "channel_id": row.channel_id,
        "username": row.username,
        "profile_url": row.profile_url,
        "creator_name": row.creator_name,
        "profile_image_url": row.profile_image_url,
        "classification": row.classification,
        "validation_status": row.validation_status,
        "discovery_source": row.discovery_source,
        "discovery_query": row.discovery_query,
        "domain": row.domain,
        "subscribers": row.subscribers,
        "avg_views": row.avg_views,
        "median_views": row.median_views,
        "engagement_rate_pct": row.engagement_rate_pct,
        "smoothed_engagement_rate_pct": model_est.get("smoothed_engagement_rate_pct"),
        "recent_posts_count": row.recent_posts_count,
        "total_video_count": row.total_video_count,
        "last_published_at": row.last_published_at,
        "domain_relevance_score": row.domain_relevance_score,
        "topic_relevance_score": row.topic_relevance_score,
        "trust_status": row.trust_status,
        "trust_score": row.trust_score,
        "prediction_confidence": row.prediction_confidence,
        "predicted_views": row.predicted_views,
        "prediction_note": row.prediction_note,
        "estimated_cost_inr": row.estimated_cost_inr,
        "unified_rank_score": row.unified_rank_score,
        "recommendation_explanation": row.recommendation_explanation,
        "below_minimum_audience_threshold": "below_minimum_audience_threshold" in flags,
        "flags": flags,
        "data_breakdown": breakdown,
        "discovered_at": row.discovered_at.isoformat(),
        "updated_at": row.updated_at.isoformat(),
    }


def _upsert_discovered_creators(db: Session, creators: list[dict[str, Any]]):
    """Idempotent persistence keyed on normalized identity_key (never duplicates records)."""
    for c in creators:
        ikey = str(c.get("identity_key") or "").strip()
        if not ikey:
            continue
        existing = db.query(DiscoveredCreator).filter(DiscoveredCreator.identity_key == ikey).first()
        if existing:
            existing.validation_status = str(c.get("validation_status", existing.validation_status))
            existing.subscribers = c.get("subscribers", existing.subscribers)
            existing.avg_views = c.get("avg_views", existing.avg_views)
            existing.median_views = c.get("median_views", existing.median_views)
            existing.engagement_rate_pct = c.get("engagement_rate_pct", existing.engagement_rate_pct)
            existing.recent_posts_count = c.get("recent_posts_count", existing.recent_posts_count)
            existing.last_published_at = c.get("last_published_at", existing.last_published_at)
            existing.domain_relevance_score = float(c.get("domain_relevance_score", 0.0))
            existing.topic_relevance_score = float(c.get("topic_relevance_score", 0.0))
            existing.trust_status = str(c.get("trust_status", "unverified"))
            existing.trust_score = c.get("trust_score")
            existing.prediction_confidence = str(c.get("prediction_confidence", "insufficient_data"))
            existing.predicted_views = c.get("predicted_views")
            existing.prediction_note = str(c.get("prediction_note", ""))
            existing.estimated_cost_inr = c.get("estimated_cost_inr")
            existing.unified_rank_score = float(c.get("unified_rank_score", 0.0))
            existing.recommendation_explanation = str(c.get("recommendation_explanation", ""))
            existing.flags_json = json.dumps(c.get("flags", []))
            existing.data_breakdown_json = json.dumps(c.get("data_breakdown", {}))
        else:
            db.add(DiscoveredCreator(
                identity_key=ikey,
                platform=str(c.get("platform") or "YouTube"),
                channel_id=str(c.get("channel_id") or ""),
                username=str(c.get("username") or ""),
                profile_url=str(c.get("profile_url") or ""),
                creator_name=str(c.get("creator_name") or "Unknown"),
                profile_image_url=str(c.get("profile_image_url") or ""),
                classification=str(c.get("classification") or "unseen"),
                validation_status=str(c.get("validation_status") or "incomplete"),
                discovery_source=str(c.get("discovery_source") or "external"),
                discovery_query=str(c.get("discovery_query") or ""),
                domain=str(c.get("domain") or ""),
                subscribers=c.get("subscribers"),
                avg_views=c.get("avg_views"),
                median_views=c.get("median_views"),
                engagement_rate_pct=c.get("engagement_rate_pct"),
                recent_posts_count=c.get("recent_posts_count"),
                total_video_count=c.get("total_video_count"),
                last_published_at=c.get("last_published_at"),
                domain_relevance_score=float(c.get("domain_relevance_score", 0.0)),
                topic_relevance_score=float(c.get("topic_relevance_score", 0.0)),
                trust_status=str(c.get("trust_status") or "unverified"),
                trust_score=c.get("trust_score"),
                prediction_confidence=str(c.get("prediction_confidence") or "insufficient_data"),
                predicted_views=c.get("predicted_views"),
                prediction_note=str(c.get("prediction_note") or ""),
                estimated_cost_inr=c.get("estimated_cost_inr"),
                unified_rank_score=float(c.get("unified_rank_score", 0.0)),
                recommendation_explanation=str(c.get("recommendation_explanation") or ""),
                flags_json=json.dumps(c.get("flags", [])),
                data_breakdown_json=json.dumps(c.get("data_breakdown", {})),
            ))
    db.commit()


@router.post("/search")
def search_creators(
    req: DiscoverySearchRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    engine = _get_engine()
    res = engine.discover_for_campaign(
        campaign_input=req.model_dump(),
        include_external=req.include_external,
        refresh=req.refresh,
        max_external_per_query=req.max_external_per_query,
        min_relevance=req.min_relevance,
        min_subscribers=req.min_subscribers if req.min_subscribers is not None else MIN_CREATOR_SUBSCRIBERS,
    )
    if req.persist:
        _upsert_discovered_creators(db, res["creators"])
        s = res["summary"]
        db.add(DiscoverySession(
            query_hash=res["query_hash"],
            campaign_name=req.campaign_name,
            domain=req.domain,
            queries_json=json.dumps(res["queries"]),
            provider=res["provider"],
            status=res["provider_status"],
            error_message=res["provider_error"],
            existing_count=s["existing_discovered"],
            unseen_count=s["unseen_discovered"],
            validated_count=s["validated_count"],
            incomplete_count=s["incomplete_count"] + s["suspicious_count"],
            rejected_count=s["rejected_count"],
        ))
        db.commit()
    return res


@router.get("/creators")
def list_discovered_creators(
    classification: str | None = Query(default=None),
    platform: str | None = Query(default=None),
    domain: str | None = Query(default=None),
    trust_status: str | None = Query(default=None),
    eligibility: str | None = Query(default=None),
    min_relevance: float = Query(default=0.0, ge=0.0, le=1.0),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=24, ge=1, le=100),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    from sqlalchemy import func

    ensure_registry_hydrated(db)

    # Per-domain counts across persisted registry (respecting classification filter if set)
    cnt_q = db.query(DiscoveredCreator.domain, func.count(DiscoveredCreator.id))
    if classification in ("existing", "unseen"):
        cnt_q = cnt_q.filter(DiscoveredCreator.classification == classification)
    domain_counts = {str(d or "Unknown"): int(c) for d, c in cnt_q.group_by(DiscoveredCreator.domain).all()}

    q = db.query(DiscoveredCreator)
    if classification in ("existing", "unseen"):
        q = q.filter(DiscoveredCreator.classification == classification)
    if platform and platform != "All":
        q = q.filter(DiscoveredCreator.platform == platform)
    if domain and domain != "All":
        q = q.filter(DiscoveredCreator.domain == domain)
    if trust_status and trust_status != "All":
        q = q.filter(DiscoveredCreator.trust_status == trust_status)
    if eligibility == "eligible":
        q = q.filter(
            DiscoveredCreator.subscribers.isnot(None),
            DiscoveredCreator.subscribers >= MIN_CREATOR_SUBSCRIBERS,
            DiscoveredCreator.validation_status.in_(["validated", "incomplete"]),
        )
    elif eligibility == "below_4k":
        q = q.filter(
            DiscoveredCreator.subscribers.isnot(None),
            DiscoveredCreator.subscribers < MIN_CREATOR_SUBSCRIBERS,
        )
    elif eligibility == "suspicious":
        q = q.filter(DiscoveredCreator.validation_status == "suspicious")
    if min_relevance > 0:
        q = q.filter(
            (DiscoveredCreator.domain_relevance_score >= min_relevance)
            | (DiscoveredCreator.topic_relevance_score >= min_relevance)
        )
    total = q.count()
    total_pages = max(1, (total + page_size - 1) // page_size)
    rows = (
        q.order_by(DiscoveredCreator.unified_rank_score.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
        "min_subscribers_threshold": MIN_CREATOR_SUBSCRIBERS,
        "domain_counts": domain_counts,
        "creators": [_serialize_db_creator(r) for r in rows],
    }


@router.post("/budget-plan")
def discovery_budget_plan(
    req: DiscoveryBudgetPlanRequest,
    user: User = Depends(get_current_user),
):
    engine = _get_engine()
    disc = engine.discover_for_campaign(
        campaign_input={"domain": req.domain, "topics": req.topics},
        include_external=req.include_external,
    )
    plan = engine.build_budget_aware_plan(
        creators=disc["creators"],
        budget_inr=req.budget_inr,
        min_creators=req.min_creators,
        target_posts=req.target_posts,
        max_posts_per_creator=req.max_posts_per_creator,
    )
    plan["discovery_summary"] = disc["summary"]
    plan["provider_status"] = disc["provider_status"]
    plan["provider_error"] = disc["provider_error"]
    return plan
