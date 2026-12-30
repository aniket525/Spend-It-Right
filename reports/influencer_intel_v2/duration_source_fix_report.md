# Duration Source Mislabeling Fix Report — `scripts/planner/planner_agent.py`

**Date:** 2026-12-29  
**Scope:** Minimal 1-line fix in `scripts/planner/planner_agent.py` + 3 new regression tests in `scripts/influencer_intel_cold_start/test_v2_integration.py`. No frozen v1/v2 artifacts, Trend Scout, Campaign Auditor, frontend files, `.env`, or prediction/budget-allocation algorithms were modified.

## 1. Root Cause
During live FastAPI E2E validation (`INFLUENCER_INTEL_V2_ENABLED=true`), `POST /api/campaigns` did not provide `target_duration_seconds`. `planner_agent.py` pre-resolved `req_dur` (`None`) into the creator's causal historical median float (`dur_arg`) **before** calling `self.intel_agent.predict(..., duration_seconds=dur_arg)`. Inside `InfluencerIntelV2RouterAgent.predict`, any non-`None` `duration_seconds` parameter is labeled `"campaign_requested"`, causing all 8 selected creators to report `"duration_source": "campaign_requested"` even though the numeric duration used was correctly `creator_historical_median`.

## 2. Exact Code Change
File: [`scripts/planner/planner_agent.py`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/scripts/planner/planner_agent.py#L140-L152)

```diff
-                    intel_res = self.intel_agent.predict(
+                    # Pass unresolved req_dur to v2 adapter so it emits accurate duration_source
+                    intel_res = self.intel_agent.predict(
                         creator_history=hist_records,
                         prediction_date=pred_dt.isoformat(),
                         domain=dom,
                         title=sample_title,
                         description=brief.get("goal", ""),
-                        duration_seconds=dur_arg,
+                        duration_seconds=req_dur if self.use_v2_router else dur_arg,
                     )
```

- When `use_v2_router=True`: original unresolved `req_dur` flows directly into `v2_router_adapter.predict(...)`, allowing its existing 3-tier causal `resolve_target_duration` logic to compute both the numeric duration and the accurate `duration_source`.
- When `use_v2_router=False`: existing v1 pathway receives `dur_arg` identically.
- Zero hardcoded `300.0`s fallback introduced.

## 3. Before / After Behaviour

| Scenario | Before Fix | After Fix |
|---|---|---|
| Live `POST /api/campaigns/{id}/generate-plan` (Flag ON, no `target_duration_seconds`) | `["campaign_requested"]` *(incorrect label)* | **`["creator_historical_median"]`** *(exact!)* |
| Live `POST /api/campaigns/{id}/generate-plan` (Flag OFF, no `target_duration_seconds`) | `["creator_historical_median"]` | `["creator_historical_median"]` *(unchanged)* |
| Explicit `target_duration_seconds = 30.0` (Flag ON) | `"campaign_requested"` (`30.0s`) | `"campaign_requested"` (`30.0s`) |
| Synthetic Shorts (`45.0s`), no campaign duration (Flag ON) | `"campaign_requested"` (`45.0s`) | **`"creator_historical_median"`** (`45.0s`) |
| Synthetic Long-form (`900.0s` / `720.0s`), no campaign duration (Flag ON) | `"campaign_requested"` (`900.0s` / `720.0s`) | **`"creator_historical_median"`** (`900.0s` / `720.0s`) |
| Missing campaign & historical duration (Flag ON) | `"unavailable"` (`None`) | **`"unavailable"`** (`None`) |
| Flag ON `total_expected_views` / `spent` / `selected` | `23,047,570.52` / `₹984,000.0` / `8` | `23,047,570.52` / `₹984,000.0` / `8` *(identical — zero prediction drift!)* |
| Flag OFF `total_expected_views` / `spent` / `selected` | `26,631,590.75` / `₹984,000.0` / `8` | `26,631,590.75` / `₹984,000.0` / `8` *(identical!)* |

## 4. Test & Verification Results
- **Regression tests added** in [`test_v2_integration.py`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/scripts/influencer_intel_cold_start/test_v2_integration.py):
  - `test_16_planner_flag_on_missing_duration_labels_correctly` — **PASS**
  - `test_17_planner_flag_on_synthetic_shorts_longform_and_unavailable` — **PASS** *(Shorts `45s`, Long-form `900s`/`720s`, Missing `None`, plus explicit `30s` override)*
  - `test_18_planner_flag_off_preserves_v1_duration_source` — **PASS**
- **Full pytest (`test_v2_integration.py` + `test_v2_safety.py`):** **`24 passed, 0 failed`** (`93.05s`)
- **Planner regression (`scripts/planner/test_planner_agent.py`):** **PASS** (`Full plan feasible: True | Selected: 8 | Spent: 984000.0 | Constraint errors: [] | Infeasible test: True | Invalid inputs rejected: True`)
- **Live FastAPI E2E (`run_live_backend_e2e.py`):** **PASS** — `LIVE FLAG OFF dur_sources: ['creator_historical_median']`, `LIVE FLAG ON dur_sources: ['creator_historical_median']`, `ON all required v2 fields present: True`.
- **Frozen v2 model SHA-256:** `7bb86f3bc146dd4e9c7438b2635ed387c8d3f4484004461b00dc0e798dc29625` (**verified unchanged**).
- **Default feature flag:** `backend.config.INFLUENCER_INTEL_V2_ENABLED == False` (**remains OFF by default**).

## 5. Stopped Safely
No frontend integration was started. `reports/influencer_intel_v2/live_backend_e2e_evidence.json` and `reports/planner/planner_development_report.md` were refreshed by running the verification scripts.
