# Proposed Tiered Router — Verification Report (`k = 0, 1, 2, 3, 5, 7, 9, 10`)

**Date:** 2026-12-29  
**Mode:** Read-only verification (no modifications to v1, frozen v2, existing `cold_start_router.py`, backend code, or locked `final_test` evaluations).  
**Test script:** [`verify_router_f2_vs_f3.py`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/scripts/influencer_intel_cold_start/verify_router_f2_vs_f3.py)  
**Raw output:** [`router_test_results.csv`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/reports/influencer_intel_v2/router_test_results.csv)

## 1. Per-`k` Functional Verification (Single Tuning Record)

| `k` | Selected Route | Feature Cols | `predicted_target` | `low_80` | `high_80` | `width_80` | Scale | `low < pred < high` |
|---:|---|---:|---:|---:|---:|---:|---:|---|
| 0 | `baseline_zero_history` | 0 | 0.00000 | -1.39544 | 1.25924 | 2.6547 | 1.2050 | **PASS** |
| 1 | `F3_compact_ridge_EB_PI` | 18 | -0.05838 | -1.42471 | 1.32171 | 2.7464 | 1.2050 | **PASS** |
| 2 | `F3_compact_ridge_EB_PI` | 18 | -0.05838 | -1.35420 | 1.25050 | 2.6047 | 1.1428 | **PASS** |
| 3 | `F3_compact_ridge_EB_PI` | 18 | -0.05838 | -1.29491 | 1.19061 | 2.4855 | 1.0905 | **PASS** |
| 5 | `F3_compact_ridge_EB_PI` | 18 | -0.05838 | -1.20021 | 1.09495 | 2.2952 | 1.0070 | **PASS** |
| 7 | `F2_v2_shrunk_0p5_EB_PI` | 44 | 0.13896 | -0.98460 | 1.18674 | 2.1713 | 0.9428 | **PASS** |
| 9 | `F2_v2_shrunk_0p5_EB_PI` | 44 | 0.13896 | -0.92364 | 1.12989 | 2.0535 | 0.8917 | **PASS** |
| 10 | `frozen_v2_full_history` | 44 | 0.27791 | -0.62189 | 1.18657 | 1.8085 | 0.5887 | **PASS** |

*Notice the smooth monotonic contraction of uncertainty scale (`1.2050 → 1.1428 → 1.0905 → 1.0070 → 0.9428 → 0.8917 → 0.5887`) and interval width (`2.7464 → 1.8085`) as eligible historical post count grows from `1` to `10`.*

## 2. Safety & Integrity Checks

| Verification Check | Result | Evidence |
|---|---|---|
| Correct model selection at `k = 0, 1, 2, 3, 5, 7, 9, 10` | **PASS** | `0 → baseline`, `1–5 → F3`, `6–9 → F2`, `>=10 → frozen v2`. |
| Feature column count matches trained models | **PASS** | `F3`: 18 cols (`17` numeric + `domain`); `F2` / `v2`: 44 cols (`43` numeric + `domain`). |
| Zero forbidden features (`subscribers`, `views`, `likes`, `comments`, `target`, `usual_views`, `video_age_days`, etc.) | **PASS** | Checked programmatically via `assert_no_forbidden_features(...)`. |
| Zero evaluation-only `h3_*` features leaked into training routes | **PASS** | Confirmed `0` columns starting with `h3_`. |
| Zero future information / `final_test` used | **PASS** | Verification ran strictly on a `training_creator` + `tuning` row; `build_v2_dataset.py` enforces `published_dt <= pred_dt - 7d`. |
| Frozen v2 model untouched (SHA-256 identical before & after) | **PASS** | `7bb86f3bc146dd4e9c7438b2635ed387c8d3f4484004461b00dc0e798dc29625`. |
| Invalid `k < 0` input rejected | **PASS** | Raised `ValueError("k must be >= 0")`. |
| Prediction intervals finite and strictly ordered (`low_80 < predicted_target < high_80`) | **PASS** | `8/8` tested `k` values valid. |

## 3. Discrepancy Note (Action Needed When Approved for Integration)
The existing [`cold_start_router.py`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/scripts/influencer_intel_cold_start/cold_start_router.py) still routes all `1 <= k < 10` to `F2_v2_shrunk_0p5_EB_PI` because it was generated prior to this tiered verification. It was **not** edited during this read-only verification step. Upon approval, update `predict_one(...)` to use the verified `F3 (1–5) / F2 (6–9) / frozen_v2 (>= 10)` policy.
