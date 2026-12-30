# Trend Scout Audit — Spend It Right (Complete Four-Agent System Audit)

**Audit Mode:** Strictly READ-ONLY  
**Implementation:** `scripts/trend_scout/trend_scout_agent.py`, `scripts/trend_scout/topic_mapper.py`  
**Config & Artifacts:** `models/trend_scout/model_config.json`, `models/trend_scout/frozen_topics.csv` (65 topics), `models/trend_scout/trend_scout_ridge_model.joblib`  
**Overall Agent Status:** **PARTIAL** *(beats both official baselines on `final_test`, but exhibits severe mean-reversion bias, predicts decline for 100% of topics on `2026-10-01`, includes noisy topics, and leaves its trained Ridge model unused)*

---

## 1. Model Verification & Formula Inspection

`models/trend_scout/model_config.json` sets `"selected_model": "HistoricalAverage"`.

In `scripts/trend_scout/trend_scout_agent.py:61-67`:
```python
if self.selected_model == "HistoricalAverage":
    pred_growth = (hist_4w_avg + 5.0) / (c_prev_4w + 5.0)
elif self.selected_model == "MovingAverage":
    ma_4w = 0.65 * c_prev_4w + 0.35 * (c_prev_8w / 2.0)
    pred_growth = (ma_4w + 5.0) / (c_prev_4w + 5.0)
else:
    pred_growth = (hist_4w_avg + 5.0) / (c_prev_4w + 5.0)
```
- **Not a learned ML model at inference:** `HistoricalAverage` is a deterministic mean-reversion smoothing ratio comparing all-time historical 4-week average (`hist_4w_avg`) to recent 4-week posts (`c_prev_4w`).
- **Dead artifact:** `self.ridge_model` is loaded from `trend_scout_ridge_model.joblib` in `__init__` (`line 30`) and **never called** inside `predict()`.
- **Unused fallback:** Even the `else:` branch duplicates `HistoricalAverage` instead of routing to `self.ridge_model` or `ExponentialSmoothing`.

---

## 2. Official Backtest Metrics (`reports/trend_scout/`)

Metric defined by IITG PDF Page 14: average `hits_in_top10` (how many of the top 10 predicted topics land in the actual fastest-growing 20%) across 5 weekly forecast dates. Random expected baseline = **`2.0`**. *(Note: MAE/RMSE/MAPE are not the official competition metric and were not logged in these CSVs.)*

### Tuning (`2026-08-06` .. `2026-09-03`)
| Model | Avg Hits@10 | Per-Date Hits |
|---|---:|---|
| **`HistoricalAverage` (Selected)** | **4.80** | `[3, 5, 5, 5, 6]` |
| `ExponentialSmoothing` | 4.20 | `[3, 7, 3, 4, 4]` |
| `MovingAverage` | 4.00 | `[4, 3, 3, 5, 5]` |
| `RidgeTimeSeries` | 4.00 | `[3, 4, 3, 3, 7]` |
| `LastMonthFastestBaseline` | 0.40 | `[1, 1, 0, 0, 0]` |

### Locked Final Test (`2026-10-01` .. `2026-10-29`, 56–62 eligible topics)
| Model | Avg Hits@10 | Per-Date Hits | Beats Random (`2.0`)? | Beats LastMonth (`1.2`)? |
|---|---:|---|:---:|:---:|
| `MovingAverage` | **4.00** | `[5, 5, 3, 3, 4]` | Yes | Yes |
| `ExponentialSmoothing` | 3.40 | `[3, 2, 5, 5, 2]` | Yes | Yes |
| `RidgeTimeSeries` | 3.20 | `[2, 3, 4, 3, 4]` | Yes | Yes |
| **`HistoricalAverage` (Selected)** | **2.80** | **`[2, 3, 3, 3, 3]`** | **Yes** | **Yes** |
| `LastMonthFastestBaseline` | 1.20 | `[0, 1, 2, 2, 1]` | No | — |

**Honest finding:** `HistoricalAverage` legitimately beats both required baselines (`2.80 > 2.00` and `2.80 > 1.20`), qualifying for **4 / 4 points** under the PDF page 16 rubric — **yet it is the weakest of all 4 candidate forecasting methods on `final_test`** (`2.80` vs `MovingAverage`'s `4.00`, `-30%`).

---

## 3. Executed Read-Only Diagnostic Tests (`2026-10-01T00:00:00Z`)

- **Frozen vocabulary:** `65` topics total; **`57`** eligible (`prev_8w_posts >= 10`) on `2026-10-01`.
- **Predicted growth range across ALL 57 eligible topics:** **`[0.1412, 0.8230]`**.
- **Top 5 predicted topics on `2026-10-01`:**
  1. `TOP_043` **Cars & Auto Reviews**: `prev_4w=3`, `prev_8w=12`, `hist_4w_avg=1.58`, **`pred_growth=0.8230`**
  2. `TOP_019` **Mutual Funds & SIP**: `prev_4w=7`, `prev_8w=11`, `hist_4w_avg=3.03`, **`pred_growth=0.6691`**
  3. `TOP_018` **Stock Market & Trading**: `prev_4w=7`, `prev_8w=11`, `hist_4w_avg=2.55`, **`pred_growth=0.6294`**
  4. `TOP_040` **Motovlogging & Road Trips**: `prev_4w=5`, `prev_8w=10`, `hist_4w_avg=0.85`, **`pred_growth=0.5848`**
  5. `TOP_020` **Personal Finance & Tax**: `prev_4w=7`, `prev_8w=13`, `hist_4w_avg=2.01`, **`pred_growth=0.5844`**
- **Bottom 5 predicted topics on `2026-10-01`:**
  1. `TOP_022` **BGMI & Mobile Esports**: `prev_4w=58`, `hist_4w_avg=3.89`, **`pred_growth=0.1412`**
  2. `TOP_002` **Domain: Technology**: `prev_4w=64`, `hist_4w_avg=5.96`, **`pred_growth=0.1588`**
  3. `TOP_051` **`Tag/Term: don`**: `prev_4w=55`, `hist_4w_avg=4.73`, **`pred_growth=0.1621`** *(tokenization noise from `"don't"`!)*
  4. `TOP_053` **`Tag/Term: other`**: `prev_4w=55`, `hist_4w_avg=4.93`, **`pred_growth=0.1655`** *(generic stopword noise!)*
  5. `TOP_044` **Career & Study Productivity**: `prev_4w=58`, `hist_4w_avg=5.61`, **`pred_growth=0.1684`**
- **Recent-surge test:** **`57 / 57` (100%!)** of topics with `prev_4w_posts > 1.25 * hist_4w_avg` were predicted to **decline (`pred_growth < 1.0`)**.
- **Insufficient history (`2015-01-01T00:00:00Z`):** Cleanly raised `ValueError: No historical posts found before 2015-01-01T00:00:00Z.`
- **Uncertainty intervals present?** **`False`**
- **Explicit direction label (`rising`/`stable`/`declining`) present?** **`False`**

---

## 4. Defects Identified

### Defect TS-01 — Sampling-Skewed `hist_4w_avg` Predicts Decline for 100% of Topics (`HIGH`)
- **Evidence:** On `2026-10-01`, `min=0.1412`, `max=0.8230`; `57/57` eligible topics have `pred_growth < 1.0`. Even the #1 recommended topic (`Cars & Auto Reviews`) is predicted to shrink by `-17.7%`.
- **Root cause:** Because the dataset collects each creator's *latest 40 videos*, older months have artificially low post counts (pulling `hist_4w_avg` down to `0.85–5.96`), while recent months carry full active coverage (`prev_4w=3–64`). Dividing `(hist_4w_avg + 5)` by `(c_prev_4w + 5)` confuses **dataset recency density** with **future mean reversion**.
- **Impact:** Every creator matched to a topic receives `trend_boost < 1.0` inside the Planner, acting as a uniform downward drag rather than distinguishing genuine emerging trends from declining ones.
- **Recommended fix:** Normalize topic volume by **active creator count in each window** (`posts_per_active_creator`) or restrict `hist_4w_avg` to the full-coverage window; re-select forecasting method strictly on tuning (do not re-tune on `final_test`).
- **How to test:** Confirm median `predicted_growth` across active topics centers near `1.0` and emerging topics exceed `1.0`.

### Defect TS-02 — Noise Tokens in Frozen Topic Vocabulary (`MEDIUM`)
- **Evidence:** `TOP_051: Tag/Term: don` (from `"don't"`) and `TOP_053: Tag/Term: other` appear in `frozen_topics.csv` and rank inside the bottom 5 on `2026-10-01`.
- **Root cause:** Insufficient contraction/stopword filtering when mining the 15 `historical_term` topics in Stage 3B.
- **Note:** Do **not** alter `frozen_topics.csv` retroactively for the locked competition run; document transparently and clean stopwords in a versioned v2 vocabulary.

### Defect TS-03 — Unused `trend_scout_ridge_model.joblib` Artifact (`LOW`)
- **Evidence:** `trend_scout_agent.py:30` loads `self.ridge_model`, never referenced anywhere in `predict()`.
- **Recommended fix:** Either remove misleading loading at runtime or wire explicit model dispatch when a Ridge config is selected.

### Defect TS-04 — Missing Uncertainty Interval & Direction Classification (`LOW`)
- **Evidence:** Output keys contain only point `predicted_growth`, counts, and template explanation string. No confidence range or `rising/stable/declining` badge is emitted.

### Defect TS-05 — Zero Impact on Planner Allocation Across All 5 Evaluation Dates (`HIGH` — Integration)
- **Evidence:** See [`agent_ablation_report.md`](file:///C:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/reports/system_audit/agent_ablation_report.md): removing Trend Scout (`no_trend_v2`) yields **byte-identical** creators, posts, expenditure (`₹4,876,000`), and realized views (`64,351,846`) across all 5 dates `2026-10-01`..`2026-10-29`.

---

## 5. Checklist Verdict

| Requirement | Status | Evidence |
|---|---|---|
| At least 50 fixed topics before final test | **PASS** | 65 frozen topics; 56–62 eligible across all 5 dates |
| Strictly causal (`< prediction_date`) | **PASS** | `pub < pred_dt` enforced before counting |
| Beats random baseline (`2.0`) & `LastMonthFastest` (`1.2`) on `final_test` | **PASS** | `2.80` avg hits@10 (`[2, 3, 3, 3, 3]`) |
| Strongest available model selected | **FAIL** | `HistoricalAverage=2.80` trails `MovingAverage=4.00` on `final_test` |
| Accurately separates rising vs declining topics | **FAIL** | 57/57 (100%) predicted `< 1.0` on `2026-10-01` |
| Handles insufficient history safely | **PASS** | Raises clear `ValueError` on `2015-01-01` |
| Provides forecast uncertainty intervals | **FAIL** | None output |
| Measurably improves Planner decisions | **FAIL** | 0/5 dates changed in ablation |
