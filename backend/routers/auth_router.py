from datetime import datetime, timedelta, timezone
import json
import os
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.auth import create_access_token, get_current_user, hash_password, verify_password
from backend.config import EVALUATOR_DEMO_MODE, GEMINI_MODEL, LLM_PROVIDER_DEFAULT, TRIAL_AI_OPS_LIMIT, TRIAL_DAYS
from backend.database import get_db
from backend.models import Subscription, UsageLog, User

router = APIRouter(prefix="/api/auth", tags=["Authentication"])


class RegisterRequest(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=5, max_length=255)
    password: str = Field(min_length=6, max_length=128)
    company: str = Field(default="", max_length=160)


class LoginRequest(BaseModel):
    email: str
    password: str


class ResetPasswordRequest(BaseModel):
    email: str
    new_password: str = Field(min_length=6, max_length=128)


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str = Field(min_length=6, max_length=128)


class UpdateProfileRequest(BaseModel):
    name: str | None = None
    company: str | None = None


class UpdatePreferencesRequest(BaseModel):
    theme: str = "light"
    email_notifications: bool = True
    default_budget_inr: float = 1000000.0
    default_duration_days: int = 28


class DeleteAccountRequest(BaseModel):
    password: str | None = None
    confirm_text: str = ""


def _parse_prefs(user: User) -> dict:
    try:
        return json.loads(user.preferences_json or "{}")
    except Exception:
        return {"theme": "light", "email_notifications": True, "default_budget_inr": 1000000, "default_duration_days": 28}


def _serialize_user(user: User, sub: Subscription | None) -> dict:
    return {
        "id": user.id,
        "name": user.name,
        "email": user.email,
        "role": user.role,
        "company": user.company,
        "email_verified": bool(getattr(user, "email_verified", False)),
        "preferences": _parse_prefs(user),
        "created_at": user.created_at.isoformat() if user.created_at else None,
        "subscription": {
            "plan": sub.plan if sub else "trial",
            "status": sub.status if sub else "expired",
            "trial_start": sub.trial_start.isoformat() if sub and sub.trial_start else None,
            "trial_end": sub.trial_end.isoformat() if sub and sub.trial_end else None,
            "renewal_date": sub.renewal_date.isoformat() if sub and sub.renewal_date else None,
            "ai_ops_limit": sub.ai_ops_limit if sub else 0,
            "ai_ops_used": sub.ai_ops_used if sub else 0,
        },
    }


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register(req: RegisterRequest, db: Session = Depends(get_db)):
    email = req.email.strip().lower()
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(status_code=400, detail="Email is already registered.")
    user = User(
        name=req.name.strip(),
        email=email,
        password_hash=hash_password(req.password),
        role="user",
        company=req.company.strip(),
        email_verified=False,
    )
    db.add(user)
    db.flush()
    now = datetime.now(timezone.utc)
    sub = Subscription(
        user_id=user.id,
        plan="trial",
        status="trialing",
        trial_start=now,
        trial_end=now + timedelta(days=TRIAL_DAYS),
        ai_ops_limit=TRIAL_AI_OPS_LIMIT,
        ai_ops_used=0,
    )
    db.add(sub)
    db.commit()
    db.refresh(user)
    token = create_access_token(user)
    return {"access_token": token, "token_type": "bearer", "user": _serialize_user(user, sub)}


@router.post("/login")
def login(req: LoginRequest, db: Session = Depends(get_db)):
    email = req.email.strip().lower()
    user = db.query(User).filter(User.email == email).first()
    if not user or not verify_password(req.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password.")
    sub = db.query(Subscription).filter(Subscription.user_id == user.id).first()
    if sub and sub.status == "trialing":
        t_end = sub.trial_end if sub.trial_end.tzinfo else sub.trial_end.replace(tzinfo=timezone.utc)
        if datetime.now(timezone.utc) > t_end:
            sub.status = "expired"
            db.commit()
    token = create_access_token(user)
    return {"access_token": token, "token_type": "bearer", "user": _serialize_user(user, sub)}


@router.post("/demo-evaluator")
def demo_evaluator_login(db: Session = Depends(get_db)):
    """Controlled IITG evaluator/judge access without payment friction."""
    if not EVALUATOR_DEMO_MODE:
        raise HTTPException(status_code=403, detail="Evaluator demo mode is disabled.")
    email = "evaluator@iitg.ac.in"
    user = db.query(User).filter(User.email == email).first()
    if not user:
        user = User(
            name="IITG Judge Evaluator",
            email=email,
            password_hash=hash_password("iitg-evaluator-demo"),
            role="evaluator",
            company="IIT Guwahati EnCode 2027",
            email_verified=True,
        )
        db.add(user)
        db.flush()
        now = datetime.now(timezone.utc)
        sub = Subscription(
            user_id=user.id,
            plan="enterprise",
            status="active",
            trial_start=now,
            trial_end=now + timedelta(days=365),
            ai_ops_limit=10000,
            ai_ops_used=0,
        )
        db.add(sub)
        db.commit()
        db.refresh(user)
    sub = db.query(Subscription).filter(Subscription.user_id == user.id).first()
    token = create_access_token(user)
    return {"access_token": token, "token_type": "bearer", "user": _serialize_user(user, sub)}


@router.post("/reset-password")
def reset_password(req: ResetPasswordRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == req.email.strip().lower()).first()
    if not user:
        raise HTTPException(status_code=404, detail="No account found with that email.")
    user.password_hash = hash_password(req.new_password)
    db.commit()
    return {"message": "Password updated successfully."}


@router.post("/change-password")
def change_password(req: ChangePasswordRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not verify_password(req.current_password, user.password_hash):
        raise HTTPException(status_code=400, detail="Current password is incorrect.")
    if req.current_password == req.new_password:
        raise HTTPException(status_code=400, detail="New password must be different from current password.")
    user.password_hash = hash_password(req.new_password)
    db.commit()
    return {"message": "Password changed successfully."}


@router.post("/resend-verification")
def resend_verification(user: User = Depends(get_current_user)):
    if user.email_verified:
        return {"email_verified": True, "message": "Your email is already verified."}
    return {
        "email_verified": False,
        "smtp_configured": False,
        "message": "Verification email flow requires SMTP configuration in production. Account remains usable during free trial / evaluation.",
    }


@router.put("/preferences")
def update_preferences(req: UpdatePreferencesRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if req.theme not in ("light", "dark"):
        raise HTTPException(status_code=400, detail="Theme must be 'light' or 'dark'.")
    if req.default_budget_inr <= 0:
        raise HTTPException(status_code=400, detail="Default budget must be positive.")
    prefs = {
        "theme": req.theme,
        "email_notifications": bool(req.email_notifications),
        "default_budget_inr": float(req.default_budget_inr),
        "default_duration_days": max(7, min(180, int(req.default_duration_days))),
    }
    user.preferences_json = json.dumps(prefs)
    db.commit()
    sub = db.query(Subscription).filter(Subscription.user_id == user.id).first()
    return _serialize_user(user, sub)


@router.get("/ai-status")
def get_ai_status(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    last_log = (
        db.query(UsageLog)
        .filter(UsageLog.user_id == user.id)
        .order_by(UsageLog.created_at.desc())
        .first()
    )
    has_key = bool(os.getenv("GEMINI_API_KEY"))
    return {
        "active_provider": LLM_PROVIDER_DEFAULT,
        "configured_gemini_model": GEMINI_MODEL,
        "gemini_api_key_configured": has_key,
        "connection_status": "configured" if has_key else "mock_offline_mode",
        "last_successful_run": last_log.created_at.isoformat() if last_log else None,
        "last_model_used": last_log.model if last_log else None,
        "note": "API keys are never exposed to the client.",
    }


@router.delete("/account")
def delete_account(req: DeleteAccountRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.role == "evaluator":
        raise HTTPException(status_code=403, detail="Shared IITG Evaluator demo account cannot be deleted.")
    if req.confirm_text.strip().upper() != "DELETE":
        raise HTTPException(status_code=400, detail="Type DELETE to confirm account deletion.")
    if req.password is None or not verify_password(req.password, user.password_hash):
        raise HTTPException(status_code=400, detail="Password verification failed.")
    removed_campaigns = len(user.campaigns)
    db.delete(user)
    db.commit()
    return {"deleted": True, "removed_campaigns": removed_campaigns, "message": "Account and all stored campaigns/reports have been permanently deleted."}


@router.post("/logout")
def logout():
    return {"message": "Logged out successfully. Discard client token."}


@router.get("/me")
def me(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    sub = db.query(Subscription).filter(Subscription.user_id == user.id).first()
    return _serialize_user(user, sub)


@router.put("/profile")
def update_profile(req: UpdateProfileRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if req.name is not None:
        if len(req.name.strip()) < 2:
            raise HTTPException(status_code=400, detail="Name must be at least 2 characters.")
        user.name = req.name.strip()
    if req.company is not None:
        user.company = req.company.strip()
    db.commit()
    sub = db.query(Subscription).filter(Subscription.user_id == user.id).first()
    return _serialize_user(user, sub)
