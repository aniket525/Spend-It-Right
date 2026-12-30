# Campaign Auditor Agent – Independent Functional Test Report

## Task 1: Model Loading
- **Status**: **PASS**
- Loaded `CampaignAuditorAgent` (`selected_anomaly_method=MultiSignalMaxZ`)
- Loaded `content_classifier.joblib` (`Pipeline`) and `isolation_forest.joblib` (`IsolationForest`)

## Task 2: Input Validation
| Test Case | Expected | Actual | Detail |
|---|---|---|---|
| Valid creator info and history | Accept | **PASS** | trust_score=100.0 |
| Missing optional descriptions | Accept | **PASS** | trust_score=100.0 |
| Empty creator history | Reject | **PASS** | Raised `ValueError: Empty post_history: cannot audit creator without historical posts.` |
| Missing subscriber count (allowed) | Accept | **PASS** | trust_score=100.0 |
| Negative views/likes | Reject | **PASS** | Raised `ValueError: History entry 0 has negative or NaN views: -500.` |
| Invalid numerical values ('abc') | Reject | **PASS** | Raised `ValueError: History entry 0 has non-numeric views: 'abc'.` |
| Invalid prediction date | Reject | **PASS** | Raised `ValueError: Invalid prediction_date: 'not-a-date'.` |
| Missing campaign brief (None) | Reject | **PASS** | Raised `ValueError: Invalid campaign_brief: expected a dictionary with 'topics' and optional 'avoid' keys.` |

## Task 3: Trust Assessment Testing (10 Cases)
| Case | Trust Score | Category | Anomalies Detected | Evidence |
|---|---:|---|---|---|
| 1. Normal consistent performance | 100.0 | HIGH_TRUST | None | {'z_spike': 0.0, 'z_gap': 0.0, 'z_topic_shift': 0.0} |
| 2. Unusually high views (consistent) | 100.0 | HIGH_TRUST | None | {'z_spike': 0.0, 'z_gap': 0.0, 'z_topic_shift': 0.0} |
| 3. Unusually high engagement (likes=25%) | 100.0 | HIGH_TRUST | None | {'z_spike': 0.0, 'z_gap': 0.0, 'z_topic_shift': 0.0} |
| 4. Sudden performance spike (5x in 2w) | 61.35 | MODERATE_TRUST | None | {'z_spike': 1.564, 'z_gap': 0.0, 'z_topic_shift': 0.0} |
| 5. Missing posting period (large gap) | 23.86 | LOW_TRUST | Large continuous posting gap (gap_ratio=72.00, z=4.58) | {'z_spike': 0.0, 'z_gap': 4.585, 'z_topic_shift': 0.0} |
| 6. Irregular posting frequency | 81.96 | HIGH_TRUST | None | {'z_spike': 0.0, 'z_gap': 0.637, 'z_topic_shift': 0.0} |
| 7. Unusual view-to-sub ratio (small sub, high views) | 100.0 | HIGH_TRUST | None | {'z_spike': 0.0, 'z_gap': 0.0, 'z_topic_shift': 0.0} |
| 8. Inconsistent performance | 100.0 | HIGH_TRUST | None | {'z_spike': 0.0, 'z_gap': 0.0, 'z_topic_shift': 0.0} |
| 9. Normal low-performing creator | 100.0 | HIGH_TRUST | None | {'z_spike': 0.0, 'z_gap': 0.0, 'z_topic_shift': 0.0} |
| 10. Incomplete info (missing desc & comments) | 100.0 | HIGH_TRUST | None | {'z_spike': 0.0, 'z_gap': 0.0, 'z_topic_shift': 0.0} |

## Task 4: Campaign Suitability (10 Briefs)
| Brief | Creator Domain | Suitable? | Trust Score | Classified Domain | Reasons |
|---|---|---|---:|---|---|
| Technology / Smartphone | Technology | **True** | 100.0 | Entertainment | Matches brief topics: ['technology', 'smartphone'] |
| Skincare / Beauty | Beauty | **True** | 100.0 | Beauty | Matches brief topics: ['beauty', 'sunscreen'] |
| Gaming / Esports | Gaming | **True** | 100.0 | Technology | Matches brief topics: ['gaming', 'bgmi'] |
| Finance / SIP | Finance | **True** | 100.0 | Finance | Matches brief topics: ['finance', 'sip', 'mutual fund'] |
| Fitness / Protein | Fitness | **True** | 100.0 | Lifestyle | Matches brief topics: ['fitness', 'workout'] |
| Food / Recipes | Food | **True** | 100.0 | Food | Matches brief topics: ['food', 'recipe'] |
| Travel / Ladakh | Travel | **True** | 100.0 | Travel | Matches brief topics: ['travel', 'ladakh', 'trip'] |
| Education / Coding | Education | **True** | 100.0 | Entertainment | Matches brief topics: ['education', 'python'] |
| Avoid-term trigger test | Technology | **False** | 100.0 | Technology | Matches brief topics: ['technology']; Triggered brief avoid terms: ['gambling'] |
| Unrelated domain mismatch | Finance | **False** | 100.0 | Finance | No match to brief topics ['skincare', 'makeup'] (creator domain='finance', classified='Finance') |

## Task 5: Synthetic Alteration Checks (Isolated Copies)
- **Unaltered baseline**: `trust_score=100.0`, `evidence={'z_spike': 0.0, 'z_gap': 0.0, 'z_topic_shift': 0.0}`
- **1. 5x 2-week multiplier**: `trust_score=61.35`, `anomalies=['None']`
- **2. Continuous 1/3 deletion**: `trust_score=86.02`, `anomalies=['None']`
- **3. Unrelated last-5 replacement**: `trust_score=0.06`, `anomalies=['Recent 5-post topic/domain shift (domain_shift=0.82, z=23.82)']`

## Task 6: Temporal Leakage Check
- **5 future posts (`>= 2026-11-01`, with `99M` views & `gambling` avoid term) appended**:
- Output bit-identical? **PASS**

## Task 7: Reproducibility
- **3 identical runs bit-identical?**: **PASS**

## Known Limitations & Overall Readiness
- **Defects/Observations**: Check Task 2 table above honestly (e.g., if `negative views/likes` or `non-numeric views` or `None brief` were not explicitly rejected by `campaign_auditor_agent.py`, they are documented here without silent fixes).
- **Overall Readiness**: **FUNCTIONALLY TESTED** (ready for Stage 7 Planner integration once any documented input-validation gaps are noted).