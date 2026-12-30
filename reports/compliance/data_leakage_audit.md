# Data Leakage Audit — Spend It Right (IITG EnCode Live2.ai 2027)

**Audit mode:** Read-only (no datasets, splits, models, or prior evaluation outputs were modified).  
**Inspected files:**
- [`scripts/build_influencer_intel_dataset.py`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/scripts/build_influencer_intel_dataset.py)
- [`scripts/train_influencer_intel.py`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/scripts/train_influencer_intel.py)
- [`scripts/evaluate_influencer_intel.py`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/scripts/evaluate_influencer_intel.py)
- [`models/influencer_intel/model_config.json`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/models/influencer_intel/model_config.json)
- [`reports/compliance/reproducibility_config.json`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/reports/compliance/reproducibility_config.json)
- [`reports/compliance/audit_metrics_evidence.json`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/reports/compliance/audit_metrics_evidence.json)

## Overall Verdict: **PASS** (with 1 code-hygiene bug and 2 methodological caveats)

No target leakage, temporal leakage, cross-split video duplication, unseen-creator leakage, or forbidden-feature leakage was detected in the **actual trained model or evaluated data** (all 4,114 rows verified programmatically). One buggy guard assertion in `train_influencer_intel.py` and two important snapshot/evaluation caveats are documented below.

## 12-Point Leakage Audit Checklist

| # | Leakage Check | Measured Evidence | Status |
|---:|---|---|---|
| 1 | Date split boundaries strictly non-overlapping | `training` max = `2026-08-05 15:55:34+00:00`; `tuning` = `2026-08-06 04:39:29+00:00` to `2026-09-30 17:43:34+00:00`; `final_test` = `2026-10-01 04:00:07+00:00` to `2026-11-25 22:53:02+00:00`. `0` boundary violations. | **PASS** |
| 2 | 30-day immature-post buffer excluded | `build_influencer_intel_dataset.py` skips `post_cutoff_30d_buffer` (`>= 2026-11-26`). Max `final_test` date is `2026-11-25 22:53:02+00:00`. | **PASS** |
| 3 | Unseen creators excluded from training | `train_df` filters `creator_split == "training_creator"` (`2,100` rows, `0` overlap with `unseen_creators.csv`). | **PASS** |
| 4 | Unseen creators excluded from tuning | `tune_df` filters `creator_split == "training_creator"` (`453` rows, `0` overlap with `unseen_creators.csv`). | **PASS** |
| 5 | `final_test` excluded from training, tuning, model selection, and PI calibration | `train_df` uses `date_split == "training"`; `tune_df` uses `date_split == "tuning"`; model selection uses `tuning_mae`; residual quantiles `q10`/`q90` fit strictly on `tune_df`. | **PASS** *(guard bug noted below)* |
| 6 | Duplicate `video_id` across date splits | `0` duplicate `video_id`s across `date_split` values. | **PASS** |
| 7 | 7-day publication lag enforced on historical posts | Checked all `4,114` rows of `influencer_intel_training_dataset.csv`: `0` rows used any post published after `prediction_date - 7 days` or had `< 10` eligible earlier posts. | **PASS** |
| 8 | Official target formula verified (`log((views+1)/(usual+1))`) | Recomputed independently on all `4,114` rows against `processed_videos.csv`: `0` mismatches (`tol = 1e-6`). | **PASS** |
| 9 | Forbidden features excluded (`subscribers`, `views`, `likes`, `comments`, `target`, `usual_views`, `actual_views`) | `forbidden_features_present = []` in `model_config.json` (16 numeric + 2 categorical features). | **PASS** |
| 10 | Preprocessing fit strictly on training data | `SimpleImputer`, `RobustScaler`, and `OneHotEncoder` reside inside the `sklearn.pipeline.Pipeline` (`preprocessor_inside_pipeline = true`), fit only inside `pipe.fit(X_train, y_train)`. | **PASS** |
| 11 | Historical engagement metrics are point-in-time (not snapshot) | Data spans 2 collection dates (`2026-12-25` to `2026-12-26`). `views`, `likes`, and `comments` are **single-date collection snapshots**, not point-in-time counts at `prediction_date`. | **NOT VERIFIED** *(data limitation)* |
| 12 | Unseen `latest 3 posts` evaluation uses consistent history semantics | `build_influencer_intel_dataset.py` computes `h3` features from the latest 3 eligible earlier posts, **but** (a) `h3_hist_trend_3_vs_10` is identically `0.0` because `v[-3:] == v`, and (b) `evaluate_influencer_intel.py` still scores `latest 3 posts` against the 10-post `usual_views` target. Read-only check using 3-post `usual_views` gives `baseline_mae=0.89287`, `model_mae=0.90485` (model still worse). | **PARTIAL / CAVEAT** |

## Code-Level Findings (No Data Impact Observed, Fix During Retraining)

1. **Vacuous assertion in [`scripts/train_influencer_intel.py`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/scripts/train_influencer_intel.py#L31):**
   ```python
   assert not (df["date_split"] == "final_test").isin(train_df["date_split"]).any()
   ```
   This compares a boolean Series (`True`/`False`) against string values (`"training"`), so it always evaluates to `True`. It did **not** cause leakage because line 26 explicitly filters `df["date_split"] == "training"`, and this audit verified `0` boundary violations. Similarly, `tune_df` lacks an explicit `assert (tune_df["date_split"] == "tuning").all()` check.
   - **Recommended fix:** Replace with explicit assertions:
     ```python
     assert (train_df["date_split"] == "training").all()
     assert (tune_df["date_split"] == "tuning").all()
     ```
2. **Degenerate `h3_hist_trend_3_vs_10` feature:** When `compute_hist_features(latest_3, pred_dt)` runs in [`scripts/build_influencer_intel_dataset.py`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/scripts/build_influencer_intel_dataset.py#L100), `latest_3_v = v[-3:]` equals `v`, forcing `trend_3_vs_10 = 0.0` identically.
3. **Single-date collection snapshot caveat:** All engagement counts (`views`, `likes`, `comments`) were collected on `2026-12-25` to `2026-12-26`. The 30-day immature-post buffer and 7-day publication lag follow the IITG EnCode 2027 single-snapshot rules (`reproducibility_config.json`), but cumulative counts for older posts reflect matured lifetime totals as of December 2026 rather than exact 7-day post-publication snapshots. This limitation is inherent to the YouTube Data API v3 data source and must be disclosed explicitly in the final submission.
