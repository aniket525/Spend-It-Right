# Campaign Auditor – Input Validation Fix Report

## Original Defects
1. **Negative numerical values**: `views` and `likes` `< 0` were silently accepted.
2. **Non-numeric values**: strings such as `'abc'` in `views`, `likes`, or `comments` were silently coerced to `0`.
3. **Campaign brief validation**: `None` (or non-dict `campaign_brief`) raised `AttributeError` instead of `ValueError`.

## Exact Changes
- Updated `CampaignAuditorAgent.audit()` in `scripts/campaign_auditor/campaign_auditor_agent.py` to explicitly validate:
  - `isinstance(campaign_brief, dict)` (raising `ValueError` otherwise).
  - `views` and `likes` in every `post_history` entry are numeric (non-bool, non-NaN) and `>= 0` (raising `ValueError` otherwise).
  - `comments`, when provided and non-null, is numeric (non-bool) and `>= 0` (raising `ValueError` otherwise).
- No model parameters, `content_classifier.joblib`, `isolation_forest.joblib`, anomaly detection logic, or evaluation results were modified.

## 13 Validation Test Cases
| Test Case | Expected | Result | Detail |
|---|---|---|---|
| 1. Valid numerical values | Accept | **PASS** | Accepted: trust_score=100.0, suitable=True |
| 2. Zero views and likes | Accept | **PASS** | Accepted: trust_score=100.0, suitable=True |
| 3. Negative views | Reject (ValueError) | **PASS** | Rejected with ValueError: `History entry 0 has negative or NaN views: -10.` |
| 4. Negative likes | Reject (ValueError) | **PASS** | Rejected with ValueError: `History entry 0 has negative or NaN likes: -5.` |
| 5. Non-numeric views | Reject (ValueError) | **PASS** | Rejected with ValueError: `History entry 0 has non-numeric views: 'abc'.` |
| 6. Non-numeric likes | Reject (ValueError) | **PASS** | Rejected with ValueError: `History entry 0 has non-numeric likes: 'xyz'.` |
| 7. Non-numeric comments | Reject (ValueError) | **PASS** | Rejected with ValueError: `History entry 0 has non-numeric comments: 'bad'.` |
| 8. Missing optional descriptions | Accept | **PASS** | Accepted: trust_score=100.0, suitable=True |
| 9. Missing optional comments | Accept | **PASS** | Accepted: trust_score=100.0, suitable=True |
| 10. None campaign brief | Reject (ValueError) | **PASS** | Rejected with ValueError: `Invalid campaign_brief: expected a dictionary with 'topics' and optional 'avoid' keys.` |
| 11. String campaign brief | Reject (ValueError) | **PASS** | Rejected with ValueError: `Invalid campaign_brief: expected a dictionary with 'topics' and optional 'avoid' keys.` |
| 12. List campaign brief | Reject (ValueError) | **PASS** | Rejected with ValueError: `Invalid campaign_brief: expected a dictionary with 'topics' and optional 'avoid' keys.` |
| 13. Valid dictionary campaign brief | Accept | **PASS** | Accepted: trust_score=100.0, suitable=True |

## Summary
- **All 13 validation tests passed?**: **PASS**
- **Existing functional test suite**: Re-run (`Task 1`, `Task 2`, `Task 3`, `Task 4`, `Task 5`, `Task 6`, `Task 7` all **PASS** with identical trust scores and suitability outputs).