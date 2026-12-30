# FastAPI Backend Integration Readiness Report — Tiered Influencer Intel Router

**Date:** 2026-12-29  
**Mode:** Read-only architecture inspection (no backend, planner, frontend, or unrelated agent code was modified).

## 1. Current Call Chain (Verified in Source)

1. [`backend/services/ai_service.py`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/backend/services/ai_service.py#L232) → `toolkit.generate_campaign_plan(brief, prediction_date=DEFAULT_PREDICTION_DATE)`
2. [`scripts/planner/planner_agent.py`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/scripts/planner/planner_agent.py#L33) → instantiates `self.intel_agent = InfluencerIntelAgent()` (currently v1)
3. [`scripts/planner/planner_agent.py`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/scripts/planner/planner_agent.py#L118-L135):
   - Computes `lag_posts = c_hist[c_hist["published_dt"] <= pred_dt - pd.Timedelta(days=7)].tail(10)`
   - Calls `self.intel_agent.predict(creator_history=hist_records, prediction_date=..., domain=dom, title=sample_title, description=brief.get("goal", ""), duration_seconds=300.0)`
   - Extracts `expected_views`, `low_80_views`, `high_80_views`, `predicted_target`
4. `planner_agent.py:218–244` builds the candidate dict returned through `PlannerToolkit` → `ai_service.py` → `backend/routers/campaigns_router.py`.

## 2. Minimal, Safe Integration Architecture

Do **not** modify frozen v2, v1, Trend Scout, Campaign Auditor, or the frontend. Instead:
1. Update `cold_start_router.py` with the verified tiered policy (`0 → baseline`, `1–5 → F3`, `6–9 → F2`, `>= 10 → frozen v2`).
2. Add a thin adapter (e.g., `InfluencerIntelV2RouterAgent`) behind a configuration flag (`INFLUENCER_INTEL_VERSION=v2_router`, defaulting to v1 until smoke-tested) exposing the exact `predict(creator_history, prediction_date, domain, title, description, duration_seconds)` interface expected by `planner_agent.py:124`.
3. Inside the adapter:
   - Strictly filter `eligible = history[published_dt <= pred_dt - 7d]` and count **`k = len(eligible)`** **before** selecting a model.
   - Compute features from `eligible.tail(min(k, 10))` using `build_v2_dataset.compute_hist_features` and `compute_text_features` (strictly zero forbidden features, zero future rows).
   - Convert relative log-ratio predictions `[pred, low_80, high_80]` back to views using `usual_views = median(views of latest min(k, 10) eligible posts)`:
     - `views_hat = max(0.0, exp(x) * (usual_views + 1.0) - 1.0)`
   - Return all existing fields (`expected_views`, `low_80_views`, `high_80_views`, `predicted_target`) **plus** transparency metadata:
     - `model_used`: exact identifier (`frozen_v2_full_history` | `F2_v2_shrunk_0p5_EB_PI` | `F3_compact_ridge_EB_PI` | `baseline_zero_history`)
     - `eligible_previous_post_count`: integer `k`
     - `reliability_tier`: `"full_history"` (`k >= 10`) | `"moderate_cold_start"` (`6 <= k <= 9`) | `"high_uncertainty_cold_start"` (`1 <= k <= 5`) | `"no_history_baseline"` (`k == 0`)
     - `history_disclosure`: concise user-facing string explaining how many eligible earlier posts were available and why intervals are wider for cold-start creators.
4. Propagate those 4 metadata fields into `candidates` (`planner_agent.py:218–244`) and aggregate a route breakdown (`route_counts`) inside `agent_insights["influencer_intel"]` (`ai_service.py:276–283`) so the API response never presents cold-start fallback estimates as equally reliable as full-history predictions.

## 3. Critical Pre-Integration Gotcha Found in `planner_agent.py`
- **Hard-coded `duration_seconds=300.0` at [`planner_agent.py:130`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/scripts/planner/planner_agent.py#L130):**
  - Because v2's strongest predictive gains come from **Shorts-vs-long-form format alignment** (`is_short_le_60s`, `hist_log_dur_ratio`, `hist_fmt_switch_to_short60/long60`), passing a hard-coded `300.0` seconds for every creator would **falsely trigger `fmt_switch_to_long60`** on Shorts creators!
  - **Required fix before enabling v2 in production:** Pass the campaign's requested video format duration if specified; otherwise default to the creator's own causal **`hist_median_duration_seconds`** (computed strictly from `eligible` earlier posts).

## 4. Readiness Checklist (No Code Integrated Yet)
- [x] `F2` vs `F3` discrepancy investigated and resolved on `tuning` only (`F3` for `1–5`, `F2` for `6–9`, `frozen v2` for `>= 10`).
- [x] Tiered router verified across `k ∈ {0, 1, 2, 3, 5, 7, 9, 10}` with `0` forbidden features and unchanged frozen v2 SHA-256.
- [x] Exact FastAPI → `PlannerToolkit` → `PlannerAgent` call chain mapped.
- [x] `duration_seconds=300.0` format-switch gotcha identified prior to integration.
- [ ] Awaiting explicit user approval before modifying `cold_start_router.py`, `planner_agent.py`, or `backend/services/ai_service.py`.
- [ ] Reminder: Locked `final_test` results remain unchanged; 200-post Gemini LLM baseline remains at `23 / 200` (blocked by Free Tier daily quota `HTTP 429`).
