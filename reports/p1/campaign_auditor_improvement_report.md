# P1-A Report — Campaign Auditor Reliability Improvements

**Status:** **PASS** *(`10/10` P1-A checks, `13/13` input-validation checks, classifier tuning accuracy `+3.97 pts`, macro-F1 `+4.93 pts`, real-creator engagement false-flag rate `2.3%`)*  
**Date:** 2026-12-30  
**Strict Data Discipline:** Model fitting used **training** (`< tuning_start`, non-unseen creators); model/threshold selection used **tuning** (`< final_test_start`, 10 draws `seed=101`). **Zero `final_test` access.**

---

## 1. Original Problems & Root Causes
1. **95% likes, constant `1234` comments, and `1% → 85%` like/view shift received `100.0 HIGH_TRUST`:** `like_rate_cv` was computed in `features.py` and stored in `trust_scaler_stats.json`, **but never used** in `campaign_auditor_agent.py`. No engagement-ratio magnitude or comment-count distribution checks existed.
2. **5× view spike scored `61.35` with `anomalies=["None"]`:** `z_spike = 1.564` sat below the hardcoded `2.0` explanation cutoff.
3. **Substring matching false positives (`"ai"` in `"said"`, `"ad"` in `"read"`):** `t in all_text` / `a in all_text` lacked word boundaries.
4. **Content classifier overfitting (`0.9553 → 0.5383` on historical audit):** Bigram `C=2.0` logistic regression memorized creator boilerplate phrases.

---

## 2. Files Changed & Backup
Backed up in `backups/p1_fixes_20261230/p1a_backup_manifest.json` (original `content_classifier.joblib` untouched!).
- [`scripts/campaign_auditor/features.py`](file:///C:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/scripts/campaign_auditor/features.py) — added causal `median_like_rate`, `max_like_rate`, `comment_count_cv`, `comment_unique_ratio`, `mean_comments` (never fills missing comments with zero).
- [`scripts/campaign_auditor/campaign_auditor_agent.py`](file:///C:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/scripts/campaign_auditor/campaign_auditor_agent.py) — added `_term_matches()` word-boundary regex, wired `like_rate_cv` + training-p99-grounded engagement-ratio and constant-comment checks, lowered spike/gap explanation cutoffs (`z_spike > 1.5`, `z_gap > 1.8`), prefers `content_classifier_p1.joblib`.
- [`scripts/campaign_auditor/train_p1_auditor.py`](file:///C:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/scripts/campaign_auditor/train_p1_auditor.py) — trains `models/campaign_auditor/content_classifier_p1.joblib` (`training` only) and updates `trust_scaler_stats.json` (training p99 bounds + `baseline_max_jump`).
- [`scripts/campaign_auditor/test_p1_auditor.py`](file:///C:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/scripts/campaign_auditor/test_p1_auditor.py) — permanent 10-scenario P1-A suite.

---

## 3. Baseline vs. Improved Evidence (Training & Tuning Only)

### Content Classifier (`training → tuning`, NO `final_test`)
| Model | Train Acc | Tuning Acc | Tuning Macro-F1 |
|---|---:|---:|---:|
| Original (`C=2.0`, bigrams) | 0.9553 | 0.7133 | 0.6950 |
| **P1-A (`content_classifier_p1.joblib`, unigram, stopwords, sublinear TF, `C=1.0`, balanced)** | 0.9677 | **0.7530 (+3.97 pts)** | **0.7443 (+4.93 pts)** |

### Anomaly-Detection Formula Selection (10 Tuning Draws, `seed=101`, `dev_creators`)
| Method | Caught / 10 | Mult / 3 | Del / 3 | Top / 4 | FP / 40 | Decision |
|---|---:|---:|---:|---:|---:|---|
| **`orig_MultiSignalMaxZ` (kept for base ranking)** | **5.0** | 0.7 | 0.4 | 3.9 | **5.0** | **KEPT** |
| `p1_MultiSignalEngagementZ` (noisy `z_eng` + `z_jump` blended) | 4.5 | 0.5 | 0.2 | 3.8 | 5.5 | **REJECTED** |
| `SuddenJumpBaseline` | 1.8 | 1.0 | 0.4 | 0.4 | 8.2 | Baseline |

*Scientific honesty:* Blending raw `baseline_max_jump` and `like_rate_cv` hurt tuning draws (`5.0 → 4.5`), so we **rejected** that blend and instead added **high-precision engagement-integrity checks** calibrated strictly above training 99th percentiles (`median_like_rate > 0.25` / `max_like_rate > 0.45`, `z_like_cv > 3.0`, `comment_cv == 0` or `< 0.05` & `unique_ratio <= 0.20`). On **130 real dev creators**, only **`3 / 130 (2.3%)`** triggered engagement flags!

### 10-Scenario Validation (`test_p1_auditor.py` — **`10 / 10 PASSED`**)
- Normal organic creator: **`100.0 HIGH_TRUST`**, `["None"]`
- 95% likes: **`15.34 LOW_TRUST`** *(was `100.0 HIGH_TRUST`!)*
- 5× spike: **`61.35 MODERATE_TRUST`**, `["Sudden 2-week view spike (z=1.56)"]` *(was `["None"]`!)*
- Constant `1234` comments: **`45.78 MODERATE_TRUST`**, `["Repetitive/constant comment counts ..."]` *(was `100.0 HIGH_TRUST`!)*
- `1% → 85%` like/view shift: **`28.65 LOW_TRUST`**, `["Abnormally high like-to-view ratio ..."]` *(was `100.0 HIGH_TRUST`!)*
- Missing description & comments: **`100.0 HIGH_TRUST`**, `comment_count_cv=None`
- `< 6` posts (`n=4`): `ValueError` raised
- `"ai"` in `"said"`, `"ad"` in `"read"`: `topic_matches=[]`, `avoid_hits=[]` *(fixed!)*
- Real `"AI"` & `"gambling"`: `topic_matches=["ai"]`, `avoid_hits=["gambling"]`
- Combined signals: **`0.26 LOW_TRUST`** with 4 accurate anomaly explanations
- Existing `test_input_validation_fixes.py`: **`13 / 13 PASSED`**

---

## 4. Remaining Weaknesses & Key Hand-Off to P1-B
- **`LOW_TRUST_LT35 = 28 / 130 (21.5%)`** on real unaltered development creators (`< final_test_start`) — driven primarily by the strict `domain_shift_score` IQR (`0.0242`), which turns small normal topic drifts into massive z-scores (`z > 15`!), explaining why `Full Planner` trails `PlannerBaseline` by `-14.23%` on `tuning` (investigated next in **P1-B**!).
- Comment-text spam detection remains unsupported because YouTube API collection stores aggregate `commentCount` only.
- Original `models/campaign_auditor/content_classifier.joblib` and frozen v1/v2 artifacts remain untouched.
