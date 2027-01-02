from collections import defaultdict
import time
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from sqlalchemy import inspect, text
from backend.config import CORS_ORIGINS, EVALUATOR_DEMO_MODE, PAYMENT_MODE
from backend.database import Base, engine
from backend.routers.auth_router import router as auth_router
from backend.routers.campaigns_router import router as campaigns_router
from backend.routers.discovery_router import router as discovery_router
from backend.routers.subscription_router import router as subscription_router

Base.metadata.create_all(bind=engine)


def _run_compat_migrations():
    """Safely add new columns to existing SQLite or PostgreSQL tables without losing records."""
    insp = inspect(engine)
    migrations = [
        ("users", "email_verified", "BOOLEAN DEFAULT FALSE NOT NULL"),
        ("users", "preferences_json", "TEXT DEFAULT '{}' NOT NULL"),
        ("payments", "base_amount_inr", "FLOAT DEFAULT 0.0 NOT NULL"),
        ("payments", "gst_amount_inr", "FLOAT DEFAULT 0.0 NOT NULL"),
        ("payments", "currency", "VARCHAR(8) DEFAULT 'INR' NOT NULL"),
        ("campaigns", "needs_recalculation", "BOOLEAN DEFAULT FALSE NOT NULL"),
    ]
    with engine.begin() as conn:
        for tbl, col, ddl in migrations:
            existing = {c["name"] for c in insp.get_columns(tbl)}
            if col not in existing:
                conn.execute(text(f"ALTER TABLE {tbl} ADD COLUMN {col} {ddl}"))


_run_compat_migrations()

app = FastAPI(
    title="Spend It Right API",
    description="AI-powered influencer investment & campaign planning platform (IITG EnCode 2027).",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials="*" not in CORS_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Simple in-memory rate limiter (180 requests / 60s per client IP)
_RATE_BUCKETS: dict[str, list[float]] = defaultdict(list)


@app.middleware("http")
async def rate_limit_middleware(request: Request, call_next):
    if request.url.path != "/api/health":
        ip = request.client.host if request.client else "unknown"
        now = time.time()
        bucket = [t for t in _RATE_BUCKETS[ip] if now - t < 60.0]
        if len(bucket) >= 180:
            return JSONResponse(status_code=429, content={"detail": "Rate limit exceeded. Please wait a moment."})
        bucket.append(now)
        _RATE_BUCKETS[ip] = bucket
    return await call_next(request)


@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "service": "spend-it-right-backend",
        "evaluator_demo_mode": EVALUATOR_DEMO_MODE,
        "payment_mode": PAYMENT_MODE,
    }


app.include_router(auth_router)
app.include_router(campaigns_router)
app.include_router(discovery_router)
app.include_router(subscription_router)
