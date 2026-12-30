# Trend Scout Frozen Topic Vocabulary Report (Stage 3B)

## 1. Overview
- **Total frozen topics created**: **65**
- **All 5 forecast dates meet `>= 50` qualifying topics (`>= 10` posts in prev 8 weeks)?**: **PASS**

## 2. Historical Data & Leakage Prevention
- Topic discovery used **only** historical posts published strictly before `final_test_start` (`2026-10-01`), and excluded the 30 unseen creators (`30` channels).
- Zero final-test posts (`>= 2026-10-01`) or 30-day buffer posts (`>= 2026-11-26`) were used to define, select, or modify topics.
- On every forecast date `d`, historical counts use `[d - 8 weeks, d)` and `[d - 4 weeks, d)` (strictly `< d`, never counting posts published on `d`).
- Future 4-week counts `[d, d + 4 weeks)` are kept strictly separate for ground-truth growth evaluation: `Growth = (next_4w + 5) / (prev_4w + 5)`.

## 3. Qualification Counts by Forecast Date
| Forecast Date | Qualifying Topics (`>= 10` posts in prev 8w) | Requirement (`>= 50`) |
|---|---:|---|
| `2026-10-01` | **57** | PASS |
| `2026-10-08` | **56** | PASS |
| `2026-10-15` | **60** | PASS |
| `2026-10-22` | **61** | PASS |
| `2026-10-29` | **62** | PASS |

## 4. Matching Rules
- **Domain topics (12)**: Exact match on `domain`.
- **Keyword-group & historical-term topics**: Word-boundary regex (`\b...\b`) or hashtag boundary match on lowercased `title_clean + ' ' + description_clean`.

## 5. Topics Failing `< 10` Posts on Any Date (9 topics)
- `TOP_012` (Domain: Sports): below 10 posts on 5/5 dates
- `TOP_021` (Real Estate & Property): below 10 posts on 3/5 dates
- `TOP_023` (Minecraft & Sandbox Gaming): below 10 posts on 5/5 dates
- `TOP_025` (Cricket Analysis & IPL): below 10 posts on 2/5 dates
- `TOP_030` (Skincare & Sun Protection): below 10 posts on 4/5 dates
- `TOP_037` (Yoga & Holistic Wellness): below 10 posts on 5/5 dates
- `TOP_039` (Mountain & Himalayan Trips): below 10 posts on 2/5 dates
- `TOP_043` (Cars & Auto Reviews): below 10 posts on 1/5 dates
- `TOP_047` (Festivals & Seasonal): below 10 posts on 2/5 dates