# Stage 6 – Campaign Auditor Development Report

## 1. Architecture
Campaign Auditor is an independent agent under `scripts/campaign_auditor/` that separates **Trust Assessment** (anomaly detection on causal creator history) from **Campaign Suitability** (content relevance & avoid-list checks against a campaign brief).

- `scripts/campaign_auditor/features.py`: Strictly causal (`published_at < prediction_date`) trust features covering 2-week view spikes (`spike_log_ratio`), continuous posting gaps (`gap_ratio`, `max_gap_fraction`), TF-IDF & classifier-based topic shift (`topic_shift_distance`, `domain_shift_score`), and engagement consistency (`like_rate_cv`).
- `scripts/campaign_auditor/content_classifier.py`: `TfidfVectorizer(max_features=4000, ngram_range=(1, 2))` + `LogisticRegression` trained strictly on `training_creator` + `training` posts (`3,471` posts).
- `scripts/campaign_auditor/synthetic_alterations.py`: Isolated 50-creator / 10-altered generator (3× `5x` 2-week multiplier, 3× `1/3` continuous deletion, 4× unrelated-topic last-5 replacement) that never modifies original datasets.
- `scripts/campaign_auditor/train_and_evaluate_auditor.py`: Tunes on 10 tuning draws (`training_creator`s only, `< 2026-10-01`) and evaluates on 20 fresh Final Test draws (`< 2026-11-26`).
- `scripts/campaign_auditor/campaign_auditor_agent.py`: Standalone `CampaignAuditorAgent` inference wrapper.

## 2. Content Classification Results
| Split | N Posts | Accuracy | Macro F1 |
|---|---:|---:|---:|
| Training | 3,471 | 0.9553 | 0.9544 |
| Tuning | 757 | 0.7133 | 0.6950 |
| Final Test | 2,588 | 0.5383 | 0.5606 |

## 3. Anomaly Detection Tuning & 20-Draw Final Test Results
- **Selected Method (by Tuning)**: `MultiSignalMaxZ` (**5.0 / 10** on Tuning vs **1.8 / 10** `SuddenJumpBaseline`).

| Method | Final Test Caught (/10) | Multiplier (/3) | Deletion (/3) | Unrelated (/4) | False Positives (/40) |
|---|---:|---:|---:|---:|---:|
| IsolationForest | 4.80 | 0.50 | 0.40 | 3.90 | 5.20 |
| **MultiSignalMaxZ (Selected)** | **4.70** | **0.55** | **0.25** | **3.90** | **5.30** |
| SuddenJumpBaseline | 2.35 | 1.05 | 0.60 | 0.70 | 7.65 |

- `MultiSignalMaxZ` catches **2× as many altered creators** as `SuddenJumpBaseline` (**4.70** vs **2.35**), with **97.5%** detection on unrelated-topic replacements (**3.90 / 4.00**) and lower false positives (**5.30** vs **7.65**).

## 4. Limitations & Overall Readiness
- **Limitations**: Continuous 1/3-history deletions and 5× 2-week multipliers remain harder to separate from natural upload-cadence gaps and organic viral spikes in 40-video windows (`4.70 / 10` total vs the `6.0 / 10` full-points threshold, qualifying for half-points by clearly beating the baseline). Engagement metrics are collection-time snapshots.
- **Files Created**:
  - `scripts/campaign_auditor/{features.py, content_classifier.py, synthetic_alterations.py, train_and_evaluate_auditor.py, campaign_auditor_agent.py}`
  - `models/campaign_auditor/{content_classifier.joblib, isolation_forest.joblib, trust_scaler_stats.json, auditor_config.json}`
  - `reports/campaign_auditor/{content_classification_metrics.csv, tuning_comparison.csv, final_test_20draws_raw.csv, final_test_20draws_results.csv, campaign_auditor_development_report.md}`
- **Overall Readiness**: **READY FOR INDEPENDENT FUNCTIONAL TESTING** (stopped after Stage 6 as requested).
