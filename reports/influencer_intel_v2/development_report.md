# Influencer Intel v2 — Development Report

**Date:** 2026-12-29  
**Workspace:** Isolated v2 directories (`scripts/influencer_intel_v2/`, `data/processed/influencer_intel_v2/`, `models/influencer_intel_v2/`, `reports/influencer_intel_v2/`).  
**v1 Preservation:** Zero v1 datasets, split manifests, frozen models, scripts, or prior reports were modified, renamed, or deleted.

## 1. Problems Addressed from the Read-Only Compliance Audit

| Audit Finding | v1 Behavior | v2 Change | Verified? |
|---|---|---|---|
| Collinear `hist_log_median_views` + `hist_log_mean_views` | Massive opposing Ridge weights (`+0.56` / `+0.45` permutation MAE drop) indirectly modeling skew | Replaced with explicit scale-free distribution shape features (`hist_skew_mean_minus_med`, `hist_iqr_log_views`, `hist_mad_log_views`, `hist_max_minus_med_log`, `hist_med_minus_min_log`, `hist_ewma_log_ratio`, `hist_slope_log_ratio`) | **Yes** (`FS2` vs `FS1` tuning MAE `0.85096 → 0.83877`, CV `0.85481 → 0.82884`) |
| Missing causal format / Shorts alignment | Raw `duration_seconds` only (negative permutation importance `-0.000611`) | Added causal format alignment (`is_short_le_60s`, `is_short_le_180s`, `is_long_ge_600s`, `hist_frac_short60`, `hist_log_dur_ratio`, `hist_same_fmt60_shrunk_ratio`, `hist_fmt_gap_same_minus_other`, `hist_fmt_switch_to_short60/long60`, `hist_same_fmt180_shrunk_ratio`) | **Yes** (`FS3` vs `FS2` tuning MAE `0.83877 → 0.79742`, CV `0.82884 → 0.80625`) |
| L1-aligned loss evaluation | `Ridge(alpha=10.0)` (L2 MSE loss only) | Tested `Ridge_a10`, `Ridge_a100`, `Huber_a10/50`, `QuantileL1_a001/003`, `HGB_L1_d3/d4`, `RF_L1_d6` | **Yes** (L1 `QuantileL1_a001` won `training` GroupKFold CV `0.79443`; `Ridge_a100` won `tuning_mae` `0.79742` and was selected per declared rule) |
| Constant global residual PI (`2.8238 > 2.6547` baseline) | Tuning-calibrated constant offsets (`[-1.092, +1.732]`) | Tested 12 PI methods via 5-fold creator-grouped OOF evaluation; selected `blend_std_asym_trainOOF_cal` (`s = clip(0.4403 + 0.4211 × hist_log_std_views, 0.25, 3.0)`, `training` OOF quantiles `[-1.5283, +1.5434]`) | **Yes** (tuning coverage `79.25%`, width `2.4213`, `-8.79%` narrower than baseline `2.6547`) |
| Vacuous split assertion in `train_influencer_intel.py:31` | Compared boolean Series to string Series | Replaced with explicit non-vacuous guards in [`test_v2_safety.py`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/scripts/influencer_intel_v2/test_v2_safety.py); `6/6` pytest tests pass | **Yes** |
| Degenerate `h3_hist_trend_3_vs_10` (always `0.0`) | Compared `latest_3` median against itself | Masked `trend_3_vs_window` and `recent3_mean_ratio` to `NaN` whenever `len(hist_df) <= 3` (`4,114/4,114` `h3` rows cleanly `NaN`) | **Yes** |

## 2. Pipeline Artifacts & Scripts Created
- [`build_v2_dataset.py`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/scripts/influencer_intel_v2/build_v2_dataset.py) → `data/processed/influencer_intel_v2/dataset_v2.csv` (`4,114` rows, `120` cols) + `dataset_v2_manifest.json`
- [`test_v2_safety.py`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/scripts/influencer_intel_v2/test_v2_safety.py) → `6/6` safety & leakage-guard tests passed (`pytest`)
- [`train_and_tune_v2.py`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/scripts/influencer_intel_v2/train_and_tune_v2.py) → drops `final_test` immediately before any experiment; saves `tuning_ablation_results.csv`, `pi_method_comparison.csv`, `tuning_selection_candidate.json`
- [`freeze_v2.py`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/scripts/influencer_intel_v2/freeze_v2.py) → freezes `models/influencer_intel_v2/influencer_intel_v2_model.joblib`, `influencer_intel_v2_pi_artifacts.joblib`, `model_config_v2.json`, and `freeze_manifest.json`
- [`run_llm_baseline.py`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/scripts/influencer_intel_v2/run_llm_baseline.py) → resumable `gemini-3-flash-preview` 200-post runner
- [`evaluate_final_v2.py`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/scripts/influencer_intel_v2/evaluate_final_v2.py) → gated by `freeze_manifest.json` (`status == FROZEN`); runs single locked final evaluation with 1,000 creator-cluster bootstrap resamples

## 3. Bug Caught & Fixed Before Final Evaluation
During the first attempt at Stage 6, `evaluate_final_v2.py` failed **before reading or printing any `final_test` metric** with `ValueError: X has 55 features, but Ridge is expecting 226 features`. Root cause: `make_candidates()` instantiated sklearn estimators once outside the feature-set loop, so fitting `FS6_plus_tfidf` (226 features) mutated the shared `Ridge_a100` regressor referenced by `best_pipe` (`FS3_plus_format`, 55 encoded features).  
**Fix:** Wrapped every CV and full `pipe.fit(...)` call with `sklearn.base.clone(est)` and added assertions confirming both in-memory `best_pipe.predict(tune_df[cols])` and reloaded `joblib` predictions match `best_tu` within `1e-9`. Re-ran Stage 3 (reproducing identical ablation numbers) and Stage 4 re-freeze before running Stage 6.

## 4. Freeze Provenance
From [`freeze_manifest.json`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/reports/influencer_intel_v2/freeze_manifest.json):
- **Status:** `FROZEN` (`2026-12-29T11:04:03.691474+00:00`)
- **Git commit:** `NOT_A_GIT_REPO` (workspace is not initialized as a Git repository)
- **`final_test_accessed_before_freeze`:** `false`
- **Selected model:** `FS3_plus_format__Ridge_a100` (44 input features, `alpha = 100.0`, `seed = 42`)
- **Selected PI method:** `blend_std_asym_trainOOF_cal`
- **Key SHA-256 hashes:**
  - `processed_videos.csv`: `ffeb8262292e9b3c713ac273325cd865a459f322fe0ba65034a47a4a8b24262e`
  - `reproducibility_config.json`: `ccafb96c557fff8d997b6c4367760e6291d7bce035477dbd8ab6d97d79b9d477`
  - `unseen_creators.csv`: `ae5f70debc5eb9e75919379b5a214cf4ce467d39afbdeb52f79108a04af68346`
  - `dataset_v2.csv`: `1f33ebb8b0b8b94c8498501683dac6415a3faecf2e9fcca5628603bebaca1253`
  - `influencer_intel_v2_model.joblib`: `7bb86f3bc146dd4e9c7438b2635ed387c8d3f4484004461b00dc0e798dc29625`
  - `model_config_v2.json`: `cea5d514b1c25f06a06193deb15b15707a97a979dccacb942c09604066898783`
