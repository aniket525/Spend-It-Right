# Campaign Auditor Audit — Spend It Right (Complete Four-Agent System Audit)

**Audit Mode:** Strictly READ-ONLY  
**Implementation:** `scripts/campaign_auditor/campaign_auditor_agent.py`, `scripts/campaign_auditor/features.py`  
**Artifacts:** `models/campaign_auditor/{auditor_config.json, content_classifier.joblib, trust_scaler_stats.json, isolation_forest.joblib (UNUSED)}`  
**Overall Agent Status:** **PARTIAL** *(catches `4.70 / 10` > baseline `2.35 / 10` for half points `2 / 4`, but fails to catch 5× spikes and deletions as well as the baseline, completely ignores `like_rate_cv`, has zero repetitive-comment or engagement-ratio anomaly checks, suffers substring false positives, and shows a 41.7-point content classifier train→test drop)*

---

## 1. Official 20-Draw Synthetic Evaluation & Content Classifier Metrics

From `reports/campaign_auditor/final_test_20draws_results.csv` (20 draws, 50 creators, 10 altered per draw: 3 `multiplier_5x`, 3 `continuous_delete`, 4 `unrelated_replace`):

| Method | Total Caught / 10 | Multiplier / 3 | Deletion / 3 | Unrelated / 4 | False Positives / 40 |
|---|---:|---:|---:|---:|---:|
| `IsolationForest` (unused at runtime) | 4.80 | 0.50 | 0.40 | 3.90 | 5.20 |
| **`MultiSignalMaxZ` (Selected)** | **4.70** | **0.55** | **0.25** | **3.90** | **5.30** |
| `SuddenJumpBaseline` | 2.35 | **1.05** | **0.60** | 0.70 | 7.65 |

**Critical observation:** Nearly **83% (`3.90 / 4.70`)** of `MultiSignalMaxZ`'s total catches come from `unrelated_replace`. On **`multiplier_5x`** (`0.55` vs `1.05`) and **`continuous_delete`** (`0.25` vs `0.60`), it performs **worse** than the simple `SuddenJumpBaseline`! Official rubric score (PDF page 16): **`2 / 4` (half points)** — beats baseline (`4.70 > 2.35`) but falls short of `>= 6 / 10`.

### Content Classifier (`reports/campaign_auditor/content_classification_metrics.csv`)
| Split | Posts | Accuracy | Macro-F1 |
|---|---:|---:|---:|
| Training | 3,471 | 0.9553 | 0.9544 |
| Tuning | 757 | 0.7133 | 0.6950 |
| **Final Test** | **2,588** | **0.5383** | **0.5606** |

Massive **-41.70 percentage point** generalization drop from training to final test (severe overfitting).

---

## 2. Executed Read-Only Synthetic Creator Audit Suite (9 Tests)

Executed directly against `CampaignAuditorAgent.audit()` (`2026-10-01T00:00:00Z`):

| Test Scenario | Trust Score | Category | Anomalies Flagged | Suitable? | Verdict |
|---|---:|---|---|:---:|:---:|
| **(a) Normal organic creator** (5% likes, 0.5% comments) | `100.0` | `HIGH_TRUST` | `["None"]` | `True` | **PASS** |
| **(b) Unusually high engagement** (95% likes, 25% comments!) | **`100.0`** | **`HIGH_TRUST`** | **`["None"]`** | `True` | **FAIL** |
| **(c) Sudden 5× spike on last 5 posts** | `61.35` | `MODERATE_TRUST` | **`["None"]`** (`z_spike=1.564`) | `True` | **PARTIAL** |
| **(d) Repetitive constant comments** (`1234` on all 24 posts) | **`100.0`** | **`HIGH_TRUST`** | **`["None"]`** | `True` | **FAIL** |
| **(e) Unusual like/view ratio shift** (`1% → 85%` on half of posts) | **`100.0`** | **`HIGH_TRUST`** | **`["None"]`** | `True` | **FAIL** |
| **(f) Insufficient history** (`4` posts `< 6`) | — | — | `ValueError: 4 posts (need >= 6)` | — | **PASS** |
| **(g1) Missing `likes` (`None`)** | — | — | `ValueError: missing or invalid likes: None` | — | **PASS** |
| **(g2) Missing `description` & `comments`** | `100.0` | `HIGH_TRUST` | `["None"]` | `True` | **PASS** |
| **(h) Substring check** (`"ai"` in `"said"`, `"ad"` in `"read"`) | — | — | — | **`topic=["ai"], avoid=["ad"]`** | **FAIL** |

- **Additional check — Combined High-Risk Synthetic Creator (Scenario 5: 8× spike + cooking swap):** `trust_score = 0.03` (`LOW_TRUST`), flagged both spike (`z=2.32`) and domain shift (`z=26.01`), excluded pre-MILP (**PASS**).

---

## 3. Defects Identified

### Defect CA-01 — `like_rate_cv` Is Dead Code at Inference (`HIGH`)
- **Evidence:** `features.py:92` computes `like_rate_cv` and `auditor_config.json:9` lists it in `trust_features`, yet `campaign_auditor_agent.py:86-99` computes z-scores only for `spike_log_ratio`, `gap_ratio`/`max_gap_fraction`, and `topic_shift_distance`/`domain_shift_score`. Test **(e)** (`1% → 85%` like/view shift) scored `100.0 HIGH_TRUST` with `z = 0.0` across all three signals.
- **Root cause:** Feature omitted from `z_spike`/`z_gap`/`z_topic` and `composite_anomaly` formulas.
- **Recommended fix:** Add an explicit `z_like_rate` term (calibrated strictly on training creators) into `composite_anomaly` and anomaly descriptions; re-evaluate on the 20 draws.
- **How to test:** Confirm Test **(b)** and Test **(e)** drop trust score and emit explicit engagement-ratio anomalies.

### Defect CA-02 — Zero Repetitive-Comment / Engagement-Ratio Anomaly Detection (`HIGH`)
- **Evidence:** Test **(b)** (95% likes/25% comments) and Test **(d)** (exact `1234` comments on every post) both returned `100.0 HIGH_TRUST`, `["None"]`. No comment-text data is collected in the YouTube dataset, and comment counts are not inspected by `features.py` at all.
- **Recommended fix:** Add a comment-count variance/ratio check for numeric anomalies (Test `d`) AND document plainly that comment-text spam detection is unsupported because the dataset stores aggregate `commentCount` only.

### Defect CA-03 — Weak Spike & Deletion Recall vs Baseline (`HIGH`)
- **Evidence:** On the 20 final-test draws, `MultiSignalMaxZ` catches only `0.55 / 3` multipliers (vs baseline `1.05 / 3`) and `0.25 / 3` deletions (vs baseline `0.60 / 3`). Even our synthetic Test **(c)** (5× spike on last 5 posts) gave `z_spike = 1.564` — below the `2.0` flag threshold, emitting `anomalies = ["None"]`.
- **Root cause:** Robust median/IQR scaling across all creators makes `spike_log_ratio` variance wide enough that legitimate 5× 2-week spikes sit below `z = 2.0`.
- **Recommended fix:** Incorporate `baseline_max_jump` (already computed in `features.py:39` and unused!) and inspect absolute/relative gap thresholds on `tuning` draws to push total recall `>= 6 / 10`.

### Defect CA-04 — Substring False Positives in Suitability & Avoid Matching (`MEDIUM`)
- **Evidence:** Test **(h)** matched topic `"ai"` inside `"said"` and avoid term `"ad"` inside `"read"` (`campaign_auditor_agent.py:127-128`; same bug in `eligibility.py:60-61`).
- **Recommended fix:** Replace `t in all_text` with word-boundary regex (`\b...\b`).

### Defect CA-05 — Unused `isolation_forest.joblib` Artifact (`LOW`)
- **Evidence:** `models/campaign_auditor/isolation_forest.joblib` exists on disk (`has_isolation_forest_attr == False`). Never loaded by `CampaignAuditorAgent`.

### Defect CA-06 — Severe Content Classifier Train→Test Overfitting (`MEDIUM`)
- **Evidence:** Training `0.9553` → Final Test `0.5383` (`macro_f1 = 0.5606`). Weakens `domain_shift_score` reliability on unseen/later creators.

### Defect CA-07 — Internal `.fillna(0)` in `features.py:29-30` (`LOW` — Latent)
- Guarded today when invoked via `audit()`, which validates upfront; latent hazard if `compute_creator_trust_features()` is called directly.

### Defect CA-08 — Missing `recommended_precautions` / `missing_information` Output Fields (`LOW`)
- Output dict provides `trust_assessment` and `campaign_suitability`, without actionable risk-mitigation steps or explicit missing-data disclosures (e.g., `"comments unavailable"`).

---

## 4. Checklist Verdict

| Requirement | Status | Evidence |
|---|---|---|
| Strictly causal (`< prediction_date`) & input validation | **PASS** | Rejects `< 6` posts, missing/negative/non-numeric views & likes |
| Beats `SuddenJumpBaseline` on 20 draws | **PASS** | `4.70` vs `2.35` (**half points: 2 / 4**) |
| Catches `>= 6 / 10` altered creators on average | **FAIL** | `4.70 / 10` (short by `1.30`) |
| Detects unusually high engagement / like-view ratio anomalies | **FAIL** | Scored `100.0 HIGH_TRUST` on tests (b) & (e) |
| Detects repetitive comments | **FAIL** | Scored `100.0 HIGH_TRUST` on test (d); no comment text available |
| Detects sudden 5× spikes clearly | **PARTIAL** | Trust dropped to `61.35`, but `anomalies = ["None"]` |
| Word-boundary topic & avoid matching | **FAIL** | `"ai"` matched `"said"`, `"ad"` matched `"read"` |
| Content classifier generalizes reliably | **FAIL** | Final-test accuracy `0.5383` vs train `0.9553` |
