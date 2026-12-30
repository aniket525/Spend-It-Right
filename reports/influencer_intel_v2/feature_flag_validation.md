# Feature Flag Validation Report — `INFLUENCER_INTEL_V2_ENABLED`

**Date:** 2026-12-29  
**Default configuration:** `INFLUENCER_INTEL_V2_ENABLED=false` (verified unchanged).  
**Evidence:** [`live_backend_e2e_evidence.json`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/reports/influencer_intel_v2/live_backend_e2e_evidence.json).

## 1. Live HTTP Side-by-Side Comparison (`₹10,00,000` Gaming Campaign)

| Metric | Flag OFF (`INFLUENCER_INTEL_V2_ENABLED=false`) | Flag ON (`INFLUENCER_INTEL_V2_ENABLED=true`) |
|---|---|---|
| `agent_insights.influencer_intel.v2_router_enabled` | **`false`** | **`true`** |
| `models_used_all_selected` | `["influencer_intel_v1"]` | `["frozen_v2_full_history"]` |
| `route_counts` | `{"influencer_intel_v1": 8}` | `{"frozen_v2_full_history": 8}` |
| Feasible | `true` | `true` |
| Selected creators | `8` | `8` |
| Budget / Spent / Remaining | `₹10,00,000` / `₹984,000` / `₹16,000` | `₹10,00,000` / `₹984,000` / `₹16,000` |
| Total Expected Views | `26,631,590.75` | **`23,047,570.52`** (`−3.58M`) |
| Aggregate 80% View Interval | `[8,934,411.90, 150,469,635.05]` | **`[8,306,375.77, 65,300,006.84]`** *(upper bound 2.3× tighter!)* |
| Total Objective Value | `126.6493` | `124.1684` |
| Hard Constraints OK | **PASS** | **PASS** |
| All 8 Required v2 Fields Present | `false` *(expected — v1 omits `low_80`/`high_80` log keys)* | **`true`** |
| Existing Top-Level Response Keys | `["campaign", "integrity", "plan"]` | `["campaign", "integrity", "plan"]` |

**Verdict:** **PASS** — Flag OFF strictly isolates the legacy v1 pathway (`0` v2 router invocations). Flag ON activates `InfluencerIntelV2RouterAgent` + `cold_start_router.py`, preserves all existing API fields and MILP constraints, and dramatically tightens unrealistic upper 80% view bounds (`150.47M → 65.30M`).

## 2. Routing Matrix Verification (`InfluencerIntelV2RouterAgent` + `cold_start_router.py`)

| `k` (eligible posts) | `model_used` | `reliability_tier` | `predicted_result` | `low_80` | `high_80` | `duration_source` | `duration_seconds_used` |
|---:|---|---|---:|---:|---:|---|---:|
| 0 | `baseline_zero_history` | `no_history_baseline` | 0.00000 | -1.39544 | 1.25924 | `unavailable` | `null` |
| 1 | `F3_compact_ridge_EB_PI` | `high_uncertainty_cold_start` | -0.32879 | -1.63177 | 0.98730 | `creator_historical_median` | 600.0 |
| 3 | `F3_compact_ridge_EB_PI` | `high_uncertainty_cold_start` | -0.32395 | -1.49390 | 0.85779 | `creator_historical_median` | 600.0 |
| 5 | `F3_compact_ridge_EB_PI` | `high_uncertainty_cold_start` | -0.32877 | -1.39862 | 0.75184 | `creator_historical_median` | 600.0 |
| 6 | `F2_v2_shrunk_0p5_EB_PI` | `moderate_cold_start` | -0.01166 | -1.09424 | 0.99791 | `creator_historical_median` | 600.0 |
| 9 | `F2_v2_shrunk_0p5_EB_PI` | `moderate_cold_start` | -0.02675 | -1.00632 | 0.88676 | `creator_historical_median` | 600.0 |
| 10 | `frozen_v2_full_history` | `full_history` | -0.14991 | -0.93177 | 0.63966 | `creator_historical_median` | 600.0 |
| 15 | `frozen_v2_full_history` | `full_history` | -0.06101 | -0.84193 | 0.72760 | `creator_historical_median` | 600.0 |

## 3. Video Duration Handling Matrix (Adapter Level)

| Case | `duration_seconds_used` | `duration_source` | `predicted_result` | `low_80` | `high_80` |
|---|---:|---|---:|---:|---:|
| Explicit campaign duration (`30s` on `600s` creator) | `30.0` | `campaign_requested` | -0.03195 | -0.81381 | 0.75761 |
| Shorts creator (`45s`), no campaign duration | `45.0` | `creator_historical_median` | -0.05774 | -0.83960 | 0.73183 |
| Long-form creator (`900s`), no campaign duration | `900.0` | `creator_historical_median` | -0.20484 | -0.98671 | 0.58472 |
| Missing duration from both sources | `null` | `unavailable` | -0.40012 | -1.18198 | 0.38945 |

*Zero hardcoded `300.0`s default remains. Note the `planner_agent.py` metadata-label bug documented in [`live_backend_e2e_report.md`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/reports/influencer_intel_v2/live_backend_e2e_report.md) when `PlannerAgent` pre-resolves duration before calling `v2_router_adapter`.*
