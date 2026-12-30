import hashlib
import hmac
import os
import sys
import uuid
from pathlib import Path
from fastapi.testclient import TestClient

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

os.environ["LLM_PROVIDER"] = "mock"
from backend.main import app

client = TestClient(app)


def run_all():
    # 1. Health
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json()["status"] == "ok", r.text

    # 2. Register & 7-day trial
    email = f"brand_{uuid.uuid4().hex[:8]}@example.com"
    r = client.post("/api/auth/register", json={"name": "Priya Sharma", "email": email, "password": "Password123!", "company": "VoltTech"})
    assert r.status_code == 201, r.text
    token = r.json()["access_token"]
    assert r.json()["user"]["subscription"]["status"] == "trialing"
    headers = {"Authorization": f"Bearer {token}"}

    # 3. Login
    r = client.post("/api/auth/login", json={"email": email, "password": "Password123!"})
    assert r.status_code == 200, r.text

    # 4. Dashboard, Creators Pagination (no 300 cap), Fashion Category, & Individual Pricing
    r = client.get("/api/dashboard", headers=headers)
    assert r.status_code == 200 and r.json()["dataset_overview"]["total_creators"] == 300, r.text
    assert "Fashion" in r.json()["dataset_overview"]["available_domains"]
    r_pg = client.get("/api/creators?page=1&page_size=24", headers=headers)
    assert r_pg.status_code == 200 and r_pg.json()["total"] == 300 and r_pg.json()["total_pages"] == 13
    assert "estimated_price_inr" in r_pg.json()["creators"][0]
    assert "benchmark_price_inr" in r_pg.json()["creators"][0]
    r_big = client.get("/api/creators?page=1&page_size=500", headers=headers)
    assert r_big.status_code == 200 and r_big.json()["count"] == 300
    r_fash = client.get("/api/creators?domain=Fashion", headers=headers)
    assert r_fash.status_code == 200 and r_fash.json()["total"] > 0 and r_fash.json()["domain_coverage_note"] is not None

    # 5. Create Campaign (invalid platform rejected, valid accepted)
    r_bad = client.post("/api/campaigns", headers=headers, json={
        "campaign_name": "Bad Platform", "objective": "Brand Awareness", "domain": "Gaming",
        "topics": ["gaming"], "budget_inr": 1000000, "platform": "Instagram",
    })
    assert r_bad.status_code == 400

    r = client.post("/api/campaigns", headers=headers, json={
        "campaign_name": "Volt Gaming Headset Launch",
        "brand_description": "Affordable wireless gaming headset",
        "objective": "Brand Awareness",
        "domain": "Gaming",
        "description": "Launch awareness in gaming and technology",
        "target_age_group": "18-29",
        "target_location": "India",
        "topics": ["gaming", "technology"],
        "avoid": ["gambling"],
        "budget_inr": 1000000,
        "max_posts_per_creator": 3,
        "duration_days": 28,
        "platform": "YouTube",
    })
    assert r.status_code == 201, r.text
    cid = r.json()["id"]

    # 6. Generate Plan (actual 3 agents + MILP + LLM)
    def assert_all_constraints(p: dict):
        assert p["feasible"] is True
        allocs = p["selected_creators"]
        b = p["total_budget"]
        assert len(allocs) >= 4
        assert sum(1 for a in allocs if a["subscribers"] >= 1_000_000) <= 2
        assert p["total_expenditure"] <= b + 1e-6
        for a in allocs:
            assert 1 <= a["posts_bought"] <= 3
            assert a["total_cost"] <= 0.35 * b + 1e-6

    r = client.post(f"/api/campaigns/{cid}/generate-plan", headers=headers, json={"provider": "mock"})
    assert r.status_code == 200, r.text
    plan = r.json()["plan"]
    assert_all_constraints(plan)

    # 7. Follow-up budget modification (₹10L -> ₹12L) + full constraint re-check
    r = client.post(f"/api/campaigns/{cid}/follow-up", headers=headers, json={"message": "Increase the budget to ₹12 lakh.", "provider": "mock"})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "revised"
    assert r.json()["plan"]["total_budget"] == 1_200_000.0
    assert r.json()["plan"]["version"] == 2
    assert_all_constraints(r.json()["plan"])

    # 8. Approve & Report
    r = client.post(f"/api/campaigns/{cid}/approve", headers=headers)
    assert r.status_code == 200 and r.json()["status"] == "approved", r.text
    r = client.get(f"/api/reports/{cid}?format=markdown", headers=headers)
    assert r.status_code == 200 and "Volt Gaming Headset Launch" in r.text

    # 9. Trial Expiry blocks new AI ops, keeps existing campaigns/reports accessible
    r = client.post("/api/subscription/simulate-expiry", headers=headers)
    assert r.status_code == 200
    r_blocked = client.post(f"/api/campaigns/{cid}/generate-plan", headers=headers, json={"provider": "mock"})
    assert r_blocked.status_code == 402
    r_rep_still_ok = client.get(f"/api/reports/{cid}", headers=headers)
    assert r_rep_still_ok.status_code == 200

    # 10. Checkout + Backend Signature Verification + Duplicate Rejection
    r_co = client.post("/api/subscription/checkout", headers=headers, json={"plan": "starter"})
    assert r_co.status_code == 200, r_co.text
    tx = r_co.json()
    pay_id = f"pay_{uuid.uuid4().hex[:12]}"
    sig = hmac.new(b"dev-razorpay-secret", f"{tx['order_id']}|{pay_id}".encode("utf-8"), hashlib.sha256).hexdigest()

    r_bad_sig = client.post("/api/subscription/verify-payment", headers=headers, json={
        "transaction_id": tx["transaction_id"], "razorpay_order_id": tx["order_id"],
        "razorpay_payment_id": pay_id, "razorpay_signature": "tampered",
    })
    assert r_bad_sig.status_code == 400

    # Re-create checkout since failed payment marked tx failed
    r_co2 = client.post("/api/subscription/checkout", headers=headers, json={"plan": "starter"})
    tx2 = r_co2.json()
    sig2 = hmac.new(b"dev-razorpay-secret", f"{tx2['order_id']}|{pay_id}".encode("utf-8"), hashlib.sha256).hexdigest()
    r_ver = client.post("/api/subscription/verify-payment", headers=headers, json={
        "transaction_id": tx2["transaction_id"], "razorpay_order_id": tx2["order_id"],
        "razorpay_payment_id": pay_id, "razorpay_signature": sig2,
    })
    assert r_ver.status_code == 200 and r_ver.json()["subscription_status"] == "active", r_ver.text

    # Duplicate verification rejected
    r_dup = client.post("/api/subscription/verify-payment", headers=headers, json={
        "transaction_id": tx2["transaction_id"], "razorpay_order_id": tx2["order_id"],
        "razorpay_payment_id": pay_id, "razorpay_signature": sig2,
    })
    assert r_dup.status_code == 409

    # 11. Evaluator Demo Mode
    r_ev = client.post("/api/auth/demo-evaluator")
    assert r_ev.status_code == 200 and r_ev.json()["user"]["role"] == "evaluator"

    # 12. Cross-user data isolation
    email_b = f"other_{uuid.uuid4().hex[:8]}@example.com"
    rb = client.post("/api/auth/register", json={"name": "User B", "email": email_b, "password": "Password123!"})
    assert rb.status_code == 201
    hb = {"Authorization": f"Bearer {rb.json()['access_token']}"}
    assert client.get(f"/api/campaigns/{cid}", headers=hb).status_code == 404
    assert client.post(f"/api/campaigns/{cid}/approve", headers=hb).status_code == 404
    assert client.get(f"/api/reports/{cid}", headers=hb).status_code == 404

    # 13. Edit Campaign (no duplicate, sets needs_recalculation, preserves historical plans)
    before_count = len(client.get("/api/campaigns", headers=headers).json()["campaigns"])
    r_ed = client.put(f"/api/campaigns/{cid}", headers=headers, json={
        "campaign_name": "Volt Headset Revised",
        "brand_description": "Updated desc",
        "objective": "Reach Maximization",
        "domain": "Gaming",
        "description": "Updated campaign",
        "target_age_group": "18-29",
        "target_location": "India",
        "topics": ["gaming", "technology"],
        "avoid": ["gambling"],
        "budget_inr": 1100000,
        "max_posts_per_creator": 3,
        "duration_days": 28,
        "platform": "YouTube",
    })
    assert r_ed.status_code == 200 and r_ed.json()["needs_recalculation"] is True
    assert len(client.get("/api/campaigns", headers=headers).json()["campaigns"]) == before_count
    assert len(client.get(f"/api/campaigns/{cid}", headers=headers).json()["plan_versions"]) == 2

    # 14. Profile edit, change password, preferences, AI status (no key leaked)
    assert client.put("/api/auth/profile", headers=headers, json={"name": "Priya Updated", "company": "VoltTech Pro"}).status_code == 200
    assert client.post("/api/auth/change-password", headers=headers, json={"current_password": "wrong", "new_password": "NewPassword1!"}).status_code == 400
    assert client.post("/api/auth/change-password", headers=headers, json={"current_password": "Password123!", "new_password": "NewPassword1!"}).status_code == 200
    assert client.put("/api/auth/preferences", headers=headers, json={"theme": "light", "email_notifications": False, "default_budget_inr": 800000, "default_duration_days": 21}).status_code == 200
    r_ai = client.get("/api/auth/ai-status", headers=headers)
    assert r_ai.status_code == 200 and "configured_gemini_model" in r_ai.json() and "AIza" not in r_ai.text

    # 15. Individual Creator Pricing attached to Plan Creators
    assert "estimated_price_inr" in plan["selected_creators"][0]
    assert "benchmark_price_inr" in plan["selected_creators"][0]

    # 16. Proper Checkout GST calculation + Test Payment Completion + Failure/Cancel (no direct activation)
    r_c3 = client.post("/api/subscription/checkout", headers=hb, json={"plan": "professional"})
    assert r_c3.status_code == 200
    co3 = r_c3.json()
    assert co3["base_amount_inr"] == 2999.0 and co3["gst_amount_inr"] > 0 and co3["total_payable_inr"] == round(co3["base_amount_inr"] + co3["gst_amount_inr"], 2)
    # Still trialing before payment verification!
    assert client.get("/api/auth/me", headers=hb).json()["subscription"]["plan"] == "trial"

    r_fail = client.post("/api/subscription/fail-payment?status_label=failed", headers=hb, json={"transaction_id": co3["transaction_id"]})
    assert r_fail.status_code == 200 and r_fail.json()["payment_status"] == "failed"
    assert client.get("/api/auth/me", headers=hb).json()["subscription"]["plan"] == "trial"

    r_c4 = client.post("/api/subscription/checkout", headers=hb, json={"plan": "professional"})
    co4 = r_c4.json()
    r_tc = client.post("/api/subscription/test-complete", headers=hb, json={"transaction_id": co4["transaction_id"]})
    assert r_tc.status_code == 200 and r_tc.json()["mode"] == "test" and r_tc.json()["subscription_status"] == "active"
    # Duplicate test-complete rejected
    assert client.post("/api/subscription/test-complete", headers=hb, json={"transaction_id": co4["transaction_id"]}).status_code == 409

    # 17. Subscription stats & billing history
    r_sub = client.get("/api/subscription", headers=hb)
    assert r_sub.status_code == 200 and r_sub.json()["usage_stats"]["ai_ops_limit"] == 250 and len(r_sub.json()["payments"]) == 2

    # 18. Account deletion with password & DELETE confirmation
    assert client.request("DELETE", "/api/auth/account", headers=hb, json={"password": "wrong", "confirm_text": "DELETE"}).status_code == 400
    assert client.request("DELETE", "/api/auth/account", headers=hb, json={"password": "Password123!", "confirm_text": "DELETE"}).status_code == 200

    print("ALL 18 BACKEND E2E CHECKS PASSED!")


if __name__ == "__main__":
    run_all()
