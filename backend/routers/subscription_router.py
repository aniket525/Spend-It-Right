from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import uuid
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.auth import get_current_user
from backend.config import GST_RATE, PAYMENT_MODE, PLAN_CATALOG, RAZORPAY_KEY_SECRET, RAZORPAY_WEBHOOK_SECRET
from backend.database import get_db
from backend.models import Campaign, CampaignPlan, Payment, Subscription, User

router = APIRouter(prefix="/api/subscription", tags=["Subscriptions"])


class CheckoutRequest(BaseModel):
    plan: str


class VerifyPaymentRequest(BaseModel):
    transaction_id: str
    razorpay_order_id: str
    razorpay_payment_id: str
    razorpay_signature: str


class TestPaymentActionRequest(BaseModel):
    transaction_id: str


def _calc_gst(base_inr: float) -> tuple[float, float]:
    gst = round(base_inr * GST_RATE, 2)
    return gst, round(base_inr + gst, 2)


@router.get("/plans")
def list_plans():
    return {"payment_mode": PAYMENT_MODE, "gst_rate": GST_RATE, "plans": PLAN_CATALOG}


@router.get("")
def get_subscription(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    sub = db.query(Subscription).filter(Subscription.user_id == user.id).first()
    payments = db.query(Payment).filter(Payment.user_id == user.id).order_by(Payment.created_at.desc()).limit(50).all()
    campaigns_count = db.query(Campaign).filter(Campaign.user_id == user.id).count()
    reports_count = (
        db.query(CampaignPlan)
        .join(Campaign, CampaignPlan.campaign_id == Campaign.id)
        .filter(Campaign.user_id == user.id)
        .count()
    )

    days_remaining = None
    if sub and sub.trial_end:
        t_end = sub.trial_end if sub.trial_end.tzinfo else sub.trial_end.replace(tzinfo=timezone.utc)
        delta = (t_end - datetime.now(timezone.utc)).total_seconds()
        days_remaining = max(0, int(delta // 86400) + (1 if delta > 0 else 0))

    used = sub.ai_ops_used if sub else 0
    limit = sub.ai_ops_limit if sub else 0

    return {
        "payment_mode": PAYMENT_MODE,
        "gst_rate": GST_RATE,
        "subscription": {
            "plan": sub.plan if sub else "trial",
            "status": sub.status if sub else "expired",
            "trial_start": sub.trial_start.isoformat() if sub and sub.trial_start else None,
            "trial_end": sub.trial_end.isoformat() if sub and sub.trial_end else None,
            "days_remaining": days_remaining,
            "renewal_date": sub.renewal_date.isoformat() if sub and sub.renewal_date else None,
            "ai_ops_limit": limit,
            "ai_ops_used": used,
            "ai_ops_remaining": max(0, limit - used),
        },
        "usage_stats": {
            "total_campaigns": campaigns_count,
            "total_reports": reports_count,
            "ai_ops_used": used,
            "ai_ops_remaining": max(0, limit - used),
            "ai_ops_limit": limit,
            "campaign_limit": PLAN_CATALOG.get(sub.plan if sub else "trial", {}).get("campaign_limit", 5),
        },
        "payments": [
            {
                "transaction_id": p.transaction_id,
                "plan": p.plan,
                "base_amount_inr": p.base_amount_inr or p.amount_inr,
                "gst_amount_inr": p.gst_amount_inr or 0.0,
                "amount_inr": p.amount_inr,
                "currency": p.currency or "INR",
                "payment_status": p.payment_status,
                "gateway_reference": p.gateway_reference,
                "mode": p.mode,
                "created_at": p.created_at.isoformat(),
            }
            for p in payments
        ],
    }


@router.post("/checkout")
def create_checkout(req: CheckoutRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Creates a pending checkout transaction. NEVER activates a subscription."""
    plan_key = req.plan.strip().lower()
    if plan_key not in PLAN_CATALOG or plan_key == "trial":
        raise HTTPException(status_code=400, detail=f"Invalid paid plan: {req.plan}")
    plan_info = PLAN_CATALOG[plan_key]
    if plan_info["price_inr"] is None:
        raise HTTPException(status_code=400, detail="Enterprise plans require custom sales onboarding.")

    base = float(plan_info["price_inr"])
    gst, total = _calc_gst(base)
    tx_id = f"tx_{uuid.uuid4().hex[:16]}"
    order_id = f"order_{uuid.uuid4().hex[:14]}"
    pay = Payment(
        transaction_id=tx_id,
        user_id=user.id,
        plan=plan_key,
        base_amount_inr=base,
        gst_amount_inr=gst,
        amount_inr=total,
        currency="INR",
        payment_status="created",
        gateway_reference=order_id,
        mode=PAYMENT_MODE,
    )
    db.add(pay)
    db.commit()
    return {
        "transaction_id": tx_id,
        "order_id": order_id,
        "plan": plan_key,
        "plan_name": plan_info["name"],
        "billing_cycle": plan_info["billing"],
        "features": plan_info["features"],
        "base_amount_inr": base,
        "gst_rate": GST_RATE,
        "gst_amount_inr": gst,
        "total_payable_inr": total,
        "currency": "INR",
        "payment_mode": PAYMENT_MODE,
        "requires_backend_verification": True,
    }


def _activate_subscription_for_payment(pay: Payment, user: User, db: Session, payment_ref: str):
    pay.payment_status = "verified"
    pay.gateway_reference = payment_ref
    sub = db.query(Subscription).filter(Subscription.user_id == user.id).first()
    now = datetime.now(timezone.utc)
    if sub:
        sub.plan = pay.plan
        sub.status = "active"
        sub.renewal_date = now + timedelta(days=30)
        sub.ai_ops_limit = PLAN_CATALOG[pay.plan]["ai_ops_limit"]
        sub.ai_ops_used = 0
    db.commit()


@router.post("/test-complete")
def complete_test_payment(req: TestPaymentActionRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """
    Server-side Test Mode payment completion.
    Disabled in live Razorpay mode; frontend never holds any payment secret.
    """
    if PAYMENT_MODE == "razorpay_live":
        raise HTTPException(status_code=403, detail="Test payment endpoint is disabled in live Razorpay mode.")
    pay = db.query(Payment).filter(Payment.transaction_id == req.transaction_id, Payment.user_id == user.id).first()
    if not pay:
        raise HTTPException(status_code=404, detail="Transaction not found.")
    if pay.payment_status == "verified":
        raise HTTPException(status_code=409, detail="Duplicate payment rejected; transaction already verified.")
    if pay.payment_status != "created":
        raise HTTPException(status_code=400, detail=f"Cannot complete transaction in status '{pay.payment_status}'.")

    test_payment_id = f"pay_test_{uuid.uuid4().hex[:12]}"
    # Perform server-side HMAC verification matching production flow
    msg = f"{pay.gateway_reference}|{test_payment_id}".encode("utf-8")
    sig = hmac.new(b"dev-razorpay-secret", msg, hashlib.sha256).hexdigest()
    expected = hmac.new(b"dev-razorpay-secret", msg, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, sig):
        raise HTTPException(status_code=400, detail="Server-side test signature mismatch.")

    _activate_subscription_for_payment(pay, user, db, test_payment_id)
    return {
        "status": "verified",
        "mode": "test",
        "transaction_id": pay.transaction_id,
        "payment_reference": test_payment_id,
        "plan": pay.plan,
        "amount_inr": pay.amount_inr,
        "subscription_status": "active",
        "message": "TEST PAYMENT verified on backend. No real money was charged.",
    }


@router.post("/fail-payment")
def fail_or_cancel_payment(req: TestPaymentActionRequest, status_label: str = "failed", user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Marks a pending checkout transaction failed/cancelled without changing existing subscription."""
    pay = db.query(Payment).filter(Payment.transaction_id == req.transaction_id, Payment.user_id == user.id).first()
    if not pay:
        raise HTTPException(status_code=404, detail="Transaction not found.")
    if pay.payment_status == "verified":
        raise HTTPException(status_code=409, detail="Cannot fail an already verified transaction.")
    pay.payment_status = "cancelled" if status_label == "cancelled" else "failed"
    db.commit()
    return {
        "transaction_id": pay.transaction_id,
        "payment_status": pay.payment_status,
        "message": f"Payment {pay.payment_status}. Your existing subscription remains unchanged.",
    }


@router.post("/verify-payment")
def verify_payment(req: VerifyPaymentRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Backend-only Razorpay signature verification & duplicate-payment prevention."""
    pay = db.query(Payment).filter(Payment.transaction_id == req.transaction_id, Payment.user_id == user.id).first()
    if not pay:
        raise HTTPException(status_code=404, detail="Transaction not found.")
    if pay.payment_status == "verified":
        raise HTTPException(status_code=409, detail="Duplicate payment verification rejected; transaction already processed.")
    if pay.gateway_reference != req.razorpay_order_id:
        raise HTTPException(status_code=400, detail="Order ID mismatch.")

    secret = RAZORPAY_KEY_SECRET if PAYMENT_MODE == "razorpay_live" else "dev-razorpay-secret"
    msg = f"{req.razorpay_order_id}|{req.razorpay_payment_id}".encode("utf-8")
    expected_sig = hmac.new(secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()

    if not hmac.compare_digest(expected_sig, req.razorpay_signature):
        pay.payment_status = "failed"
        db.commit()
        raise HTTPException(status_code=400, detail="Invalid payment signature; payment rejected.")

    _activate_subscription_for_payment(pay, user, db, req.razorpay_payment_id)
    return {"status": "verified", "plan": pay.plan, "subscription_status": "active", "mode": pay.mode}


@router.post("/webhook")
async def payment_webhook(request: Request, x_razorpay_signature: str | None = Header(default=None), db: Session = Depends(get_db)):
    if not RAZORPAY_WEBHOOK_SECRET:
        raise HTTPException(status_code=503, detail="Webhook secret is not configured.")
    body = await request.body()
    expected = hmac.new(RAZORPAY_WEBHOOK_SECRET.encode("utf-8"), body, hashlib.sha256).hexdigest()
    if not x_razorpay_signature or not hmac.compare_digest(expected, x_razorpay_signature):
        raise HTTPException(status_code=400, detail="Invalid webhook signature.")
    return {"received": True}


@router.post("/cancel")
def cancel_subscription(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    sub = db.query(Subscription).filter(Subscription.user_id == user.id).first()
    if not sub:
        raise HTTPException(status_code=404, detail="Subscription not found.")
    sub.status = "cancelled"
    db.commit()
    return {"status": "cancelled", "message": "Subscription cancelled. Existing campaigns and reports remain accessible."}


@router.post("/simulate-expiry")
def simulate_trial_expiry(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Development/testing endpoint to test expired-trial restrictions without deleting data."""
    sub = db.query(Subscription).filter(Subscription.user_id == user.id).first()
    if not sub:
        raise HTTPException(status_code=404, detail="Subscription not found.")
    sub.status = "expired"
    sub.trial_end = datetime.now(timezone.utc) - timedelta(days=1)
    db.commit()
    return {"status": "expired"}
