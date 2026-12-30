# Influencer Intel v2 — Integration Test Report

**Date:** 2026-12-29  
**Commands executed:**
- `python -m pytest scripts/influencer_intel_cold_start/test_v2_integration.py scripts/influencer_intel_v2/test_v2_safety.py -v`
- `python scripts/planner/test_planner_agent.py`
- `python -c "import backend.config, backend.services.ai_service; print(...)"`

## 1. Results Summary
- **Pytest total:** **`21 passed, 0 failed`** (`32.77s`, 4 harmless pandas deprecation warnings from existing `campaign_auditor` code).
- **Existing Planner regression:** **PASS** (`Full plan feasible: True | Selected: 8 | Spent: 984000.0 | Constraint errors: [] | Infeasible test: True | Invalid inputs rejected: True`).
- **Backend import check:** **PASS** (`INFLUENCER_INTEL_V2_ENABLED = False`).

## 2. All 15 Required Scenarios

| # | Test Name | Verification Focus | Result |
|---:|---|---|---|
| 1 | `test_01_zero_history_creator` | `k = 0` → `baseline_zero_history`, `predicted_result = 0.0`, `expected_views = None`, valid PI | **PASS** |
| 2 | `test_02_one_historical_post` | `k = 1` → `F3_compact_ridge_EB_PI` (`high_uncertainty_cold_start`), valid PI | **PASS** |
| 3 | `test_03_three_historical_posts` | `k = 3` → `F3_compact_ridge_EB_PI` (`high_uncertainty_cold_start`), valid PI | **PASS** |
| 4 | `test_04_five_historical_posts` | `k = 5` → `F3_compact_ridge_EB_PI` (`high_uncertainty_cold_start`), valid PI | **PASS** |
| 5 | `test_05_six_historical_posts` | `k = 6` → `F2_v2_shrunk_0p5_EB_PI` (`moderate_cold_start`), valid PI | **PASS** |
| 6 | `test_06_nine_historical_posts` | `k = 9` → `F2_v2_shrunk_0p5_EB_PI` (`moderate_cold_start`), valid PI | **PASS** |
| 7 | `test_07_ten_historical_posts` | `k = 10` → `frozen_v2_full_history` (`full_history`), valid views & PI | **PASS** |
| 8 | `test_08_shorts_creator_duration_handling` | 45s Shorts history → resolves `45.0s` (`creator_historical_median`); explicit `30.0s` campaign duration wins (`campaign_requested`) | **PASS** |
| 9 | `test_09_long_form_creator_duration_handling` | 900s long-form history → resolves `900.0s` (`creator_historical_median`), no silent `300.0s` | **PASS** |
| 10 | `test_10_missing_historical_data` | Missing `likes`, `comments`, `description`, `duration_seconds` → handled safely (`duration_source = unavailable`, valid `F3` PI) | **PASS** |
| 11 | `test_11_missing_campaign_duration_priority` | `resolve_target_duration` returns median duration when history present, `NaN`/`unavailable` when absent | **PASS** |
| 12 | `test_12_invalid_future_and_duplicate_posts_excluded` | Duplicate, future, `<7d` immature, missing-views, negative-views, and bad-date rows all excluded (`excluded_ineligible_posts_count == 6`, `k == 3`) | **PASS** |
| 13 | `test_13_feature_flag_default_off` | `INFLUENCER_INTEL_V2_ENABLED is False`; `PlannerAgent(use_v2_router=False)` uses v1 `InfluencerIntelAgent` | **PASS** |
| 14 | `test_14_feature_flag_on_routes_through_v2_adapter` | `PlannerAgent(use_v2_router=True)` + `PlannerToolkit` runs full MILP plan, uses `frozen_v2_full_history`, exposes `route_counts`, `history_disclosure`, `duration_source = campaign_requested` | **PASS** |
| 15 | `test_15_frozen_v2_hash_and_forbidden_features_intact` | SHA-256 matches `7bb86f3bc146dd4e9c7438b2635ed387c8d3f4484004461b00dc0e798dc29625`; `0` forbidden features in `F3` or `v2` | **PASS** |

*Plus all `6/6` existing safety tests in `scripts/influencer_intel_v2/test_v2_safety.py` passed.*

## 3. Defect Caught & Fixed During Testing
The initial run failed tests `05–09` and `14` with `KeyError: "['publication_hour'] not in index"` because `v2_router_adapter.py` omitted `"publication_hour": float(pred_dt.hour)` when constructing the feature dict passed to `F2`/`frozen_v2`. Adding that single line fixed all 6 failures cleanly on re-run (`21/21` passing).

## 4. What Unit/Integration Tests Do NOT Prove
Passing these 21 tests verifies code correctness, routing contracts, feature hygiene, and Planner compatibility—it does **not** prove live FastAPI HTTP end-to-end behavior under `INFLUENCER_INTEL_V2_ENABLED=true`, frontend rendering of reliability disclosures, or 95% statistical significance on `final_test`.
