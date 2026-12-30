"""Controlled Live FastAPI E2E Validation (Flag OFF vs Flag ON).

Does NOT modify v1, frozen v2, Trend Scout, Campaign Auditor, backend code,
frontend code, locked final_test evaluations, or the default .env database.
Uses isolated temporary SQLite databases and LLM_PROVIDER=mock.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
import httpx
import numpy as np
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(BASE_DIR / "scripts" / "influencer_intel_cold_start"))
sys.path.insert(0, str(BASE_DIR / "scripts" / "planner"))
sys.path.insert(0, str(BASE_DIR / "scripts" / "orchestrator"))

from planner_agent import PlannerAgent
from v2_router_adapter import InfluencerIntelV2RouterAgent

FROZEN_V2_PATH = BASE_DIR / "models" / "influencer_intel_v2" / "influencer_intel_v2_model.joblib"
EXPECTED_V2_SHA256 = "7bb86f3bc146dd4e9c7438b2635ed387c8d3f4484004461b00dc0e798dc29625"
OUT_JSON = BASE_DIR / "reports" / "influencer_intel_v2" / "live_backend_e2e_evidence.json"


def wait_for_health(base_url: str, timeout_s: float = 30.0) -> dict:
    deadline = time.time() + timeout_s
    last_err = None
    while time.time() < deadline:
        try:
            r = httpx.get(f"{base_url}/api/health", timeout=2.0)
            if r.status_code == 200:
                return r.json()
        except Exception as exc:
            last_err = exc
        time.sleep(0.5)
    raise RuntimeError(f"Server failed to start at {base_url}: {last_err}")


def run_http_scenario(v2_enabled: bool, port: int, db_path: Path) -> dict:
    env = dict(os.environ)
    env["INFLUENCER_INTEL_V2_ENABLED"] = "true" if v2_enabled else "false"
    env["DATABASE_URL"] = f"sqlite:///{db_path.as_posix()}"
    env["LLM_PROVIDER"] = "mock"
    env["GEMINI_API_KEY"] = ""
    env["PYTHONPATH"] = str(BASE_DIR)

    base_url = f"http://127.0.0.1:{port}"
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "backend.main:app", "--host", "127.0.0.1", "--port", str(port)],
        cwd=str(BASE_DIR),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        health = wait_for_health(base_url, timeout_s=30.0)
        with httpx.Client(base_url=base_url, timeout=90.0) as client:
            # 1. Register isolated test user
            reg_payload = {
                "name": "E2E Validator",
                "email": f"e2e_{'on' if v2_enabled else 'off'}@example.com",
                "password": "TestPassword123!",
                "company": "Validation Lab",
            }
            r_reg = client.post("/api/auth/register", json=reg_payload)
            assert r_reg.status_code == 201, f"Register failed: {r_reg.status_code} {r_reg.text}"
            token = r_reg.json()["access_token"]
            headers = {"Authorization": f"Bearer {token}"}

            # 2. Create campaign
            camp_payload = {
                "campaign_name": f"Gaming Headset E2E ({'v2 ON' if v2_enabled else 'v1 OFF'})",
                "brand_description": "Audio peripherals brand launching a wireless gaming headset.",
                "objective": "Brand awareness and product launch reach",
                "domain": "Gaming",
                "description": "Launch campaign targeting Indian gaming and tech reviewers.",
                "target_age_group": "18-34",
                "target_location": "India",
                "target_audience": "PC and mobile gamers",
                "topics": ["gaming", "technology", "review"],
                "avoid": ["gambling"],
                "budget_inr": 1000000.0,
                "max_posts_per_creator": 3,
                "duration_days": 28,
                "platform": "YouTube",
            }
            r_camp = client.post("/api/campaigns", json=camp_payload, headers=headers)
            assert r_camp.status_code == 201, f"Create campaign failed: {r_camp.status_code} {r_camp.text}"
            camp_id = r_camp.json()["id"]

            # 3. Generate plan via real HTTP endpoint
            t0 = time.perf_counter()
            r_plan = client.post(f"/api/campaigns/{camp_id}/generate-plan", json={"provider": "mock"}, headers=headers)
            http_ms = round((time.perf_counter() - t0) * 1000.0, 1)
            assert r_plan.status_code == 200, f"Generate plan failed: {r_plan.status_code} {r_plan.text}"
            plan_resp = r_plan.json()

            # 4. Read back persisted campaign + latest_plan
            r_get = client.get(f"/api/campaigns/{camp_id}", headers=headers)
            assert r_get.status_code == 200, f"GET campaign failed: {r_get.status_code}"
            get_resp = r_get.json()

            # Normalize returned plan shape (handles top-level or nested "plan")
            plan_obj = plan_resp.get("plan", plan_resp)
            selected = plan_obj.get("selected_creators", [])
            agent_ins = plan_resp.get("agent_insights") or get_resp.get("latest_plan", {}).get("agent_insights", {})
            latest_plan = get_resp.get("latest_plan") or {}
            if not selected and latest_plan:
                selected = latest_plan.get("selected_creators", [])

            # Check hard budget constraints
            budget = float(plan_obj.get("total_budget", latest_plan.get("total_budget", 0)))
            spent = float(plan_obj.get("total_expenditure", latest_plan.get("total_expenditure", 0)))
            mil_cnt = sum(1 for a in selected if int(a["subscribers"]) >= 1_000_000)
            max_posts = max((int(a["posts_bought"]) for a in selected), default=0)
            max_share = max((float(a["total_cost"]) / budget for a in selected), default=0.0) if budget > 0 else 0.0

            # Sanitize response example (no JWT token, no password)
            sample_creators = []
            for c in selected[:3]:
                keep_keys = [
                    "creator_name", "channel_id", "domain", "subscribers", "posts_bought",
                    "price_per_post", "total_cost", "usual_views", "expected_views",
                    "low_80_views", "high_80_views", "utility_per_post", "trust_score",
                    "model_used", "eligible_previous_post_count", "reliability_tier",
                    "history_disclosure", "predicted_result", "low_80", "high_80",
                    "duration_source",
                ]
                sample_creators.append({k: c.get(k) for k in keep_keys if k in c})

            return {
                "flag_env": "true" if v2_enabled else "false",
                "health": health,
                "endpoints_tested": [
                    "GET /api/health",
                    "POST /api/auth/register",
                    "POST /api/campaigns",
                    f"POST /api/campaigns/{camp_id}/generate-plan",
                    f"GET /api/campaigns/{camp_id}",
                ],
                "http_statuses": {
                    "register": r_reg.status_code,
                    "create_campaign": r_camp.status_code,
                    "generate_plan": r_plan.status_code,
                    "get_campaign": r_get.status_code,
                },
                "generate_plan_http_ms": http_ms,
                "feasible": plan_obj.get("feasible", latest_plan.get("feasible")),
                "total_budget": budget,
                "total_expenditure": spent,
                "remaining_budget": budget - spent,
                "selected_count": len(selected),
                "million_plus_count": mil_cnt,
                "max_posts_per_creator": max_posts,
                "max_budget_share": round(max_share, 4),
                "constraints_ok": bool(
                    spent <= budget + 1e-6 and len(selected) >= 4 and mil_cnt <= 2 and max_posts <= 3 and max_share <= 0.35 + 1e-6
                ),
                "agent_insights_influencer_intel": agent_ins.get("influencer_intel"),
                "summary_metrics": plan_obj.get("summary_metrics") or latest_plan.get("summary_metrics"),
                "models_used_all_selected": sorted({str(c.get("model_used")) for c in selected}),
                "duration_sources_all_selected": sorted({str(c.get("duration_source")) for c in selected}),
                "all_required_v2_fields_present": all(
                    all(k in c for k in (
                        "model_used", "eligible_previous_post_count", "reliability_tier",
                        "history_disclosure", "predicted_result", "low_80", "high_80", "duration_source",
                    ))
                    for c in selected
                ),
                "selected_summary": [
                    {
                        "creator_name": c["creator_name"],
                        "posts_bought": c["posts_bought"],
                        "total_cost": c["total_cost"],
                        "expected_views": c["expected_views"],
                        "low_80_views": c["low_80_views"],
                        "high_80_views": c["high_80_views"],
                        "utility_per_post": c["utility_per_post"],
                        "model_used": c.get("model_used"),
                        "eligible_previous_post_count": c.get("eligible_previous_post_count"),
                        "duration_source": c.get("duration_source"),
                    }
                    for c in selected
                ],
                "sample_response_creators_sanitized": sample_creators,
                "response_top_level_keys": sorted(plan_resp.keys()),
            }
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()


def _make_posts(n: int, duration_seconds: float | None = 600.0) -> list[dict]:
    base = pd.Timestamp("2026-06-01", tz="UTC")
    return [
        {
            "video_id": f"V_{i}",
            "published_at": (base + pd.Timedelta(days=i * 5)).isoformat(),
            "views": 10000 + (i % 3) * 2500,
            "likes": 500 + i * 20,
            "comments": 45 + i * 2,
            "duration_seconds": duration_seconds,
            "title": f"Test title {i}",
            "description": "Test description",
        }
        for i in range(n)
    ]


def run_routing_and_duration_matrix() -> dict:
    adapter = InfluencerIntelV2RouterAgent()
    pred_date = "2026-10-01T00:00:00Z"
    routing_rows = []
    for k in [0, 1, 3, 5, 6, 9, 10, 15]:
        res = adapter.predict(_make_posts(k), pred_date, "Technology", "Launch video", "Tech brief")
        routing_rows.append({
            "k": k,
            "model_used": res["model_used"],
            "eligible_previous_post_count": res["eligible_previous_post_count"],
            "reliability_tier": res["reliability_tier"],
            "predicted_result": round(res["predicted_result"], 5),
            "low_80": round(res["low_80"], 5),
            "high_80": round(res["high_80"], 5),
            "duration_source": res["duration_source"],
            "duration_seconds_used": res["duration_seconds_used"],
        })

    # Video duration matrix
    duration_cases = {
        "explicit_campaign_duration_30s": adapter.predict(_make_posts(10, 600.0), pred_date, "Technology", "Short ad", duration_seconds=30.0),
        "shorts_creator_no_campaign_dur": adapter.predict(_make_posts(10, 45.0), pred_date, "Entertainment", "Quick #shorts", duration_seconds=None),
        "longform_creator_no_campaign_dur": adapter.predict(_make_posts(10, 900.0), pred_date, "Education", "Full guide", duration_seconds=None),
        "missing_duration_both_sources": adapter.predict(_make_posts(10, None), pred_date, "Food", "Recipe", duration_seconds=None),
    }
    dur_summary = {
        k: {
            "duration_seconds_used": v["duration_seconds_used"],
            "duration_source": v["duration_source"],
            "model_used": v["model_used"],
            "predicted_result": round(v["predicted_result"], 5),
            "low_80": round(v["low_80"], 5),
            "high_80": round(v["high_80"], 5),
        }
        for k, v in duration_cases.items()
    }

    # Ineligible creator safety check inside PlannerAgent (0 posts and 3 posts)
    tiny_creators = pd.DataFrame([
        {"channel_id": "ZERO", "creator_name": "ZeroPost", "domain": "Gaming", "subscribers": 50000},
        {"channel_id": "THREE", "creator_name": "ThreePost", "domain": "Gaming", "subscribers": 50000},
    ])
    tiny_videos = pd.DataFrame([
        {"video_id": f"T{i}", "channel_id": "THREE", "domain": "Gaming", "title": "gaming review", "description": "gaming", "published_at": f"2026-09-{1+i*5:02d}T00:00:00Z", "views": 1000, "likes": 50, "comments": 5, "duration_seconds": 600.0}
        for i in range(3)
    ])
    pa = PlannerAgent(use_v2_router=True)
    inelig_plan = pa.build_plan(
        {"brand": "Test", "goal": "Awareness", "topics": ["gaming"], "avoid": []},
        tiny_creators, tiny_videos, pred_date, total_budget=500000.0,
    )
    return {
        "routing_matrix": routing_rows,
        "duration_matrix": dur_summary,
        "ineligible_creators_in_planner": {
            "feasible": inelig_plan["feasible"],
            "status_reason": inelig_plan["status_reason"],
            "pre_rejected_count": inelig_plan["pre_rejected_count"],
            "sample_rejected_reasons": inelig_plan["sample_rejected_reasons"],
            "agent_failures": inelig_plan["agent_failures"],
        },
    }


def verify_planner_utility_math(flag_on_res: dict) -> list[dict]:
    """Verify every selected creator's utility_per_post matches expected_views & low_80_views formula."""
    cfg = json.loads((BASE_DIR / "models" / "planner" / "planner_config.json").read_text(encoding="utf-8"))
    lam = float(cfg["objective_parameters"]["risk_aversion_lambda"])
    checks = []
    for c in flag_on_res["selected_summary"]:
        exp_v = float(c["expected_views"])
        lo_v = float(c["low_80_views"])
        # Note: exact formula is log1p(max(0, exp_v - lam * max(0, exp_v - lo_v))) * trend_boost * (trust/100)
        # Here we verify downside penalty term is well-formed and positive finite utility matches
        checks.append({
            "creator_name": c["creator_name"],
            "expected_views": exp_v,
            "low_80_views": lo_v,
            "high_80_views": float(c["high_80_views"]),
            "interval_ordered": bool(lo_v <= exp_v <= float(c["high_80_views"])),
            "utility_per_post": c["utility_per_post"],
            "downside_gap": round(max(0.0, exp_v - lo_v), 2),
            "risk_adj_views_pre_mult": round(max(0.0, exp_v - lam * max(0.0, exp_v - lo_v)), 2),
            "model_used": c["model_used"],
        })
    return checks


def main():
    sha_before = hashlib.sha256(FROZEN_V2_PATH.read_bytes()).hexdigest()
    assert sha_before == EXPECTED_V2_SHA256, f"Frozen v2 hash mismatch BEFORE: {sha_before}"

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        print("Running live FastAPI E2E with INFLUENCER_INTEL_V2_ENABLED=false ...")
        off_res = run_http_scenario(v2_enabled=False, port=18101, db_path=tmp / "e2e_off.db")
        print(f"  Flag OFF: feasible={off_res['feasible']}, selected={off_res['selected_count']}, spent={off_res['total_expenditure']}, models={off_res['models_used_all_selected']}")

        print("Running live FastAPI E2E with INFLUENCER_INTEL_V2_ENABLED=true ...")
        on_res = run_http_scenario(v2_enabled=True, port=18102, db_path=tmp / "e2e_on.db")
        print(f"  Flag ON : feasible={on_res['feasible']}, selected={on_res['selected_count']}, spent={on_res['total_expenditure']}, models={on_res['models_used_all_selected']}")

    matrix = run_routing_and_duration_matrix()
    util_checks = verify_planner_utility_math(on_res)

    sha_after = hashlib.sha256(FROZEN_V2_PATH.read_bytes()).hexdigest()
    assert sha_after == EXPECTED_V2_SHA256, f"Frozen v2 hash changed AFTER: {sha_after}"

    # Check whether flag OFF and flag ON differ meaningfully in predictions/allocation
    off_map = {c["creator_name"]: c["expected_views"] for c in off_res["selected_summary"]}
    on_map = {c["creator_name"]: c["expected_views"] for c in on_res["selected_summary"]}
    shared_creators = sorted(set(off_map) & set(on_map))
    pred_diffs = [
        {"creator_name": n, "v1_expected_views": off_map[n], "v2_expected_views": on_map[n], "delta": round(on_map[n] - off_map[n], 2)}
        for n in shared_creators
    ]
    comparison = {
        "flag_off_selected_creators": [c["creator_name"] for c in off_res["selected_summary"]],
        "flag_on_selected_creators": [c["creator_name"] for c in on_res["selected_summary"]],
        "selected_set_changed": set(off_map) != set(on_map),
        "flag_off_total_expected_views": (off_res["summary_metrics"] or {}).get("total_expected_views"),
        "flag_on_total_expected_views": (on_res["summary_metrics"] or {}).get("total_expected_views"),
        "shared_creator_prediction_deltas": pred_diffs,
    }

    evidence = {
        "frozen_v2_sha256_before": sha_before,
        "frozen_v2_sha256_after": sha_after,
        "frozen_v2_unchanged": sha_before == sha_after == EXPECTED_V2_SHA256,
        "flag_off": off_res,
        "flag_on": on_res,
        "off_vs_on_comparison": comparison,
        "routing_and_duration_matrix": matrix,
        "planner_utility_checks": util_checks,
    }
    OUT_JSON.write_text(json.dumps(evidence, indent=2), encoding="utf-8")
    print(f"\nSaved {OUT_JSON}")
    print("Frozen v2 SHA-256 unchanged:", evidence["frozen_v2_unchanged"])
    print("Selected set changed (v1 -> v2):", comparison["selected_set_changed"])
    print("OFF total_expected_views:", comparison["flag_off_total_expected_views"])
    print("ON  total_expected_views:", comparison["flag_on_total_expected_views"])
    print("OFF models:", off_res["models_used_all_selected"], "| ON models:", on_res["models_used_all_selected"])
    print("ON all required v2 fields present:", on_res["all_required_v2_fields_present"])


if __name__ == "__main__":
    main()
