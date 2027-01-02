import os
import secrets
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

IS_PRODUCTION = (
    os.getenv("ENVIRONMENT", os.getenv("APP_ENV", "development")).strip().lower() == "production"
    or os.getenv("RENDER", "").strip().lower() == "true"
)

DATABASE_DIR = BASE_DIR / "database"
_raw_database_url = os.getenv("DATABASE_URL", "").strip()
if _raw_database_url.startswith("postgres://"):
    DATABASE_URL = _raw_database_url.replace("postgres://", "postgresql://", 1)
elif _raw_database_url:
    DATABASE_URL = _raw_database_url
else:
    DATABASE_DIR.mkdir(parents=True, exist_ok=True)
    DATABASE_URL = f"sqlite:///{(DATABASE_DIR / 'spend_it_right.db').as_posix()}"

_env_jwt_secret = os.getenv("JWT_SECRET", "").strip()
if _env_jwt_secret:
    JWT_SECRET = _env_jwt_secret
elif IS_PRODUCTION:
    raise RuntimeError("JWT_SECRET environment variable must be set in production.")
else:
    # Ephemeral process-local secret for local development when JWT_SECRET is unset
    JWT_SECRET = secrets.token_urlsafe(32)

JWT_ALGORITHM = "HS256"
JWT_EXPIRE_MINUTES = int(os.getenv("JWT_EXPIRE_MINUTES", "1440"))

TRIAL_DAYS = int(os.getenv("TRIAL_DAYS", "7"))
TRIAL_AI_OPS_LIMIT = int(os.getenv("TRIAL_AI_OPS_LIMIT", "15"))

EVALUATOR_DEMO_MODE = os.getenv("EVALUATOR_DEMO_MODE", "true").lower() == "true"

_default_cors = (
    "http://localhost:5173,http://127.0.0.1:5173,"
    "http://localhost:3000,http://127.0.0.1:3000"
)
_raw_cors = os.getenv("CORS_ORIGINS", _default_cors)
CORS_ORIGINS = [o.strip() for o in _raw_cors.split(",") if o.strip()]

RAZORPAY_KEY_ID = os.getenv("RAZORPAY_KEY_ID", "")
RAZORPAY_KEY_SECRET = os.getenv("RAZORPAY_KEY_SECRET", "")
RAZORPAY_WEBHOOK_SECRET = os.getenv("RAZORPAY_WEBHOOK_SECRET", "").strip()
if IS_PRODUCTION and RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET and not RAZORPAY_WEBHOOK_SECRET:
    raise RuntimeError("RAZORPAY_WEBHOOK_SECRET must be set when live Razorpay keys are enabled in production.")
DEFAULT_PREDICTION_DATE = os.getenv("DEFAULT_PREDICTION_DATE", "2026-10-01T00:00:00Z")
INFLUENCER_INTEL_V2_ENABLED = os.getenv("INFLUENCER_INTEL_V2_ENABLED", "false").lower() == "true"
CAMPAIGN_AUDITOR_P2_ENABLED = os.getenv("CAMPAIGN_AUDITOR_P2_ENABLED", "false").lower() == "true"
TREND_SCOUT_P2_ENABLED = os.getenv("TREND_SCOUT_P2_ENABLED", "false").lower() == "true"
UNSEEN_DISCOVERY_ENABLED = os.getenv("UNSEEN_DISCOVERY_ENABLED", "false").lower() == "true"
MIN_CREATOR_SUBSCRIBERS = int(os.getenv("MIN_CREATOR_SUBSCRIBERS", "4000"))
LLM_PROVIDER_DEFAULT = os.getenv("LLM_PROVIDER", "gemini" if os.getenv("GEMINI_API_KEY") else "mock")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3-flash-preview")
GST_RATE = float(os.getenv("GST_RATE", "0.18"))
PAYMENT_MODE = "razorpay_live" if (RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET) else "test"

FASHION_KEYWORDS = [
    "fashion", "style", "outfit", "clothing", "wardrobe",
    "styling", "apparel", "wear", "menswear", "streetwear",
]

PLAN_CATALOG = {
    "trial": {
        "name": "Free Trial",
        "price_inr": 0,
        "billing": "7 days",
        "campaign_limit": 5,
        "ai_ops_limit": TRIAL_AI_OPS_LIMIT,
        "support": "Community / Evaluator",
        "features": ["Full 3-Agent + Planner access", "Up to 15 AI plan/follow-up runs", "7-day evaluation window", "Markdown & JSON reports"],
    },
    "starter": {
        "name": "Starter",
        "price_inr": 999,
        "billing": "month",
        "campaign_limit": 20,
        "ai_ops_limit": 50,
        "support": "Standard Email",
        "features": ["50 AI campaign & follow-up runs/mo", "Up to 20 saved campaigns", "Full Trend Scout, Intel & Auditor", "Exportable campaign reports"],
    },
    "professional": {
        "name": "Professional",
        "price_inr": 2999,
        "billing": "month",
        "campaign_limit": 100,
        "ai_ops_limit": 250,
        "support": "Priority Email",
        "features": ["250 AI campaign & follow-up runs/mo", "Up to 100 saved campaigns", "Live Gemini orchestration", "Individual pricing & multi-plan history"],
    },
    "enterprise": {
        "name": "Enterprise",
        "price_inr": None,
        "billing": "custom",
        "campaign_limit": 10000,
        "ai_ops_limit": 10000,
        "support": "Dedicated SLA",
        "features": ["Unlimited team seats", "Custom rate-card & API access", "Dedicated evaluator SLA"],
    },
}
