# Compliance Audit Summary & Stage 4 Improvement Plan — Spend It Right (IITG EnCode Live2.ai 2027)

**Audit date:** 2026-12-29  
**Audit mode:** Strictly **READ-ONLY** (no training, no dataset/split edits, no frozen model edits, no overwriting prior reports).  
**Companion reports:**
- [`unseen_creator_split_audit.md`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/reports/compliance/unseen_creator_split_audit.md)
- [`data_leakage_audit.md`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/reports/compliance/data_leakage_audit.md)
- [`baseline_comparison_audit.md`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/reports/compliance/baseline_comparison_audit.md)
- [`audit_metrics_evidence.json`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/reports/compliance/audit_metrics_evidence.json)

## Executive Compliance Verdict

| Competition Requirement | Status | Summary of Evidence |
|---|---|---|
| 1. Exact 10% unseen-creator split | **PASS** | `30 / 300` (`10.0%`) unique creators held out with `seed = 42` in `reports/compliance/unseen_creators.csv`; `0` duplicates, `0` overlaps. Caveat: `17/30` have `>= 10` eligible `final_test` posts (`171` rows). |
| 2. Zero training/tuning leakage | **PASS** | `0` date-boundary violations, `0` cross-split duplicate `video_id`s, `0` forbidden features (`subscribers`, etc.), `0` target mismatches and `0` 7-day lag violations across all `4,114` rows. Preprocessor fits strictly inside pipeline on `X_train`. *(Minor guard bug in `train_influencer_intel.py:31` noted; single-collection-date snapshot caveat applies.)* |
| 3. Better MAE than usual-result baseline (with 1,000x creator-cluster bootstrap 95% CI > 0) | **FAIL — REQUIRES RETRAINING** | Model is worse on `final_test` combined (`0.90751` vs `0.90629`, `-0.00122`), `final_test` training creators (`-0.00179`), and unseen latest-3 (`-0.01656`). On unseen all-history (`+0.00282`) and tuning (`+0.01247`), 95% creator-cluster bootstrap CIs include `0`. |
| 4. 80% prediction interval coverage in 75%–85% | **PASS** | All 5 slices achieve `76.61%`–`79.69%` coverage. |
| 5. Prediction interval narrower than baseline | **FAIL — REQUIRES RETRAINING** | Model width is `2.8238` vs. baseline width `2.6547` (`+0.1691` / `+6.37%` wider). |
| 6. Prompted LLM baseline executed on 200-post sample | **NOT VERIFIED — REQUIRES NEW EVALUATION** | Sample (`100` training + `100` unseen) and prompt template exist, but no LLM predictions have been run or scored. |

---

## Stage 4: Proposed Improvement Plan (Not Yet Executed)

Nothing below has been executed yet. Each step targets a specific audited failure while keeping `data/master_*`, `data/processed/processed_*`, `reports/compliance/unseen_creators.csv`, and prior `reports/influencer_intel/*` artifacts untouched (new experiments should write to versioned paths such as `models/influencer_intel_v2/` and `reports/influencer_intel_v2/` until accepted).

| Priority | Audited Failure / Issue | Responsible File(s) | Minimum Safe Correction |
|---:|---|---|---|
| 1 | Vacuous leakage assertion & missing `tune_df` assertion | [`scripts/train_influencer_intel.py`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/scripts/train_influencer_intel.py#L26-L31) | Replace line 31 with `assert (train_df["date_split"] == "training").all()` and `assert (tune_df["date_split"] == "tuning").all()`. |
| 2 | Degenerate `h3_hist_trend_3_vs_10` (= always `0.0`) | [`scripts/build_influencer_intel_dataset.py`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/scripts/build_influencer_intel_dataset.py#L99-L100) | Explicitly mask or handle missing trend when `< 10` history posts are used, rather than comparing `latest_3` against itself. |
| 3 | Model loses to usual-result baseline (`L2` loss, collinear `log_median`/`log_mean`, weak features) | New v2 training/feature scripts (preserving v1 frozen) | **(a)** Switch objective to **MAE / L1 (`loss="absolute_error"` / Huber / `QuantileRegressor`)** aligned with the competition metric. **(b)** Replace raw opposing `hist_log_median_views` + `hist_log_mean_views` with explicit scale-free historical features (`hist_skew_mean_minus_median`, `hist_iqr_log_views`, `hist_pct_above_median`, `hist_ewma_log_ratio`, `duration_ratio_vs_hist_median`, `is_short_le_60s`). **(c)** Add lightweight strictly-causal text/title features fit only on `X_train` (e.g., `TfidfVectorizer` + `Ridge`/L1 or length/punctuation/number/hashtag flags). **(d)** Compare candidates using **time-series / creator-grouped CV within `training` + `tuning_mae`**, keeping `final_test` strictly locked until final reporting. |
| 4 | Wider 80% PI than baseline (`2.8238 > 2.6547`) | v2 training & calibration script | **(a)** Fit **direct quantile models** (`q10`, `q90`) or **volatility-normalized conformalized intervals** (scaling residuals by creator `hist_log_std_views` or MAD, calibrated strictly on `tuning` residuals) so stable creators receive narrower intervals and volatile creators receive wider ones. **(b)** Compare against a baseline calibrated with the **same split protocol** (honestly report both `y_train` and `y_tune` baseline intervals). |
| 5 | Prompted LLM baseline unexecuted (`NOT VERIFIED`) | New script reading `influencer_intel_llm_baseline_sample.csv` & `llm_baseline_prompt_template.txt` | Execute the live Gemini model (`gemini-3-flash-preview` via existing `.env` key, keeping keys hidden) across all 200 sampled rows; save outputs to `reports/influencer_intel_v2/llm_baseline_predictions.csv`; compute MAE, 80% PI coverage, width, and 1,000x creator-cluster bootstrap CI vs. baseline and ML model. |
| 6 | Small effective `final_test` unseen sample (`17/30` creators) | Evaluation reporting | Report both `final_test` unseen-creator metrics (17 creators, 171 posts) and combined `final_test` metrics (162 creators, 1,401 posts) with 1,000x creator-cluster bootstrap CIs, plus disclose the 13 missing unseen creators and the single-date collection snapshot constraint honestly. |

## Recommended Execution Order (Awaiting Approval)
1. Save existing v1 artifacts untouched; create `scripts/influencer_intel_v2/` and `reports/influencer_intel_v2/`.
2. Fix the assertion hygiene and `h3` trend handling in v2 feature building.
3. Engineer L1-aligned, scale-free historical + causal format/text features and train v2 candidates + volatility-scaled/conformalized 80% intervals using **strictly `training` and `tuning`** (do not inspect `final_test` during model selection or hyperparameter search).
4. Once one v2 model is frozen by `tuning_mae` and `tuning` interval width/coverage, run a **single locked final evaluation** with 1,000x creator-cluster bootstrap CIs.
5. Run the 200-post prompted LLM baseline evaluation using `gemini-3-flash-preview`.
6. Re-run the read-only compliance audit and update all four reports with verified v2 results.
