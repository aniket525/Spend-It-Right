from datetime import datetime, timezone
import json
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.auth import ensure_ai_access, get_current_user
from backend.database import get_db
from backend.models import Campaign, CampaignPlan, ConversationMessage, Subscription, UsageLog, User
from backend.services.ai_service import ai_service

router = APIRouter(prefix="/api", tags=["Campaigns & Planner"])


class CampaignCreateRequest(BaseModel):
    campaign_name: str = Field(min_length=2, max_length=200)
    brand_description: str = Field(default="")
    objective: str = Field(min_length=2, max_length=120)
    domain: str = Field(min_length=2, max_length=80)
    description: str = Field(default="")
    target_age_group: str = Field(default="18-34")
    target_location: str = Field(default="India")
    target_audience: str = Field(default="")
    topics: list[str] = Field(min_length=1)
    avoid: list[str] = Field(default_factory=list)
    budget_inr: float = Field(gt=0)
    max_creators: int | None = Field(default=None, ge=4, le=50)
    max_posts_per_creator: int = Field(default=3, ge=1, le=3)
    duration_days: int = Field(default=28, ge=7, le=180)
    platform: str = Field(default="YouTube")


class GeneratePlanRequest(BaseModel):
    provider: str | None = None
    min_trust_score: float | None = Field(default=None, ge=0.0, le=100.0)


class FollowUpRequest(BaseModel):
    message: str = Field(min_length=2, max_length=1000)
    provider: str | None = None


def _serialize_campaign(c: Campaign) -> dict:
    return {
        "id": c.id,
        "campaign_name": c.campaign_name,
        "brand_description": c.brand_description,
        "objective": c.objective,
        "domain": c.domain,
        "description": c.description,
        "target_age_group": c.target_age_group,
        "target_location": c.target_location,
        "target_audience": c.target_audience,
        "topics": json.loads(c.topics_json),
        "avoid": json.loads(c.avoid_json),
        "budget_inr": c.budget_inr,
        "max_creators": c.max_creators,
        "max_posts_per_creator": c.max_posts_per_creator,
        "duration_days": c.duration_days,
        "platform": c.platform,
        "status": c.status,
        "needs_recalculation": bool(getattr(c, "needs_recalculation", False)),
        "created_at": c.created_at.isoformat(),
        "updated_at": c.updated_at.isoformat(),
    }


def _serialize_plan(p: CampaignPlan) -> dict:
    summary = json.loads(p.summary_metrics_json)
    return {
        "id": p.id,
        "campaign_id": p.campaign_id,
        "version": p.version,
        "feasible": p.feasible,
        "status_reason": p.status_reason,
        "prediction_date": p.prediction_date,
        "total_budget": p.total_budget,
        "total_expenditure": p.total_expenditure,
        "remaining_budget": p.remaining_budget,
        "applied_limits": summary.get("applied_limits"),
        "selected_creators": json.loads(p.selected_creators_json),
        "strongest_rejected_candidates": json.loads(p.strongest_rejected_json),
        "sample_rejected_reasons": json.loads(p.sample_rejected_json),
        "summary_metrics": summary,
        "agent_insights": json.loads(p.agent_insights_json),
        "explanation": p.explanation,
        "approval_status": p.approval_status,
        "approved_at": p.approved_at.isoformat() if p.approved_at else None,
        "timings": json.loads(p.timings_json),
        "llm_usage": json.loads(p.llm_usage_json),
        "created_at": p.created_at.isoformat(),
    }


def _get_owned_campaign(campaign_id: int, user: User, db: Session) -> Campaign:
    c = db.query(Campaign).filter(Campaign.id == campaign_id, Campaign.user_id == user.id).first()
    if not c:
        raise HTTPException(status_code=404, detail="Campaign not found.")
    return c


@router.get("/dashboard")
def get_dashboard(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    campaigns = db.query(Campaign).filter(Campaign.user_id == user.id).order_by(Campaign.created_at.desc()).all()
    sub = db.query(Subscription).filter(Subscription.user_id == user.id).first()
    usage_rows = db.query(UsageLog).filter(UsageLog.user_id == user.id).order_by(UsageLog.created_at.desc()).limit(25).all()
    overview = ai_service.get_dataset_overview()
    return {
        "user": {"id": user.id, "name": user.name, "email": user.email, "role": user.role},
        "subscription": {
            "plan": sub.plan if sub else "trial",
            "status": sub.status if sub else "expired",
            "ai_ops_used": sub.ai_ops_used if sub else 0,
            "ai_ops_limit": sub.ai_ops_limit if sub else 0,
            "trial_end": sub.trial_end.isoformat() if sub and sub.trial_end else None,
        },
        "dataset_overview": overview,
        "campaigns_count": len(campaigns),
        "approved_count": sum(1 for c in campaigns if c.status == "approved"),
        "recent_campaigns": [_serialize_campaign(c) for c in campaigns[:5]],
        "recent_usage": [
            {
                "operation": u.operation,
                "provider": u.provider,
                "model": u.model,
                "total_tokens": u.total_tokens,
                "api_cost_usd": u.api_cost_usd,
                "planner_time_ms": u.planner_time_ms,
                "total_time_ms": u.total_time_ms,
                "created_at": u.created_at.isoformat(),
            }
            for u in usage_rows
        ],
    }


@router.get("/creators")
def list_creators(
    domain: str | None = Query(default=None),
    search: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=24, ge=1, le=5000),
    user: User = Depends(get_current_user),
):
    """Server-side paginated access across all eligible dataset creators (no artificial 300 cap)."""
    data = ai_service.get_creators_directory(domain=domain, search=search, page=page, page_size=page_size)
    return {
        "count": len(data["creators"]),
        "total": data["total"],
        "page": data["page"],
        "page_size": data["page_size"],
        "total_pages": data["total_pages"],
        "domain_coverage_note": data["domain_coverage_note"],
        "creators": data["creators"],
    }


@router.post("/campaigns", status_code=status.HTTP_201_CREATED)
def create_campaign(req: CampaignCreateRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if req.platform.strip().lower() != "youtube":
        raise HTTPException(status_code=400, detail="Only YouTube is supported by the current verified dataset.")
    topics = [t.strip().lower() for t in req.topics if t.strip()]
    if not topics:
        raise HTTPException(status_code=400, detail="At least one relevant topic is required.")
    c = Campaign(
        user_id=user.id,
        campaign_name=req.campaign_name.strip(),
        brand_description=req.brand_description.strip(),
        objective=req.objective.strip(),
        domain=req.domain.strip(),
        description=req.description.strip(),
        target_age_group=req.target_age_group.strip(),
        target_location=req.target_location.strip(),
        target_audience=req.target_audience.strip(),
        topics_json=json.dumps(topics),
        avoid_json=json.dumps([a.strip().lower() for a in req.avoid if a.strip()]),
        budget_inr=float(req.budget_inr),
        max_creators=req.max_creators,
        max_posts_per_creator=req.max_posts_per_creator,
        duration_days=req.duration_days,
        platform="YouTube",
        status="draft",
        needs_recalculation=False,
    )
    db.add(c)
    db.commit()
    db.refresh(c)
    return _serialize_campaign(c)


@router.put("/campaigns/{campaign_id}")
def update_campaign(campaign_id: int, req: CampaignCreateRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Updates an existing campaign without creating a duplicate. Preserves historical plan versions."""
    if req.platform.strip().lower() != "youtube":
        raise HTTPException(status_code=400, detail="Only YouTube is supported by the current verified dataset.")
    c = _get_owned_campaign(campaign_id, user, db)
    topics = [t.strip().lower() for t in req.topics if t.strip()]
    avoid = [a.strip().lower() for a in req.avoid if a.strip()]
    if not topics:
        raise HTTPException(status_code=400, detail="At least one relevant topic is required.")

    material_change = (
        c.objective != req.objective.strip()
        or c.domain != req.domain.strip()
        or float(c.budget_inr) != float(req.budget_inr)
        or c.max_creators != req.max_creators
        or c.max_posts_per_creator != req.max_posts_per_creator
        or json.loads(c.topics_json) != topics
        or json.loads(c.avoid_json) != avoid
    )

    c.campaign_name = req.campaign_name.strip()
    c.brand_description = req.brand_description.strip()
    c.objective = req.objective.strip()
    c.domain = req.domain.strip()
    c.description = req.description.strip()
    c.target_age_group = req.target_age_group.strip()
    c.target_location = req.target_location.strip()
    c.target_audience = req.target_audience.strip()
    c.topics_json = json.dumps(topics)
    c.avoid_json = json.dumps(avoid)
    c.budget_inr = float(req.budget_inr)
    c.max_creators = req.max_creators
    c.max_posts_per_creator = req.max_posts_per_creator
    c.duration_days = req.duration_days
    if material_change and c.plans:
        c.needs_recalculation = True

    db.commit()
    db.refresh(c)
    return {
        "campaign": _serialize_campaign(c),
        "needs_recalculation": bool(c.needs_recalculation),
        "message": (
            "Campaign updated. Key allocation inputs changed — regenerate the plan to create a new version while preserving previous plans."
            if c.needs_recalculation else "Campaign details saved."
        ),
    }


@router.get("/campaigns")
def list_campaigns(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.query(Campaign).filter(Campaign.user_id == user.id).order_by(Campaign.created_at.desc()).all()
    return {"campaigns": [_serialize_campaign(c) for c in rows]}


@router.get("/campaigns/{campaign_id}")
def get_campaign(campaign_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    c = _get_owned_campaign(campaign_id, user, db)
    latest_plan = c.plans[-1] if c.plans else None
    return {
        "campaign": _serialize_campaign(c),
        "latest_plan": _serialize_plan(latest_plan) if latest_plan else None,
        "plan_versions": [
            {
                "version": p.version,
                "total_budget": p.total_budget,
                "total_expenditure": p.total_expenditure,
                "approval_status": p.approval_status,
                "created_at": p.created_at.isoformat(),
            }
            for p in reversed(c.plans)
        ],
        "messages": [
            {"id": m.id, "role": m.role, "content": m.content, "created_at": m.created_at.isoformat()}
            for m in c.messages
        ],
    }


@router.post("/campaigns/{campaign_id}/generate-plan")
def generate_plan(
    campaign_id: int,
    req: GeneratePlanRequest | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    sub = ensure_ai_access(user, db)
    c = _get_owned_campaign(campaign_id, user, db)
    c_dict = _serialize_campaign(c)
    if req and req.min_trust_score is not None:
        c_dict["min_trust_score"] = float(req.min_trust_score)
    out = ai_service.generate_plan_for_campaign(c_dict, provider_override=(req.provider if req else None))
    plan = out["plan"]

    next_ver = (c.plans[-1].version + 1) if c.plans else 1
    cp = CampaignPlan(
        campaign_id=c.id,
        version=next_ver,
        feasible=bool(plan["feasible"]),
        status_reason=str(plan.get("status_reason", "")),
        prediction_date=str(plan["prediction_date"]),
        total_budget=float(plan["total_budget"]),
        total_expenditure=float(plan["total_expenditure"]),
        remaining_budget=float(plan["remaining_budget"]),
        selected_creators_json=json.dumps(plan.get("selected_creators", [])),
        strongest_rejected_json=json.dumps(plan.get("strongest_rejected_candidates", [])),
        sample_rejected_json=json.dumps(plan.get("sample_rejected_reasons", [])),
        summary_metrics_json=json.dumps(plan.get("summary_metrics", {})),
        agent_insights_json=json.dumps(out["agent_insights"]),
        explanation=out["explanation"],
        approval_status="pending_approval",
        timings_json=json.dumps(out["timings"]),
        llm_usage_json=json.dumps(out["llm_usage"]),
    )
    db.add(cp)
    c.status = "planned"
    c.needs_recalculation = False
    sub.ai_ops_used += 1

    db.add(ConversationMessage(campaign_id=c.id, role="assistant", content=out["explanation"]))
    db.add(UsageLog(
        user_id=user.id,
        campaign_id=c.id,
        operation="generate_plan",
        provider=out["llm_usage"]["provider"],
        model=out["llm_usage"]["model"],
        total_tokens=out["llm_usage"]["total_tokens"],
        api_cost_usd=out["llm_usage"]["api_cost_usd"],
        planner_time_ms=out["timings"]["planner_time_ms"],
        total_time_ms=out["timings"]["total_plan_time_ms"],
    ))
    db.commit()
    db.refresh(cp)
    return {"campaign": _serialize_campaign(c), "plan": _serialize_plan(cp), "integrity": out["integrity"]}


@router.post("/campaigns/{campaign_id}/accept-recommended-creators")
def accept_recommended_creators(
    campaign_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Accept the recommended eligible creator count while preserving original request in history."""
    sub = ensure_ai_access(user, db)
    c = _get_owned_campaign(campaign_id, user, db)
    if not c.plans:
        raise HTTPException(status_code=400, detail="Generate a campaign plan first before accepting a creator recommendation.")
    latest = c.plans[-1]
    sm = json.loads(latest.summary_metrics_json or "{}")
    rec = sm.get("creator_availability_recommendation") or {}
    recommended = int(rec.get("recommended_creators") or 0)
    if recommended < 4:
        raise HTTPException(
            status_code=400,
            detail=f"Cannot accept recommended count of {recommended} (minimum 4 eligible creators required; please revise targeting).",
        )
    original_requested = c.max_creators
    c.max_creators = recommended
    db.add(ConversationMessage(
        campaign_id=c.id,
        role="system",
        content=(
            f"User accepted recommended creator count: {recommended} "
            f"(original requested count preserved: {original_requested}). Re-running MILP optimiser."
        ),
    ))
    c_dict = _serialize_campaign(c)
    out = ai_service.generate_plan_for_campaign(c_dict)
    plan = out["plan"]
    next_ver = latest.version + 1
    cp = CampaignPlan(
        campaign_id=c.id,
        version=next_ver,
        feasible=bool(plan["feasible"]),
        status_reason=str(plan.get("status_reason", "")),
        prediction_date=str(plan["prediction_date"]),
        total_budget=float(plan["total_budget"]),
        total_expenditure=float(plan["total_expenditure"]),
        remaining_budget=float(plan["remaining_budget"]),
        selected_creators_json=json.dumps(plan.get("selected_creators", [])),
        strongest_rejected_json=json.dumps(plan.get("strongest_rejected_candidates", [])),
        sample_rejected_json=json.dumps(plan.get("sample_rejected_reasons", [])),
        summary_metrics_json=json.dumps(plan.get("summary_metrics", {})),
        agent_insights_json=json.dumps(out["agent_insights"]),
        explanation=out["explanation"],
        approval_status="pending_approval",
        timings_json=json.dumps(out["timings"]),
        llm_usage_json=json.dumps(out["llm_usage"]),
    )
    db.add(cp)
    c.status = "planned"
    c.needs_recalculation = False
    sub.ai_ops_used += 1
    db.commit()
    db.refresh(cp)
    return {
        "campaign": _serialize_campaign(c),
        "plan": _serialize_plan(cp),
        "original_requested_creators": original_requested,
        "accepted_recommended_creators": recommended,
        "integrity": out["integrity"],
    }


@router.get("/campaigns/{campaign_id}/plan")
def get_plan(campaign_id: int, version: int | None = Query(default=None), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    c = _get_owned_campaign(campaign_id, user, db)
    if not c.plans:
        raise HTTPException(status_code=404, detail="No plan generated for this campaign yet.")
    if version is not None:
        match = next((p for p in c.plans if p.version == version), None)
        if not match:
            raise HTTPException(status_code=404, detail=f"Plan version {version} not found.")
        return {"campaign": _serialize_campaign(c), "plan": _serialize_plan(match)}
    return {"campaign": _serialize_campaign(c), "plan": _serialize_plan(c.plans[-1])}


@router.post("/campaigns/{campaign_id}/follow-up")
def follow_up(
    campaign_id: int,
    req: FollowUpRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    sub = ensure_ai_access(user, db)
    c = _get_owned_campaign(campaign_id, user, db)
    if not c.plans:
        raise HTTPException(status_code=400, detail="Generate an initial plan before asking follow-up questions.")

    latest = c.plans[-1]
    c_dict = _serialize_campaign(c)
    p_dict = _serialize_plan(latest)
    res = ai_service.run_followup(c_dict, p_dict, req.message, provider_override=req.provider)

    db.add(ConversationMessage(campaign_id=c.id, role="user", content=req.message))
    db.add(ConversationMessage(campaign_id=c.id, role="assistant", content=res["response"]))
    sub.ai_ops_used += 1

    usage = res.get("usage", {})
    db.add(UsageLog(
        user_id=user.id,
        campaign_id=c.id,
        operation=f"followup_{res.get('status', 'query')}",
        provider=usage.get("provider", "mock"),
        model=usage.get("model", "mock-deterministic-v1"),
        total_tokens=usage.get("total_tokens"),
        api_cost_usd=usage.get("api_cost_usd"),
        planner_time_ms=usage.get("planner_time_ms", 0.0),
        total_time_ms=res.get("total_time_ms", usage.get("total_response_time_ms", 0.0)),
    ))

    new_plan_serialized = None
    if res.get("status") == "revised" and res.get("plan"):
        np_data = res["plan"]
        ub = res["brief"]
        c.budget_inr = float(ub["budget"])
        c.topics_json = json.dumps(ub["topics"])
        c.avoid_json = json.dumps(ub.get("avoid", []))
        c.status = "planned"
        c.needs_recalculation = False

        cp = CampaignPlan(
            campaign_id=c.id,
            version=latest.version + 1,
            feasible=bool(np_data["feasible"]),
            status_reason=str(np_data.get("status_reason", "")),
            prediction_date=str(np_data["prediction_date"]),
            total_budget=float(np_data["total_budget"]),
            total_expenditure=float(np_data["total_expenditure"]),
            remaining_budget=float(np_data["remaining_budget"]),
            selected_creators_json=json.dumps(np_data.get("selected_creators", [])),
            strongest_rejected_json=json.dumps(np_data.get("strongest_rejected_candidates", [])),
            sample_rejected_json=json.dumps(np_data.get("sample_rejected_reasons", [])),
            summary_metrics_json=json.dumps(np_data.get("summary_metrics", {})),
            agent_insights_json=latest.agent_insights_json,
            explanation=res["response"],
            approval_status="pending_approval",
            timings_json=json.dumps({"planner_time_ms": usage.get("planner_time_ms", 0.0), "total_plan_time_ms": res.get("total_time_ms", 0.0)}),
            llm_usage_json=json.dumps(usage),
        )
        db.add(cp)
        db.commit()
        db.refresh(cp)
        new_plan_serialized = _serialize_plan(cp)
    else:
        db.commit()

    return {
        "status": res.get("status"),
        "response": res.get("response"),
        "comparison": res.get("comparison"),
        "evidence": res.get("evidence"),
        "plan": new_plan_serialized,
        "campaign": _serialize_campaign(c),
        "usage": usage,
    }


@router.post("/campaigns/{campaign_id}/approve")
def approve_plan(campaign_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    c = _get_owned_campaign(campaign_id, user, db)
    if not c.plans:
        raise HTTPException(status_code=400, detail="No plan available to approve.")
    latest = c.plans[-1]
    if not latest.feasible:
        raise HTTPException(status_code=400, detail="Cannot approve an infeasible plan.")
    latest.approval_status = "approved"
    latest.approved_at = datetime.now(timezone.utc)
    c.status = "approved"
    db.commit()
    return {
        "status": "approved",
        "approved_at": latest.approved_at.isoformat(),
        "note": "Plan marked as human-approved. No real-world creator payouts or bookings are executed automatically.",
    }


@router.get("/reports/{campaign_id}")
def get_report(campaign_id: int, format: str = Query(default="json"), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Remains accessible even after free-trial expiry."""
    c = _get_owned_campaign(campaign_id, user, db)
    if not c.plans:
        raise HTTPException(status_code=404, detail="No report available; generate a plan first.")
    p = _serialize_plan(c.plans[-1])
    if format.lower() == "markdown":
        md = [
            f"# Spend It Right — Campaign Investment Report: {c.campaign_name}",
            f"- **Objective**: {c.objective} | **Domain**: {c.domain} | **Platform**: {c.platform}",
            f"- **Budget**: INR {p['total_budget']:,.0f} | **Allocated**: INR {p['total_expenditure']:,.0f} | **Remaining**: INR {p['remaining_budget']:,.0f}",
            f"- **Approval Status**: {p['approval_status']}",
            "",
            "## Selected Creators",
            "| Creator | Domain | Subs | Posts | Benchmark/Post | Est. Market/Post | Total Cost | Expected Views/Post | Trust |",
            "|---|---|---:|---:|---:|---:|---:|---:|---:|",
        ]
        for a in p["selected_creators"]:
            est = a.get("estimated_price_inr", a["price_per_post"])
            md.append(
                f"| {a['creator_name']} | {a['domain']} | {a['subscribers']:,} | {a['posts_bought']} | "
                f"INR {a['price_per_post']:,} | INR {est:,} | INR {a['total_cost']:,} | {a['expected_views']:,.0f} | {a['trust_score']} |"
            )
        md.extend(["", "## Explanation", p["explanation"]])
        return PlainTextResponse("\n".join(md), media_type="text/markdown")
    return {"campaign": _serialize_campaign(c), "plan": p}
