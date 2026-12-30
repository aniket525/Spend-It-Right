# Influencer Intel v2 — Stage 3 Controlled Tuning & PI Comparison

**Isolation guarantee:** `final_test` rows were dropped immediately upon loading `dataset_v2.csv`. All model training used strictly `training_creator` + `training` (`n = 2,100`, `104` creators). All feature/model/PI selection used `training_creator` + `tuning` (`n = 453`, `79` creators) cross-checked with 5-fold creator-grouped CV (`GroupKFold`) inside `training`.  
**Usual-result baseline MAE (`predict = 0`):** `training = 0.84602`, `tuning = 0.85769`.

## 1. Feature-Set Progression (`Ridge_a100`, best linear baseline)

| Feature Set | # Inputs | What Changed | `training` 5-fold CV MAE | `tuning` MAE | Imp vs. Baseline | % Imp | 95% Creator Bootstrap CI (Tuning) | CI > 0? |
|---|---:|---|---:|---:|---:|---:|---|---|
| `NONE` | 0 | `UsualResultBaseline(0)` | 0.84602 | 0.85769 | 0.00000 | 0.000% | — | — |
| `FS1_v1_baseline` (`Ridge_a10`) | 18 | Exact v1 schema *(note: raw `title`/`desc` lengths vs `*_clean`)* | 0.85481 | 0.85096 | +0.00672 | +0.784% | `[-0.01920, +0.03550]` | No |
| `FS2_scalefree_hist` (`Ridge_a100`) | 28 | Removed collinear `log_median`/`log_mean`; added skew/IQR/MAD/EWMA/slope | 0.82884 | 0.83877 | +0.01892 | +2.206% | `[-0.01860, +0.05974]` | No |
| **`FS3_plus_format` (`Ridge_a100`)** | **44** | **Added causal Shorts-vs-long-form duration & same-format alignment** | **0.80625** | **0.79742** | **+0.06026** | **+7.026%** | **`[+0.01064, +0.11357]`** | **Yes** |
| `FS5_compact_core` (`Ridge_a100`) | 22 | Compact format + scale-free subset | 0.80382 | 0.80233 | +0.05535 | +6.454% | `[+0.00954, +0.10491]` | Yes |
| `FS4_plus_text_time` (`Ridge_a100`) | 65 | Added extra title/desc flags + cyclical time | 0.81293 | 0.80365 | +0.05404 | +6.301% | `[-0.00164, +0.11013]` | No |
| `FS6_plus_tfidf` (`Ridge_a100`) | 66 | Added `TfidfVectorizer(max_features=150)` on title | 0.81330 | 0.80131 | +0.05638 | +6.574% | `[+0.00029, +0.11271]` | Yes |

## 2. Top Model Families on `FS3_plus_format` (44 features)

| Model | Loss Objective | Train MAE | 5-fold CV MAE | Tuning MAE | Imp vs. Baseline | % Imp | 95% Bootstrap CI (Tuning) | CI > 0? |
|---|---|---:|---:|---:|---:|---:|---|---|
| **`Ridge_a100` (SELECTED)** | **L2 (`alpha=100`)** | **0.76988** | **0.80625** | **0.79742** | **+0.06026** | **+7.026%** | **`[+0.01064, +0.11357]`** | **Yes** |
| `Ridge_a10` | L2 (`alpha=10`) | 0.76736 | 0.82054 | 0.79989 | +0.05779 | +6.738% | `[+0.00649, +0.11072]` | Yes |
| `Huber_a10` | Robust L1/L2 | 0.75941 | 0.81351 | 0.80666 | +0.05103 | +5.950% | `[-0.00096, +0.10737]` | No |
| `Huber_a50` | Robust L1/L2 | 0.76004 | 0.80454 | 0.80841 | +0.04928 | +5.745% | `[-0.00203, +0.10615]` | No |
| `QuantileL1_a001` | Exact L1 | 0.77347 | 0.79560 | 0.82013 | +0.03756 | +4.379% | `[-0.00707, +0.08744]` | No |
| `QuantileL1_a003` | Exact L1 | 0.78665 | 0.79924 | 0.82067 | +0.03702 | +4.317% | `[+0.00065, +0.07640]` | Yes |
| `RF_L1_d6` | Exact L1 (Forest) | 0.71038 | 0.80195 | 0.82500 | +0.03269 | +3.811% | `[+0.00124, +0.06534]` | Yes |
| `HGB_L1_d4` | Exact L1 (GBDT) | 0.64194 | 0.80154 | 0.82672 | +0.03097 | +3.611% | `[-0.00765, +0.07412]` | No |
| `HGB_L1_d3` | Exact L1 (GBDT) | 0.70177 | 0.80678 | 0.83261 | +0.02507 | +2.923% | `[-0.00861, +0.06402]` | No |

*Note on L1 vs L2:* `QuantileL1_a001` achieved the best `training` GroupKFold CV MAE (`0.79443` on `FS5_compact_core`, `0.79560` on `FS3_plus_format`), while `Ridge_a100` (`FS3_plus_format`) achieved the best `tuning_mae` (`0.79742`) and widest margin above zero in tuning bootstrap CI. Per the declared `tuning_mae` selection rule, `FS3_plus_format__Ridge_a100` was selected and frozen. A 50/50 blend (`FS3_plus_format__Ridge_a100` + `FS5_compact_core__QuantileL1_a001`) gave `cv_mae = 0.79567`, `tuning_mae = 0.80260` (worse on tuning than `Ridge_a100` alone, so not selected).

Full 54-row ablation table: [`tuning_ablation_results.csv`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/reports/influencer_intel_v2/tuning_ablation_results.csv).

## 3. Prediction Interval Method Comparison (on `FS3_plus_format__Ridge_a100`)

Evaluated with **5-fold creator-grouped OOF** on `tuning` (or zero-tuning `training` OOF calibration where labeled `trainOOF_cal`):

| PI Method | OOF Tuning Coverage (%) | Mean Width | Narrower than Baseline (`2.6547`)? | In 75%–85% Band? |
|---|---:|---:|---|---|
| **`blend_std_asym_trainOOF_cal` (SELECTED)** | **79.25%** | **2.4213** | **Yes (-8.79%)** | **Yes** |
| `scale_model_asym_trainOOF_cal` | 78.59% | 2.4306 | Yes (-8.44%) | Yes |
| `vol_blend_std_sym` | 79.25% | 2.4684 | Yes (-7.02%) | Yes |
| `const_asym_trainOOF_cal` | 79.03% | 2.4967 | Yes (-5.95%) | Yes |
| `vol_blend_std_asym` | 79.91% | 2.5066 | Yes (-5.58%) | Yes |
| `scale_model_asym` | 79.03% | 2.5276 | Yes (-4.79%) | Yes |
| `scale_model_sym` | 79.69% | 2.5408 | Yes (-4.29%) | Yes |
| `const_sym` | 79.69% | 2.5475 | Yes (-4.04%) | Yes |
| `direct_quantile_gbdt_cqr` | 78.81% | 2.5595 | Yes (-3.59%) | Yes |
| `const_asym` (v1 style) | 79.25% | 2.6541 | Yes (-0.02%) | Yes |
| `BASELINE_train_quantiles` | 78.37% | 2.6547 | — | Yes |
| `vol_std_asym` (raw unblended std) | 79.25% | 2.7626 | No (+4.06%) | Yes |
| `vol_mad_asym` (raw unblended MAD) | 79.69% | 2.8440 | No (+7.13%) | Yes |

Selected `blend_std_asym_trainOOF_cal` parameters (fit strictly on `training` OOF residuals, zero peeking at `tuning` or `final_test`):
- Scale: `s_i = clip(0.440257 + 0.421065 * hist_log_std_views, 0.25, 3.0)`
- Normalized residual quantiles: `q10 = -1.528336`, `q90 = +1.543396` (nearly symmetric after volatility scaling!)

Raw table: [`pi_method_comparison.csv`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/reports/influencer_intel_v2/pi_method_comparison.csv).

## 4. Note on Minor Warning & `FS1` Offset
- `HuberRegressor` emitted a `ConvergenceWarning` at `max_iter=500` on some folds; neither Huber model beat `Ridge_a100`.
- `FS1_v1_baseline` (`Ridge_a10`) gave `tuning_mae = 0.85096` vs v1's saved `0.84521` (`+0.00575` difference) because `build_v2_dataset.py` computes `title_length`/`description_length` from raw `title`/`description` rather than `title_clean`/`description_clean`.
