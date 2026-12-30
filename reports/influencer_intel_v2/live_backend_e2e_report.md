# Live FastAPI Backend End-to-End Validation Report

**Date:** 2026-12-29  
**Mode:** Controlled read-only validation against isolated temporary SQLite databases with real `uvicorn` HTTP servers (`LLM_PROVIDER=mock`, no Gemini quota spent, no edits to backend, frontend, v1, frozen v2, Trend Scout, Campaign Auditor, or `.env`).  
**Frozen v2 SHA-256:** `7bb86f3bc146dd4e9c7438b2635ed387c8d3f4484004461b00dc0e798dc29625` (**verified unchanged** before & after).  
**Evidence JSON:** [`live_backend_e2e_evidence.json`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/reports/influencer_intel_v2/live_backend_e2e_evidence.json)  
**Harness script:** [`run_live_backend_e2e.py`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/scripts/influencer_intel_cold_start/run_live_backend_e2e.py)

## 1. Request Flow Traced End-to-End
`HTTP POST /api/campaigns/{id}/generate-plan` → `backend/routers/campaigns_router.py` → `backend/services/ai_service.py` → `PlannerToolkit.generate_campaign_plan` → `PlannerAgent.build_plan` → `InfluencerIntelV2RouterAgent.predict` *(when flag ON)* or `InfluencerIntelAgent.predict` *(when flag OFF)* → `InfluencerIntelRouter.predict_one` → MILP `solve_budget_allocation` → SQLite persistence → JSON response.

## 2. Actual HTTP Endpoints Tested (Both Flag OFF and Flag ON)

| Endpoint | Flag OFF Status | Flag ON Status |
|---|---|---|
| `GET /api/health` | `200 OK` | `200 OK` |
| `POST /api/auth/register` | `201 Created` | `201 Created` |
| `POST /api/campaigns` | `201 Created` | `201 Created` |
| `POST /api/campaigns/1/generate-plan` (`{"provider": "mock"}`) | `200 OK` (`13,793.7 ms` cold start) | `200 OK` (`24,012.5 ms` cold start) |
| `GET /api/campaigns/1` | `200 OK` | `200 OK` |

### Sanitized Request Example (`POST /api/campaigns`, Bearer token redacted)
```json
{
  "campaign_name": "Gaming Headset E2E (v2 ON)",
  "objective": "Brand awareness and product launch reach",
  "domain": "Gaming",
  "target_age_group": "18-34",
  "target_location": "India",
  "topics": ["gaming", "technology", "review"],
  "avoid": ["gambling"],
  "budget_inr": 1000000.0,
  "max_posts_per_creator": 3,
  "duration_days": 28,
  "platform": "YouTube"
}
```

### Sanitized Response Sample (Flag ON — `selected_creators[0]`, secrets removed)
```json
{
  "creator_name": "Techno Gamerz",
  "channel_id": "UCX8pnu3DYUnx8qy8V_c6oHg",
  "domain": "Gaming",
  "subscribers": 54400000,
  "posts_bought": 1,
  "price_per_post": 300000,
  "total_cost": 300000,
  "usual_views": 9440241.0,
  "expected_views": 10654214.15,
  "low_80_views": 4249601.78,
  "high_80_views": 26954285.85,
  "utility_per_post": 13.706454,
  "trust_score": 97.15,
  "model_used": "frozen_v2_full_history",
  "eligible_previous_post_count": 17,
  "reliability_tier": "full_history",
  "history_disclosure": "17 eligible earlier posts (>=7 days prior); using frozen Influencer Intel v2 full-history model.",
  "predicted_result": 0.12097,
  "low_80": -0.79816,
  "high_80": 1.04916,
  "duration_source": "campaign_requested"
}
```
Response top-level keys preserved identically in both modes: `["campaign", "integrity", "plan"]`.

## 3. API Field Verification (Flag ON)
All 8 selected creators returned **every** required field: `model_used`, `eligible_previous_post_count`, `reliability_tier`, `history_disclosure`, `predicted_result`, `low_80`, `high_80`, `duration_source` (**PASS**).

## 4. Defect & Limitations Discovered During Live E2E
1. **`duration_source` mislabeling bug (FOUND LIVE — NOT YET PATCHED):**
   - `POST /api/campaigns` did **not** send `target_duration_seconds`, yet Flag ON reported `"duration_source": "campaign_requested"` for all 8 creators!
   - **Root cause:** `planner_agent.py` called `resolve_target_duration(req_dur, dur_elig)` first (getting the creator's true historical median duration — **so the numeric duration value was correct, NOT `300.0`s**), then passed that resolved float into `self.intel_agent.predict(..., duration_seconds=dur_arg)`. Inside `v2_router_adapter.py`, any non-`None` `duration_seconds` is labeled `"campaign_requested"`.
   - **Minimum fix (for next approved edit):** Pass `duration_seconds=req_dur` directly to `v2_router_adapter` when `use_v2_router=True` so the adapter resolves `creator_historical_median` itself and emits the accurate `duration_source` label.
2. **`CampaignCreateRequest` lacks an optional `target_duration_seconds` field:** Currently, callers via HTTP `POST /api/campaigns` cannot specify a target Shorts/long-form duration (only `PlannerToolkit` / `PlannerAgent` callers can).
3. **Cold-start first-request latency:** First `generate-plan` took `13.8s` (OFF) / `24.0s` (ON) due to lazy loading + per-creator pandas slicing.
4. **Still NOT ready for default-ON production rollout:** Frontend does not yet display `reliability_tier` / `history_disclosure` / `route_counts`; `final_test` 95% creator-cluster bootstrap CIs include zero; Gemini 200-post LLM baseline remains at `23 / 200`.
