# Cold-Start Fallback — Tuning Validation Report (`k ∈ {1, 2, 3, 5, 7, 9}`)

**Date:** 2026-12-29  
**Evaluation split:** Strictly **`tuning` (`training_creator`, `n = 453`, `79` creators)** truncated to the latest `k` eligible earlier posts (`<= prediction_date - 7d`). **Zero `final_test` rows were accessed.**  
**Usual-result baseline (`predict = 0`, `training` `q10`/`q90`):** MAE = **`0.85769`**, Coverage = **`78.37%`**, Width = **`2.6547`**.  
**Raw tables:** [`cold_start_tuning_summary.csv`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/reports/influencer_intel_v2/cold_start_tuning_summary.csv), [`cold_start_tuning_comparison.csv`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/reports/influencer_intel_v2/cold_start_tuning_comparison.csv).

## 1. Aggregate Comparison Across `k ∈ {1, 2, 3, 5, 7, 9}`

| Method | Mean MAE | Mean % Imp vs Base | Min Cov | Max Cov | Mean Cov | Mean Width | All `k` in 75%–85%? | `k=3` MAE | `k=3` Cov | `k=3` Width |
|---|---:|---:|---:|---:|---:|---:|---|---:|---:|---:|
| **`F2_v2_shrunk_0p5_EB_PI` (SELECTED)** | **0.83671** | **+2.446%** | **79.03%** | **80.35%** | **79.73%** | 2.6587 | **PASS** | 0.84271 | **79.25%** | 2.6967 |
| `F3_compact_ridge_EB_PI` | 0.83796 | +2.300% | 79.25% | 81.46% | 80.28% | **2.6312** | **PASS** | **0.83971** | **80.79%** | 2.6688 |
| `F7_format_shrunk_k_EB_PI` | 0.83800 | +2.296% | 78.37% | 79.91% | 79.10% | **2.6391** | **PASS** | 0.84252 | **79.47%** | 2.6784 |
| `F4_format_only_ridge_EB_PI` | 0.84070 | +1.981% | 78.81% | 80.35% | 79.73% | **2.6167** | **PASS** | 0.84614 | **80.35%** | **2.6541** |
| `F4c_format_only_ridge_constPI` | 0.84070 | +1.981% | 78.81% | 80.35% | 79.25% | 2.6721 | **PASS** | 0.84614 | **79.03%** | 2.6721 |
| `F6_no_hist_meta_ridge_EB_PI` | 0.84842 | +1.080% | 77.92% | 79.69% | 78.62% | **2.6110** | **PASS** | 0.84842 | **78.37%** | **2.6483** |
| `F1_usual_baseline` | 0.85769 | 0.000% | 78.37% | 78.37% | 78.37% | 2.6547 | **PASS** | 0.85769 | 78.37% | 2.6547 |
| `F5_format_only_L1_EB_PI` | 0.85801 | -0.037% | 78.59% | 79.69% | 79.07% | 2.6605 | **PASS** | 0.86168 | 79.03% | 2.6986 |
| `F0_frozen_v2_direct` *(failure ref)* | 0.86046 | -0.323% | **46.58%** | 79.03% | 67.99% | 2.0741 | **FAIL** | **0.88251** | **68.43%** | 2.1299 |

## 2. Per-`k` Performance: `F0` (unprotected v2) vs `F2` (selected) vs `F3` (tail-free compact)

| `k` | `F0` MAE (`v2` direct) | `F0` Cov | **`F2` MAE** | **`F2` Cov** | **`F2` Width** | `F3` MAE | `F3` Cov | `F3` Width |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 0.91292 | **46.58%** | 0.85508 | **80.35%** | 2.8380 | **0.85085** | 80.79% | 2.8086 |
| 2 | 0.87764 | **66.45%** | 0.85149 | **80.13%** | 2.7558 | **0.84484** | 81.46% | 2.7273 |
| 3 | 0.88251 | **68.43%** | 0.84271 | **79.25%** | 2.6967 | **0.83971** | 80.79% | 2.6688 |
| 5 | 0.86166 | **71.96%** | 0.83697 | **79.91%** | 2.6023 | **0.83536** | 79.25% | 2.5754 |
| 7 | 0.82479 | 75.50% | **0.82337** | **79.03%** | 2.5444 | 0.82892 | 79.47% | 2.5181 |
| 9 | 0.80323 | 79.03% | **0.81065** | **79.69%** | 2.5149 | 0.82808 | 79.91% | 2.4889 |

## 3. Validation Verdict & Honest Nuances
- **Coverage:** **PASS** — `F2_v2_shrunk_0p5_EB_PI` stays tightly centered around 80% (**`79.03%`–`80.35%`**) across **every** history depth `k ∈ {1, 2, 3, 5, 7, 9}`, completely eliminating `F0`'s catastrophic under-coverage (`46.58%` at `k=1`, `68.43%` at `k=3`).
- **MAE:** **PASS** — `F2_v2_shrunk_0p5_EB_PI` beats the usual-result baseline (`0.85769`) at **every single `k`** (`+0.30%` at `k=1`, `+1.75%` at `k=3`, `+2.42%` at `k=5`, `+4.00%` at `k=7`, `+5.48%` at `k=9`), cutting `k=3` MAE by **`-0.03980`** relative to raw frozen v2 (`0.88251 → 0.84271`).
- **Width trade-off (disclosed honestly):** At very low `k` (`1–3`), Empirical-Bayes conservative volatility appropriately widens intervals slightly above the constant baseline (`2.6967–2.8380` vs `2.6547`) to maintain ~80% coverage; by `k = 5–9`, width drops cleanly **below** baseline (`2.5149–2.6023`).
- **Bonus design insight for future v3:** `F3_compact_ridge_EB_PI` (zero tail/skew/slope features) wins `k = 1, 2, 3, 5`, while `F2` (`0.5 × v2`) wins `k = 7, 9`. A two-tier router (`F3` for `1–5`, `F2` for `6–9`, frozen v2 for `>= 10`) is a clean future improvement candidate.
- **Note on locked `final_test`:** This fallback was **NOT** run on or tuned against `final_test`; locked `final_test` v2 results remain unchanged as recorded in [`final_evaluation.md`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/reports/influencer_intel_v2/final_evaluation.md).
