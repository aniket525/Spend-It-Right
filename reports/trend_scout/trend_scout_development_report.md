# Stage 5 – Trend Scout Development Report

## 1. Architecture
Trend Scout is an independent time-series topic-growth forecasting agent built in `scripts/trend_scout/` using the 65 frozen topics from Stage 3B (`models/trend_scout/frozen_topics.csv`) and strictly causal publication timestamps (`published_at`) from `data/processed/processed_videos.csv`.

- **Topic Mapper** (`scripts/trend_scout/topic_mapper.py`): Loads the 65 frozen topics (12 domains, 38 curated keyword groups, 15 recurring historical tags/terms) and deterministically maps posts (multi-label allowed).
- **Training & Evaluation** (`scripts/trend_scout/train_and_evaluate_trend_scout.py`): Evaluates 4 forecasting methods + the official Last-Month Fastest Growers baseline on 5 Tuning dates (`2026-08-06` to `2026-09-03`) and 5 Final Test dates (`2026-10-01` to `2026-10-29`).
- **Standalone Inference Wrapper** (`scripts/trend_scout/trend_scout_agent.py`): Accepts a `prediction_date`, restricts data strictly to `published_at < prediction_date`, identifies eligible topics (`>= 10` posts in previous 8 weeks), ranks the top 10 by predicted growth, and returns evidence-based explanations.

## 2. Frozen Topic Validation & Dataset Readiness
- **Frozen topics**: **65** (all definitions preserved verbatim from Stage 3B).
- **Eligibility across the 5 Final Test dates**: **57** (`2026-10-01`), **56** (`2026-10-08`), **60** (`2026-10-15`), **61** (`2026-10-22`), **62** (`2026-10-29`) — all `>= 50` required topics.
- **Temporal & snapshot limitation**: Engagement metrics (`views`, `likes`, `comments`) are collection-time snapshots, so Trend Scout forecasts **topic post-volume growth** exclusively from `published_at` and frozen topic definitions.

## 3. Models Tested & Selection (Strictly by Tuning)
Official competition metric: average number of predicted Top-10 topics appearing in the actual fastest-growing 20% across 5 dates, using `Growth = (posts_next_4w + 5) / (posts_prev_4w + 5)`.

| Model | Tuning Avg Hits@10 | Tuning Hits per Date | Final Test Avg Hits@10 | Final Test Hits per Date |
|---|---:|---|---:|---|
| **HistoricalAverage (Selected)** | **4.8** | `[3, 5, 5, 5, 6]` | **2.8** | `[2, 3, 3, 3, 3]` |
| ExponentialSmoothing | 4.2 | `[3, 7, 3, 4, 4]` | 3.4 | `[3, 2, 5, 5, 2]` |
| MovingAverage | 4.0 | `[4, 3, 3, 5, 5]` | 4.0 | `[5, 5, 3, 3, 4]` |
| RidgeTimeSeries | 4.0 | `[3, 4, 3, 3, 7]` | 3.2 | `[2, 3, 4, 3, 4]` |
| LastMonthFastestBaseline | 0.4 | `[1, 1, 0, 0, 0]` | 1.2 | `[0, 1, 2, 2, 1]` |
| Random Choice Baseline | 2.0 | — | 2.0 | — |

- **Selected model**: `HistoricalAverage` (highest Tuning score: **4.8 / 10**).
- **Final Test performance**: `HistoricalAverage` scores **2.8 / 10**, beating both `LastMonthFastestBaseline` (**1.2 / 10**) and `Random Choice` (**2.0 / 10**). (Note: `MovingAverage`, `ExponentialSmoothing`, and `RidgeTimeSeries` also beat both baselines on Final Test, scoring `4.0`, `3.4`, and `3.2` respectively, but `HistoricalAverage` is retained honestly because model selection was locked to Tuning.)

## 4. Files Created
- `scripts/trend_scout/topic_mapper.py`
- `scripts/trend_scout/train_and_evaluate_trend_scout.py`
- `scripts/trend_scout/trend_scout_agent.py`
- `models/trend_scout/frozen_topics.csv`
- `models/trend_scout/model_config.json`
- `models/trend_scout/trend_scout_ridge_model.joblib`
- `reports/trend_scout/tuning_model_comparison.csv`
- `reports/trend_scout/final_test_5dates_evaluation.csv`
- `reports/trend_scout/evaluation_metrics.csv`
- `reports/trend_scout/trend_scout_development_report.md`

## 5. Overall Readiness
**READY FOR INDEPENDENT FUNCTIONAL TESTING** (all 5 Final Test dates pass `>= 50` eligible topics, strict causality is enforced, and the selected model beats both required competition baselines).
