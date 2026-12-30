# Cold-Start Fallback — Development & Root-Cause Report

**Date:** 2026-12-29  
**Isolation guarantee:** Built strictly inside `scripts/influencer_intel_cold_start/` and `models/influencer_intel_cold_start/`. Zero v1 assets, frozen v2 files, or locked `final_test` evaluations were modified. **Zero `final_test` data was accessed** during diagnosis, feature design, prior estimation, training, or fallback selection.

## 1. Root-Cause Diagnosis on `tuning` (`n = 453`, `79` creators — `h10` vs `h3`)

From [`cold_start_diagnostics_tuning.json`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/reports/influencer_intel_v2/cold_start_diagnostics_tuning.json):

| Diagnostic Metric | `h10` (10 eligible posts) | `h3` (3 eligible posts) | Change / Diagnosis |
|---|---:|---:|---|
| Frozen v2 MAE | **0.79742** | **0.88251** | `+0.08509` degradation (worse than baseline `0.85769`) |
| Frozen v2 80% PI Coverage | **79.25%** | **68.43%** | `-10.82` pp collapse (below required 75%–85% band) |
| Frozen v2 Mean Interval Width | **2.4213** | **2.1299** | `-12.0%` under-dispersed |
| `hist_log_std_views` (`ddof=0`) mean | 0.8265 | 0.6012 | Ratio **`0.7274`** (−27.3% downward collapse) |
| `hist_log_std_ddof1` mean | 0.8265 *(vs h10)* | — | Ratio **`0.8909`** (−10.9% downward bias remains) |
| `hist_trend_3_vs_10` `NaN` % | 0.0% | **100.0%** | Masked (forced to `training` median imputation) |
| `hist_recent3_mean_ratio` `NaN` % | 0.0% | **100.0%** | Masked (forced to `training` median imputation) |

### Feature Stability Breakdown (`tuning`: `h10` vs `h3`)

| Feature | `h10` Mean | `h3` Mean | `h10` Std | `h3` Std | `h3` Zero % | Pearson `r(h10, h3)` | Assessment |
|---|---:|---:|---:|---:|---:|---:|---|
| `hist_log_std_views` | 0.8265 | 0.6012 | 0.4066 | 0.4212 | 0.00% | 0.5707 | **Severe downward bias** |
| `hist_mad_log_views` | 0.5217 | 0.3506 | 0.3039 | 0.3390 | 0.00% | 0.3424 | Unstable |
| `hist_iqr_log_views` | 1.0393 | 0.6997 | 0.6176 | 0.4864 | 0.00% | 0.5051 | Downwardly biased |
| `hist_skew_mean_minus_med` | 0.0833 | 0.0386 | 0.2117 | 0.3287 | 0.00% | **0.2454** | **+55% variance explosion** |
| `hist_max_minus_med_log` | 1.5996 | 0.7576 | 1.0013 | 0.7084 | 0.00% | 0.4158 | **−52.6% tail collapse** |
| `hist_med_minus_min_log` | 1.1518 | 0.6417 | 0.6705 | 0.6765 | 0.00% | 0.4893 | **−44.3% tail collapse** |
| `hist_slope_log_ratio` | 0.0265 | 0.0994 | 0.6095 | 0.6302 | 0.00% | **0.2213** | Near-pure noise |
| `hist_ewma_log_ratio` | 0.0818 | 0.0538 | 0.3272 | 0.3336 | 0.00% | **0.1918** | Near-pure noise |
| `hist_recent1_log_ratio` | 0.1689 | 0.1372 | 0.9531 | 0.7459 | **35.98%** | 0.7464 | Zero-inflated (often equals median) |
| `hist_fmt_gap_same_minus_other` | 0.0414 | 0.0743 | 1.0252 | 0.8280 | **69.32%** | 0.6619 | Sparse (vs 41.06% zero at `h10`) |
| `hist_same_fmt60_frac` | 0.7792 | 0.7932 | 0.2746 | 0.3099 | 6.18% | **0.8377** | **Most reliable `h3` feature** |
| `hist_abs_log_dur_ratio` | 0.9360 | 1.0488 | 1.1586 | 1.3372 | 0.88% | 0.6124 | Reliable |

## 2. Empirical-Bayes Conservative Volatility Estimator

To eliminate small-sample under-dispersion without leaking future data or tuning on `final_test`, we defined an Empirical-Bayes posterior variance estimator strictly from **`training` (`n = 2,100`)**:

$$\hat{\sigma}_{\text{EB}}(k) = \sqrt{\frac{(k - 1)\,s^2_{\text{ddof}=1} + \nu_0\,\sigma^2_{\text{prior}}}{(k - 1) + \nu_0}}, \quad \nu_0 = 8.0$$

- **Global training variance prior:** `1.4520` (`std = 1.2050`).
- **Category-specific priors** (only applied when `>= 10` training creators exist in that domain): `['Entertainment', 'Fitness', 'Gaming', 'Technology', 'Travel']`; all other domains fall back cleanly to the global prior.
- At `k = 0` or `k = 1`, weight on sample variance is `0` (pure conservative prior). At `k = 3`, weight on noisy sample variance is `2 / 10 = 20%`, and `80%` on the category/global prior. As `k` grows toward `10`, it converges smoothly toward the creator's own observed volatility.

## 3. Artifacts Created
- [`diagnose_and_train_cold_start.py`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/scripts/influencer_intel_cold_start/diagnose_and_train_cold_start.py)
- [`cold_start_router.py`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/scripts/influencer_intel_cold_start/cold_start_router.py) *(routes `n_elig >= 10` to untouched frozen v2; `1 <= n_elig < 10` to `F2_v2_shrunk_0p5_EB_PI`; `n_elig == 0` to baseline)*
- `models/influencer_intel_cold_start/cold_start_fallback_bundle.joblib` & `cold_start_config.json`
