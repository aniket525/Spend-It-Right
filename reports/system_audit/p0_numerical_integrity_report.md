# P0-2 Report — Gemini Numerical Integrity Hardening

**Status:** **FIXED & VALIDATED (`7 / 7` integrity tests + `18 / 18` orchestrator tests PASS)**  
**Date:** 2026-12-30  
**Scope:** `scripts/orchestrator/planner_tools.py`, `scripts/orchestrator/orchestrator_agent.py`, and new permanent regression suite `scripts/orchestrator/test_numerical_integrity.py`.

---

## 1. Root Cause
The previous `verify_numerical_integrity()` only checked:
1. Whether `"human approval"` or `"approve"` appeared.
2. Whether `"guaranteed"` appeared without `"not guaranteed"`.
3. Whether the exact `total_expenditure` string appeared.

It **never parsed or validated any other numeric literals**, allowing fabricated claims such as `"Techno Gamerz will get 999,999,999 views with trust score 100/100"` to return `{"passed": true, "issues": []}`.

---

## 2. Exact Correction
- **Files Modified:**
  - [`scripts/orchestrator/planner_tools.py`](file:///C:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/scripts/orchestrator/planner_tools.py) (`b343f9a5...` → `f4f662d2...`)
  - [`scripts/orchestrator/orchestrator_agent.py`](file:///C:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/scripts/orchestrator/orchestrator_agent.py) (`86a2714f...` → `4efb40e7...`) — now passes `comparison=rev["comparison"]` into `verify_numerical_integrity` for revision explanations.
- **New Three-Tier Traceability Registry (`_build_verified_number_registry`):**
  1. **Direct verified agent/plan numbers** (campaign budget/expenditure/remaining, summary metrics, per-creator views/prices/trust/intervals/subscribers/trend boosts/matched topic hits, and revision `comparison` deltas).
  2. **Deterministically calculated aggregates & unit equivalents** (budget utilization %, remaining %, `posts_bought * expected_views`, `posts_bought * price_per_post`, CPV/CPM, `K`/`L`/`lakh`/`M`/`Cr` scaled values).
  3. **Entity-bound contextual checks**:
     - Trust scores bound to mentioned creator (rejects `100/100` for `Techno Gamerz` whose real score is `97.15`, even though `Dhruv Rathee` has `100.0`).
     - Prediction intervals `[low - high]` verified as exact matching pairs.
     - INR prices/budgets/totals (with word-boundary regex `\b(?:inr|rs\.?)|₹` so `"delivers 48,000"` is never misparsed as `"rs 48,000"`).
     - View counts bound to creator or campaign totals.
     - Uncontextualized standalone numbers (`>= 10`) checked against direct + calculated + official rule-constant allowlists.
- **Return Schema (backward-compatible + traceable):** `{"passed": bool, "issues": list[str], "verified_count": int, "unsupported_numbers": list[dict], "entity_checks": list[dict]}`.

*(Note: During first test run, our new test suite immediately caught and fixed 2 regex bugs: splitting sentences on decimal points inside `97.15`/`9.84 lakh`, and missing word boundary before `rs` inside `"delivers 48,000"`.)*

---

## 3. Permanent Test Suite Evidence (`scripts/orchestrator/test_numerical_integrity.py`)

| Test Case | Before | After | Detail |
|---|:---:|:---:|---|
| `01_fabricated_expected_views_rejected` (`999,999,999 views`) | FAIL (passed!) | **PASS** | Rejected: `Unsupported view count 999,999,999 views for Techno Gamerz.` |
| `02_entity_bound_fabricated_trust_score_rejected` (`100/100` on `97.15` creator) | FAIL (passed!) | **PASS** | Rejected: `Unsupported trust score 100 for Techno Gamerz (expected [97.15]).` |
| `03_fabricated_creator_price_rejected` (`INR 555,000/post`) | FAIL (passed!) | **PASS** | Rejected: `Unsupported INR amount INR 555,000` |
| `04_incorrect_budget_total_rejected` (`INR 888,000`) | FAIL (weak check) | **PASS** | Rejected missing `984,000` + unsupported `888,000` |
| `05_incorrect_prediction_interval_rejected` (`[100 - 999,999,999]`) | FAIL (passed!) | **PASS** | Rejected: `Unsupported prediction interval [100, 999,999,999].` |
| `06_legitimate_agent_values_accepted` | PASS | **PASS** | `verified=8, issues=[]` |
| `07_legitimate_calculated_aggregates_accepted` (`INR 9.84 lakh`, `98.4%`, `48,000`, `INR +120,000`) | N/A | **PASS** | `verified=8, issues=[]` |

- **Result:** **`7 / 7 PASSED`**. Existing orchestrator suite (`scripts/orchestrator/test_orchestrator.py`): **`18 / 18 PASSED`**.

---

## 4. Remaining Limitations
- Regex-based entity binding operates per sentence/line; if two different creators are named in the exact same sentence with swapped trust scores, the longest matching creator name sets context (multi-creator-per-clause span binding is a future enhancement).
- Does not replace structured LLM prompting — acts as a deterministic post-generation safety gate.
