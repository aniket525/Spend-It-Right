from datetime import datetime, timezone
from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship
from backend.database import Base


def utcnow():
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(120), nullable=False)
    email = Column(String(255), unique=True, index=True, nullable=False)
    password_hash = Column(String(255), nullable=False)
    role = Column(String(32), default="user", nullable=False)  # "user" | "evaluator"
    company = Column(String(160), default="", nullable=False)
    email_verified = Column(Boolean, default=False, nullable=False)
    preferences_json = Column(Text, default='{"theme":"light","email_notifications":true,"default_budget_inr":1000000,"default_duration_days":28}', nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    subscription = relationship("Subscription", back_populates="user", uselist=False, cascade="all, delete-orphan")
    campaigns = relationship("Campaign", back_populates="user", cascade="all, delete-orphan")
    payments = relationship("Payment", back_populates="user", cascade="all, delete-orphan")
    usage_logs = relationship("UsageLog", back_populates="user", cascade="all, delete-orphan")


class Subscription(Base):
    __tablename__ = "subscriptions"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), unique=True, nullable=False)
    plan = Column(String(32), default="trial", nullable=False)  # trial | starter | professional | enterprise
    status = Column(String(32), default="trialing", nullable=False)  # trialing | active | expired | cancelled
    trial_start = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    trial_end = Column(DateTime(timezone=True), nullable=False)
    renewal_date = Column(DateTime(timezone=True), nullable=True)
    ai_ops_limit = Column(Integer, default=15, nullable=False)
    ai_ops_used = Column(Integer, default=0, nullable=False)

    user = relationship("User", back_populates="subscription")


class Payment(Base):
    __tablename__ = "payments"

    id = Column(Integer, primary_key=True, index=True)
    transaction_id = Column(String(128), unique=True, index=True, nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    plan = Column(String(32), nullable=False)
    amount_inr = Column(Float, nullable=False)
    base_amount_inr = Column(Float, default=0.0, nullable=False)
    gst_amount_inr = Column(Float, default=0.0, nullable=False)
    currency = Column(String(8), default="INR", nullable=False)
    payment_status = Column(String(32), nullable=False)  # created | verified | failed | cancelled
    gateway_reference = Column(String(128), nullable=False)
    mode = Column(String(32), default="development", nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    user = relationship("User", back_populates="payments")


class Campaign(Base):
    __tablename__ = "campaigns"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    campaign_name = Column(String(200), nullable=False)
    brand_description = Column(Text, default="", nullable=False)
    objective = Column(String(120), nullable=False)
    domain = Column(String(80), nullable=False)
    description = Column(Text, default="", nullable=False)
    target_age_group = Column(String(80), default="18-34", nullable=False)
    target_location = Column(String(120), default="India", nullable=False)
    target_audience = Column(Text, default="", nullable=False)
    topics_json = Column(Text, nullable=False)
    avoid_json = Column(Text, default="[]", nullable=False)
    budget_inr = Column(Float, nullable=False)
    max_creators = Column(Integer, nullable=True)
    max_posts_per_creator = Column(Integer, default=3, nullable=False)
    duration_days = Column(Integer, default=28, nullable=False)
    platform = Column(String(32), default="YouTube", nullable=False)
    status = Column(String(32), default="draft", nullable=False)  # draft | planned | approved
    needs_recalculation = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    user = relationship("User", back_populates="campaigns")
    plans = relationship("CampaignPlan", back_populates="campaign", cascade="all, delete-orphan", order_by="CampaignPlan.version")
    messages = relationship("ConversationMessage", back_populates="campaign", cascade="all, delete-orphan", order_by="ConversationMessage.id")


class CampaignPlan(Base):
    __tablename__ = "campaign_plans"

    id = Column(Integer, primary_key=True, index=True)
    campaign_id = Column(Integer, ForeignKey("campaigns.id"), nullable=False)
    version = Column(Integer, default=1, nullable=False)
    feasible = Column(Boolean, nullable=False)
    status_reason = Column(Text, default="", nullable=False)
    prediction_date = Column(String(64), nullable=False)
    total_budget = Column(Float, nullable=False)
    total_expenditure = Column(Float, nullable=False)
    remaining_budget = Column(Float, nullable=False)
    selected_creators_json = Column(Text, nullable=False)
    strongest_rejected_json = Column(Text, nullable=False)
    sample_rejected_json = Column(Text, nullable=False)
    summary_metrics_json = Column(Text, nullable=False)
    agent_insights_json = Column(Text, nullable=False)
    explanation = Column(Text, nullable=False)
    approval_status = Column(String(32), default="pending_approval", nullable=False)
    approved_at = Column(DateTime(timezone=True), nullable=True)
    timings_json = Column(Text, nullable=False)
    llm_usage_json = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    campaign = relationship("Campaign", back_populates="plans")


class ConversationMessage(Base):
    __tablename__ = "conversation_messages"

    id = Column(Integer, primary_key=True, index=True)
    campaign_id = Column(Integer, ForeignKey("campaigns.id"), nullable=False)
    role = Column(String(24), nullable=False)
    content = Column(Text, nullable=False)
    metadata_json = Column(Text, default="{}", nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    campaign = relationship("Campaign", back_populates="messages")


class UsageLog(Base):
    __tablename__ = "usage_logs"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    campaign_id = Column(Integer, nullable=True)
    operation = Column(String(64), nullable=False)
    provider = Column(String(48), nullable=False)
    model = Column(String(80), nullable=False)
    total_tokens = Column(Integer, nullable=True)
    api_cost_usd = Column(Float, nullable=True)
    planner_time_ms = Column(Float, nullable=False)
    total_time_ms = Column(Float, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    user = relationship("User", back_populates="usage_logs")


class DiscoveredCreator(Base):
    """Persisted registry for existing and externally discovered unseen creators (never auto-promoted to verified)."""
    __tablename__ = "discovered_creators"

    id = Column(Integer, primary_key=True, index=True)
    identity_key = Column(String(255), unique=True, index=True, nullable=False)
    platform = Column(String(32), default="YouTube", nullable=False, index=True)
    channel_id = Column(String(128), default="", nullable=False, index=True)
    username = Column(String(160), default="", nullable=False)
    profile_url = Column(String(512), default="", nullable=False)
    creator_name = Column(String(200), nullable=False)
    profile_image_url = Column(String(512), default="", nullable=False)
    classification = Column(String(24), nullable=False, index=True)  # "existing" | "unseen"
    validation_status = Column(String(32), nullable=False, index=True)  # "validated" | "incomplete" | "suspicious" | "rejected"
    discovery_source = Column(String(64), nullable=False)
    discovery_query = Column(String(255), default="", nullable=False)
    domain = Column(String(80), default="", nullable=False, index=True)
    subscribers = Column(Integer, nullable=True)
    avg_views = Column(Float, nullable=True)
    median_views = Column(Float, nullable=True)
    engagement_rate_pct = Column(Float, nullable=True)
    recent_posts_count = Column(Integer, nullable=True)
    total_video_count = Column(Integer, nullable=True)
    last_published_at = Column(String(64), nullable=True)
    domain_relevance_score = Column(Float, default=0.0, nullable=False)
    topic_relevance_score = Column(Float, default=0.0, nullable=False)
    trust_status = Column(String(32), default="unverified", nullable=False)
    trust_score = Column(Float, nullable=True)
    prediction_confidence = Column(String(32), default="insufficient_data", nullable=False)
    predicted_views = Column(Float, nullable=True)
    prediction_note = Column(Text, default="", nullable=False)
    estimated_cost_inr = Column(Float, nullable=True)
    unified_rank_score = Column(Float, default=0.0, nullable=False)
    recommendation_explanation = Column(Text, default="", nullable=False)
    flags_json = Column(Text, default="[]", nullable=False)
    data_breakdown_json = Column(Text, default="{}", nullable=False)
    discovered_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class DiscoverySession(Base):
    """Audit log and cache record for campaign-aware discovery sessions."""
    __tablename__ = "discovery_sessions"

    id = Column(Integer, primary_key=True, index=True)
    query_hash = Column(String(64), index=True, nullable=False)
    campaign_name = Column(String(200), default="", nullable=False)
    domain = Column(String(80), default="", nullable=False)
    queries_json = Column(Text, default="[]", nullable=False)
    provider = Column(String(64), nullable=False)
    status = Column(String(32), default="ok", nullable=False)  # ok | degraded | error
    error_message = Column(Text, default="", nullable=False)
    existing_count = Column(Integer, default=0, nullable=False)
    unseen_count = Column(Integer, default=0, nullable=False)
    validated_count = Column(Integer, default=0, nullable=False)
    incomplete_count = Column(Integer, default=0, nullable=False)
    rejected_count = Column(Integer, default=0, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
