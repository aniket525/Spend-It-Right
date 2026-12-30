# Cold-Start Router Comparison — `F2` vs `F3` Investigation

**Date:** 2026-12-29  
**Evidence source:** Strictly **`tuning` (`training_creator`, `n = 453` predictions, `79` unique creators)** — **zero `final_test` access**. Raw data: [`cold_start_tuning_comparison.csv`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/reports/influencer_intel_v2/cold_start_tuning_comparison.csv).

## 1. Why the Current Router Selected `F2` at `k = 3` (Root Cause of the Inconsistency)

The existing [`cold_start_router.py`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/scripts/influencer_intel_cold_start/cold_start_router.py) selected a **single** fallback model across **all** `1 <= k < 10` using the unweighted mean MAE across `k ∈ {1, 2, 3, 5, 7, 9}`:
- `F2_v2_shrunk_0p5_EB_PI` pooled mean MAE: **`0.836712`**
- `F3_compact_ridge_EB_PI` pooled mean MAE: **`0.837960`** (only `+0.001248` higher overall)

`F2` edged `F3` on the pooled average **solely because `F2` won at `k = 7` and `k = 9`**, where `7–9` posts are already close enough to `10` that shrunk frozen v2 features regain signal. At **`k = 1, 2, 3, 5`**, **`F3` beat `F2` on both MAE and interval width** while staying inside the required `75%–85%` coverage band.

## 2. Fair Per-`k` Comparison (`n = 453`, `79` Creators — Identical Tuning Examples)

*(Usual-result baseline `F1` across all `k`: MAE `0.85769`, coverage `78.37%`, width `2.6547`.)*

| `k` | Creators | Posts | `F3` MAE | `F2` MAE | `F3` − `F2` MAE | `F3` Cov | `F2` Cov | `F3` Width | `F2` Width | Winner (Cov 75–85% → MAE → Width) |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| 1 | 79 | 453 | **0.85085** | 0.85508 | **-0.00423** | 80.79% | 80.35% | **2.8086** | 2.8380 | **`F3_compact_ridge_EB_PI`** |
| 2 | 79 | 453 | **0.84484** | 0.85149 | **-0.00665** | 81.46% | 80.13% | **2.7273** | 2.7558 | **`F3_compact_ridge_EB_PI`** |
| 3 | 79 | 453 | **0.83971** | 0.84271 | **-0.00300** | 80.79% | 79.25% | **2.6688** | 2.6967 | **`F3_compact_ridge_EB_PI`** |
| 5 | 79 | 453 | **0.83536** | 0.83697 | **-0.00161** | 79.25% | 79.91% | **2.5754** | 2.6023 | **`F3_compact_ridge_EB_PI`** |
| 7 | 79 | 453 | 0.82892 | **0.82337** | +0.00555 | 79.47% | 79.03% | **2.5181** | 2.5444 | **`F2_v2_shrunk_0p5_EB_PI`** |
| 9 | 79 | 453 | 0.82808 | **0.81065** | +0.01743 | 79.91% | 79.69% | **2.4889** | 2.5149 | **`F2_v2_shrunk_0p5_EB_PI`** |

*(Observational note on `F0_frozen_v2_direct`: fails coverage at `k = 1` [`46.58%`], `k = 2` [`66.45%`], `k = 3` [`68.43%`], and `k = 5` [`71.96%`]. At `k = 7`, `F0` reaches `75.50%` coverage—dangerously close to the 75% floor—with worse MAE [`0.82479`] than `F2` [`0.82337`]. At `k = 9`, `F0` reaches `0.80323` MAE, `79.03%` coverage, and `2.4029` width; however, keeping `k >= 10` as the boundary preserves the IITG competition definition.)*

## 3. Recommended Tiered Router Policy

| Eligible Earlier Posts (`k`) | Selected Model | Tuning Mean MAE | Tuning Coverage | Tuning Mean Width |
|---|---|---:|---:|---:|
| `k = 0` | `baseline_zero_history` (`pred = 0.0`, `training` `q10`/`q90`) | 0.85769 | 78.37% | 2.6547 |
| **`1 <= k <= 5`** | **`F3_compact_ridge_EB_PI`** (tail-free, 18 features) | **0.84269** *(avg of k=1,2,3,5)* | **79.25%–81.46%** | **2.5754–2.8086** |
| **`6 <= k <= 9`** | **`F2_v2_shrunk_0p5_EB_PI`** (`0.5 × frozen v2`, 44 features) | **0.81701** *(avg of k=7,9)* | **79.03%–79.69%** | **2.5149–2.5444** |
| **`k >= 10`** | **`frozen_v2_full_history`** (`FS3_plus_format__Ridge_a100`, 44 features) | **0.79742** *(at k=10)* | **79.25%** | **2.4213** |

- **Pooled mean MAE across `k ∈ {1, 2, 3, 5, 7, 9}`:**
  - Single `F2` router (current): `0.83671` (`+2.446%` vs baseline)
  - Single `F3` router: `0.83796` (`+2.300%` vs baseline)
  - **Recommended tiered `F3 (1–5) / F2 (6–9)` router: `0.83413` (`+2.747%` vs baseline)** — strictly better than **both** single-model routers while maintaining `79.03%–81.46%` coverage at every `k`.
- **Width note:** At `k = 1..3`, `F3` is also **narrower** than `F2` (`−0.028` to `−0.029`). At `k = 7, 9`, `F2`'s MAE advantage (`−0.0056` to `−0.0174`) outweighs `F3`'s narrow width margin (`0.026`).
