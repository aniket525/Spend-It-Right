from typing import Any, Literal
import pandas as pd
from pydantic import BaseModel, Field


class BriefValidationError(ValueError):
    """Raised when a campaign brief is missing required fields or has invalid values."""

    def __init__(self, missing_fields: list[str], invalid_fields: list[str], clarification_question: str):
        self.missing_fields = missing_fields
        self.invalid_fields = invalid_fields
        self.clarification_question = clarification_question
        super().__init__(clarification_question)


class CampaignBriefSchema(BaseModel):
    campaign_name: str = Field(default="Spend It Right Campaign")
    campaign_objective: str
    campaign_brief: str = Field(default="")
    domain: str = Field(default="General")
    topics: list[str]
    target_audience: str | None = Field(default=None)
    target_geography: str = Field(default="India")
    language: str | None = Field(default=None)
    budget: float
    currency: str = Field(default="INR")
    start_date: str | None = Field(default=None)
    end_date: str | None = Field(default=None)
    preferred_creator_characteristics: list[str] = Field(default_factory=list)
    avoid: list[str] = Field(default_factory=list)
    risk_preference: Literal["balanced", "conservative", "aggressive"] = Field(default="balanced")
    additional_requirements: dict[str, Any] = Field(default_factory=dict)


def validate_campaign_brief_dict(raw: dict[str, Any]) -> CampaignBriefSchema:
    """
    Strictly validate extracted campaign brief JSON.
    Never invents missing budget or unclear campaign_objective; raises BriefValidationError
    with a focused clarification question.
    """
    if not isinstance(raw, dict):
        raise BriefValidationError(
            missing_fields=["campaign_brief"],
            invalid_fields=["campaign_brief must be a JSON object"],
            clarification_question="Could you share your campaign objective, target domain/topics, and total budget in INR?",
        )

    missing = []
    invalid = []

    obj = str(raw.get("campaign_objective") or "").strip()
    if not obj or obj.lower() in {"unknown", "unclear", "none", "tbd"}:
        missing.append("campaign_objective")

    budget_raw = raw.get("budget")
    budget_val = None
    if budget_raw is None or isinstance(budget_raw, bool) or str(budget_raw).strip() == "":
        missing.append("budget")
    else:
        try:
            budget_val = float(budget_raw)
            if budget_val <= 0:
                invalid.append(f"budget must be > 0 (got {budget_val})")
        except (TypeError, ValueError):
            invalid.append(f"budget must be numeric (got {budget_raw!r})")

    topics_raw = raw.get("topics") or []
    if isinstance(topics_raw, str):
        topics_raw = [t.strip() for t in topics_raw.split(",") if t.strip()]
    topics = [str(t).strip().lower() for t in topics_raw if str(t).strip()]
    if not topics:
        dom = str(raw.get("domain") or "").strip().lower()
        if dom and dom not in {"general", "unknown", "unclear"}:
            topics = [dom]
        else:
            missing.append("topics/domain")

    start_date = raw.get("start_date")
    end_date = raw.get("end_date")
    start_dt = None
    end_dt = None
    if start_date:
        start_dt = pd.to_datetime(start_date, utc=True, errors="coerce")
        if pd.isna(start_dt):
            invalid.append(f"start_date is not a valid date: {start_date!r}")
    if end_date:
        end_dt = pd.to_datetime(end_date, utc=True, errors="coerce")
        if pd.isna(end_dt):
            invalid.append(f"end_date is not a valid date: {end_date!r}")
    if start_dt is not None and end_dt is not None and not pd.isna(start_dt) and not pd.isna(end_dt):
        if end_dt <= start_dt:
            invalid.append(f"end_date ({end_date}) must be after start_date ({start_date})")

    if missing or invalid:
        prompts = []
        if "budget" in missing:
            prompts.append("total campaign budget (e.g., ₹10,00,000)")
        if "campaign_objective" in missing:
            prompts.append("campaign objective (e.g., brand awareness, product launch, or reach)")
        if "topics/domain" in missing:
            prompts.append("target domain or content topics (e.g., gaming, technology, finance)")
        q_parts = []
        if prompts:
            q_parts.append(f"Please specify your {', '.join(prompts)}.")
        if invalid:
            q_parts.append(f"Please correct: {'; '.join(invalid)}.")
        raise BriefValidationError(missing_fields=missing, invalid_fields=invalid, clarification_question=" ".join(q_parts))

    cleaned = dict(raw)
    cleaned["campaign_objective"] = obj
    cleaned["budget"] = float(budget_val)
    cleaned["topics"] = topics
    if not cleaned.get("campaign_name"):
        cleaned["campaign_name"] = f"{topics[0].title()} {obj.title()}"
    if not cleaned.get("campaign_brief"):
        cleaned["campaign_brief"] = f"{obj} in {', '.join(topics)}"
    if not cleaned.get("domain"):
        cleaned["domain"] = topics[0].title()
    if cleaned.get("target_geography") is None:
        cleaned["target_geography"] = "India"
    if cleaned.get("currency") is None:
        cleaned["currency"] = "INR"
    if cleaned.get("risk_preference") not in {"balanced", "conservative", "aggressive"}:
        cleaned["risk_preference"] = "balanced"
    if cleaned.get("avoid") is None:
        cleaned["avoid"] = []
    if cleaned.get("preferred_creator_characteristics") is None:
        cleaned["preferred_creator_characteristics"] = []
    if cleaned.get("additional_requirements") is None:
        cleaned["additional_requirements"] = {}

    return CampaignBriefSchema(**cleaned)
