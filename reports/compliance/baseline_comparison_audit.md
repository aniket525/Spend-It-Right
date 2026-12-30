# Baseline Comparison Audit — Spend It Right (IITG EnCode Live2.ai 2027)

**Audit mode:** Read-only (no models retrained, no parameters tuned, no existing reports overwritten).  
**Evidence sources:**
- [`reports/compliance/audit_metrics_evidence.json`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/reports/compliance/audit_metrics_evidence.json)
- [`reports/influencer_intel/evaluation_metrics.csv`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/reports/influencer_intel/evaluation_metrics.csv)
- [`reports/influencer_intel/tuning_model_comparison.csv`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/reports/influencer_intel/tuning_model_comparison.csv)
- [`reports/influencer_intel/feature_importance.csv`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/reports/influencer_intel/feature_importance.csv)
- [`models/influencer_intel/model_config.json`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/models/influencer_intel/model_config.json)

## Overall Verdict: **FAIL** — **REQUIRES RETRAINING** & **REQUIRES NEW EVALUATION**

The current frozen Influencer Intel model (`RidgeRegression`, `alpha=10.0`) **does NOT demonstrate statistically significant improvement** over the official usual-result baseline (`predict = 0`) on any split, **underperforms** the baseline on `final_test` overall and on `unseen_creators` with latest-3 history, produces a **wider** 80% prediction interval than the baseline, and has an **unexecuted** prompted LLM baseline.

## 1. Tuning Model Selection History (Read-Only Reference)

From [`reports/influencer_intel/tuning_model_comparison.csv`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/reports/influencer_intel/tuning_model_comparison.csv):

| Model | Training MAE | Tuning MAE | Selected? |
|---|---:|---:|---|
| `RidgeRegression` (`alpha=10.0`) | 0.81429 | 0.84521 | **Yes** |
| `RandomForest` | 0.71769 | 0.84674 | No |
| `HistGradientBoosting` | 0.62710 | 0.84992 | No |
| `UsualResultBaseline(0)` | 0.84602 | 0.85769 | Baseline |

All tree models severely overfit `training` (`0.718`/`0.627` vs. `0.847`/`0.850` tuning), while `RidgeRegression` achieved only a marginal `0.01247` (`1.454%`) tuning improvement before failing to hold up on `final_test`.

## 2. MAE & 1,000-Repetition Creator-Cluster Bootstrap 95% CI

Bootstrap resamples **creators (`channel_id`)**, not individual posts (`n_boot = 1,000`, `seed = 42`).  
Improvement is defined as `baseline_MAE - model_MAE` (positive = model better; negative = model worse).

| Slice | Posts | Creators | Baseline MAE | Model MAE | Improvement (`base - mod`) | % Improvement | 95% Bootstrap CI | Strictly > 0? | Status |
|---|---:|---:|---:|---:|---:|---:|---|---|---|
| Tuning (`training_creators`) | 453 | 79 | 0.85769 | 0.84521 | +0.01247 | +1.454% | `[-0.01662, +0.04396]` | **No** | **FAIL** |
| Final Test (`training_creators`) | 1,230 | 145 | 0.91175 | 0.91354 | -0.00179 | -0.196% | `[-0.03151, +0.02828]` | **No** | **FAIL** |
| Final Test (`unseen_creators`, all history) | 171 | 17 | 0.86697 | 0.86416 | +0.00282 | +0.325% | `[-0.04802, +0.05436]` | **No** | **FAIL** |
| Final Test (`unseen_creators`, latest 3 posts) | 171 | 17 | 0.86697 | 0.88353 | -0.01656 | -1.910% | `[-0.04512, +0.01162]` | **No** | **FAIL** |
| **Final Test (combined)** | **1,401** | **162** | **0.90629** | **0.90751** | **-0.00122** | **-0.135%** | **`[-0.02952, +0.02964]`** | **No** | **FAIL** |

*(Reference — Training split `training_creators`: `n=2,100`, `104` creators, `baseline_mae=0.84602`, `model_mae=0.81429`, improvement `+0.03173` — in-sample only, not a generalization test.)*

### Alternate Unseen Latest-3 Target Check (Read-Only Diagnostic)
If `usual_views` itself were computed from only the latest 3 eligible earlier posts (instead of 10):
- `baseline_mae`: **0.89287**
- `model_mae`: **0.90485** (model worse by **+0.01198**)

## 3. 80% Prediction Interval Coverage & Width Comparison

Required coverage band: **75%–85%**.  
Model offsets calibrated on tuning residuals (`n=453`): `q10_residual = -1.092186`, `q90_residual = +1.731663` (width = **2.8238**).  
Baseline offsets calibrated on training target (`n=2,100`): `q10 = -1.395438`, `q90 = +1.259244` (width = **2.6547**).

| Slice | Model 80% Coverage | Baseline 80% Coverage | Coverage in 75%–85%? | Model Width | Baseline Width | Narrower than Baseline? |
|---|---:|---:|---|---:|---:|---|
| Tuning (`training_creators`) | 79.69% | 78.37% | **PASS** | 2.8238 | 2.6547 | **FAIL** (+6.37% wider) |
| Final Test (`training_creators`) | 77.56% | 79.02% | **PASS** | 2.8238 | 2.6547 | **FAIL** (+6.37% wider) |
| Final Test (`unseen_creators`, all history) | 78.95% | 80.12% | **PASS** | 2.8238 | 2.6547 | **FAIL** (+6.37% wider) |
| Final Test (`unseen_creators`, latest 3 posts) | 76.61% | 80.12% | **PASS** | 2.8238 | 2.6547 | **FAIL** (+6.37% wider) |
| Final Test (combined) | 77.73% | 79.16% | **PASS** | 2.8238 | 2.6547 | **FAIL** (+6.37% wider) |

- **Coverage verdict:** **PASS** (all slices fall inside `[75%, 85%]`).
- **Width verdict:** **FAIL** — the model interval (`2.8238`) is **0.1691 wider (+6.37%)** than the baseline interval (`2.6547`) because the tuning residual set (`n=453`) had a heavy right tail (`+1.7317`), while the baseline interval was fit on the larger training distribution (`n=2,100`).

## 4. Prompted LLM Baseline Audit

| Check | Status | Details |
|---|---|---|
| Sample CSV exists | **PASS** | [`data/processed/influencer_intel_llm_baseline_sample.csv`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/data/processed/influencer_intel_llm_baseline_sample.csv) — 200 rows (`100` `training_creator` + `100` `unseen_creator` from `final_test`). |
| Prompt template exists | **PASS** | [`reports/influencer_intel/llm_baseline_prompt_template.txt`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/reports/influencer_intel/llm_baseline_prompt_template.txt). |
| LLM predictions executed & scored | **NOT VERIFIED** | Columns are `sample_id, video_id, creator_split, domain, prediction_date, caption, earlier_10_views, usual_views, actual_views, actual_target`. No prediction column or scored output file exists. |

## 5. Root-Cause Diagnosis for Weak Generalization

From [`reports/influencer_intel/feature_importance.csv`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/reports/influencer_intel/feature_importance.csv) (tuning permutation importance):
1. **Collinear `log_median` vs. `log_mean` cancellation:** `hist_log_median_views` (`+0.562505`) and `hist_log_mean_views` (`+0.447184`) dominate the linear model with opposite signs—essentially estimating historical view skewness indirectly via two massive opposing weights, which destabilizes on distribution shift and breaks down when history shrinks to 3 posts.
2. **Loss–metric mismatch:** `Ridge(alpha=10.0)` optimizes **L2 (MSE)** loss, whereas the competition evaluates **MAE (L1)** on a heavy-tailed log-ratio target.
3. **Missing strong domain/content/format signals:** Current features omit Shorts-vs-long-form format indicators (`duration_seconds` alone has negative permutation importance `-0.000611` on linear regression), creator-relative duration ratios, title/caption text embeddings or keyword flags (hashtags, question marks, numbers, CAPS), historical volatility/skewness features engineered explicitly, and temporal seasonality/recency ratios.
4. **No heteroscedastic uncertainty modeling:** Constant global residual quantiles (`±[1.09, 1.73]`) ignore `hist_log_std_views` (creator volatility), yielding a wider global interval than the baseline.
