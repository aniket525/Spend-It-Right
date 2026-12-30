# EnCode 2027 – Spend It Right: Competition Compliance & Evaluation Setup Report

## 1. Minimum Data Requirements Check (PDF Page 6)
- **At least 300 creators**: **PASS** (`300` unique creators)
- **At least 40 posts per creator**: **PASS** (`40` videos for all `300/300` creators, `12,000` total)
- **Data covering at least 12 months**: **PASS (Overall)** / **PARTIAL (Per-Creator)**
  - Overall dataset span: `2017-12-09T15:21:22+00:00` to `2026-12-26T15:30:37+00:00` (**3304 days** / ~9.05 years).
  - Individual creators spanning `>= 365` days across their 40 videos: **64 / 300** (21.33%). The PDF requires the dataset to cover at least 12 months; however, high-frequency uploaders only have recent weeks/months in their latest 40 posts, which limits their Training-split history.
- **Date, caption/title, and result metric for every post**: **PASS** (`0` missing `published_at`, `0` missing `title`, `0` missing `views`, `0` missing `likes`)
- **Follower count per creator (one snapshot)**: **PASS** (`0` missing `subscribers`)
- **At least 3 of 5 follower price bands**: **PASS** (**5 / 5** bands represented: {'1,000,000+ (INR 300,000)': 97, '50,000-249,999 (INR 40,000)': 82, '10,000-49,999 (INR 12,000)': 71, '250,000-999,999 (INR 120,000)': 47, 'Under 10,000 (INR 5,000)': 3})

## 2. Exact Competition Date Splits (PDF Page 12, Rule 2)
- Collection snapshot date: `2026-12-26` (single-date snapshot rule applies: count back from **30 days** before collection).
- **30-day immature-post buffer (excluded from test)**: `2026-11-26` to `2026-12-26` (4900 posts)
- **Final Test (last 8 weeks)**: `2026-10-01` to `2026-11-26` (**2588** posts)
- **Tuning (8 weeks before final test)**: `2026-08-06` to `2026-10-01` (**801** posts)
- **Training (everything earlier)**: `< 2026-08-06` (**3711** posts)

## 3. Unseen Creator Split (PDF Page 12, Rule 3)
- Randomly selected **10%** (**30 / 300** creators) with `RANDOM_SEED = 42`.
- Saved to `reports/compliance/unseen_creators.csv` and excluded from Training and Tuning.

## 4. Influencer Intel Audit (PDF Pages 12–13)
- **Primary result metric**: `views` (0 missing values across all 12,000 videos).
- **Target constructability**: `log((views + 1) / (usual_views + 1))` is **PASS** whenever a post has `>= 10` eligible earlier posts (`published_at <= prediction_date - 7 days`).
- **Final Test eligible posts (`>= 10` earlier posts with 7-day lag)**:
  - Training creators: **1230 / 2247** final-test posts qualify.
  - Unseen creators: **171 / 341** final-test posts qualify (`>= 3` earlier posts: **242 / 341**).
- **Tuning eligible posts (`>= 10` earlier posts with 7-day lag)**: **453 / 757**.
- **200-post LLM baseline (`100` training + `100` unseen)**: **PASS** (Training eligible=1230, Unseen eligible=171).
- **Leakage rules**: `master_creators.subscribers` is a collection-time snapshot and MUST NOT be used as a model input (only for rate card and most-followed baseline). Cumulative views of posts published within `< 7` days of `prediction_date` MUST NOT be used.

## 5. Trend Scout Audit (PDF Page 14)
- **5 forecast dates** (first day of each of the first 5 weeks of Final Test):
  - `2026-10-01`: **37** qualifying topics (`>= 10` posts in prev 8 weeks out of `801` posts)
  - `2026-10-08`: **42** qualifying topics (`>= 10` posts in prev 8 weeks out of `908` posts)
  - `2026-10-15`: **43** qualifying topics (`>= 10` posts in prev 8 weeks out of `1046` posts)
  - `2026-10-22`: **44** qualifying topics (`>= 10` posts in prev 8 weeks out of `1148` posts)
  - `2026-10-29`: **45** qualifying topics (`>= 10` posts in prev 8 weeks out of `1399` posts)
- **Status**: Check whether `>= 50` fixed topics qualify on all 5 dates above. If `< 50` hashtags qualify in a single 8-week window, expand the fixed topic vocabulary using multi-word content keywords/clusters from Training+Tuning before freezing.

## 6. Campaign Auditor & Spending Plan Audit (PDF Pages 14–15)
- **Campaign Auditor (50 random creators, 20 draws)**: **300 / 300** creators have at least one 2-week window with `>= 2` posts (**PASS**).
- **Spending Plan (creators with `>= 3` posts in previous 28 days at each plan date)**:
  - `2026-10-01`: **68 / 300** creators have `>= 3` posts in previous 28 days
  - `2026-10-08`: **70 / 300** creators have `>= 3` posts in previous 28 days
  - `2026-10-15`: **82 / 300** creators have `>= 3` posts in previous 28 days
  - `2026-10-22`: **85 / 300** creators have `>= 3` posts in previous 28 days
  - `2026-10-29`: **105 / 300** creators have `>= 3` posts in previous 28 days

## 7. Key Limitations & Risks
1. **30-day buffer concentration**: Many high-frequency creators' latest 40 videos fall mostly inside the 30-day post-cutoff buffer (`post_cutoff_30d_buffer`) or `final_test`, leaving fewer posts in `training`.
2. **Single-date snapshot**: `subscribers` is a single snapshot (allowed by PDF Page 12 Rule 4 for rate card / baseline only, never as a model input).
3. **Unseen-creator final-test sample size**: With 30 unseen creators, confirm `ft_unseen_eligible_10 >= 100` before running the 100-unseen-post LLM baseline.