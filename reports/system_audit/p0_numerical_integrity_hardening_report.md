# P0-2 Numerical Integrity Hardening Report — Spend It Right

**Status:** **`VERIFIED`** *(all 7 demonstrated bypasses blocked, actual LLM `resp.content` validated in `ai_service.py`, all 4 Orchestrator response paths fail-closed, `18/18` P0-2 tests + `18/18` Orchestrator + FastAPI API + Planner + `5/5` P0-3 PASS)*  
**Date:** 2026-12-30  
**Scope:** Strictly P0-2 hardening (`backend/services/ai_service.py`, `scripts/orchestrator/orchestrator_agent.py`, `scripts/orchestrator/planner_tools.py`, `scripts/orchestrator/test_numerical_integrity.py`). Zero changes to Planner objective, frozen v1/v2 models, datasets, Trend Scout, Campaign Auditor, frontend UI, constraints, or `INFLUENCER_INTEL_V2_ENABLED`.

---

## 1. Vulnerabilities Fixed & Root Causes

| # | Vulnerability | Root Cause | Exact Fix Implemented |
|---:|---|---|---|
| **L1** | `ai_service.py:301` validated `draft` instead of live LLM `resp.content` | Hardcoded `verify_numerical_integrity(draft, plan)` | Calls `orch._generate_verified_text(..., lambda txt: verify_numerical_integrity(txt, plan), llm_resps)` — validates actual `resp.content`, performs 1 safe retry on failure, fails closed to grounded `draft` with `safe_fallback_used=True` if retry fails |
| **L2** | `compare_no_trend` & `explain_creator` skipped integrity verification | No `verify_numerical_integrity` call on either branch | Both branches now route through `_generate_verified_text()` (`compare_no_trend` uses `previous_plan=prev_plan_ref`; `explain_creator` uses `verify_evidence_integrity(txt, ev)`) |
| **L3** | Failed integrity check did not block unsupported output | Returned `integrity` dict alongside raw LLM text | `_generate_verified_text()` enforces 1 targeted regeneration retry and fails closed to the deterministic grounded `draft` if still failing |
| **B1** | Written-out numbers (`"one billion views"`) bypassed regexes | Only digit tokens were matched | Added `_replace_written_numbers()` / `_words_to_number()` normalizing cardinal word phrases (preserving unit suffixes after digits like `"9.84 lakh"` and idioms like `"one of the creators"`) |
| **B2** | Alternative trust wording (`"trust rating of 100"`) | Regex only matched `trust(?:\s+score)?` | Expanded trust patterns to cover `trust score/rating/level/index/value`, `trustworthiness`, `credibility`, `authenticity`, and suffix form `100/100 trust` |
| **B3** | Price disguised as impressions (`"300,000 impressions"`) | Regex checked only `views?`; `"impressions"` fell through to flat `all_allowed` | Added `views?|impressions?|reach|eyeballs?` (both prefix & suffix orders), validated strictly against `view_vals` (never `currency_vals`) |
| **B4** | `rule_constants` collision (`"Plan selects 85 creators"`) | Flat `rule_constants = [0,1,2,3,4,7,10,28,35,75,80,85,100]` allowed arbitrary numbers | Removed flat `rule_constants` fallback; added typed checks for `creator_count_vals`, `post_count_vals`, `pct_vals`, and `sub_vals` (rule literals permitted only beside explicit rule phrasing like `"at least 4 creators"`) |
| **B5** | Single-digit bypass (`"Techno Gamerz will deliver 9 posts"`) | Step skipped `val < 10` | Removed `val < 10` skip for all typed metric checks (`posts`, `creators`, `trust`, `views`, `impressions`, `reach`, `INR`, `%`, `subscribers`) |
| **B6** | Same-sentence multi-creator trust swap | `_find_mentioned_creator()` returned only the single longest name in the sentence | Split clauses on `while`/`whereas`/`but` AND added `_find_all_creator_mentions()` + `_creator_for_span()` binding each numeric claim to the nearest preceding creator mention |
| **B7** | Unverified `comparison=` passthrough | `_build_verified_number_registry()` trusted arbitrary caller `comparison=` values | Comparison diffs are now recomputed authoritatively from `(previous_plan, plan)` via `_recompute_plan_diff()`; passing `comparison=` without `previous_plan` raises an explicit validation issue and ignores caller values |

*Bonus false-positive fixes caught during real FastAPI testing:*
- Whitelisted exact post counts quoted verbatim inside `plan["sample_rejected_reasons"]` (e.g., `"0 posts"` in `"Only 0 posts in prev 28d (need >= 3)"`).
- Extended the interval-label stripper to match `"80% view intervals"` alongside `"80% CI"` / `"80% prediction interval"`.

---

## 2. Files Modified & Backup Manifest

**Previous backup preserved untouched:** `backups/p0_fixes_20261230/` (`OLD_BACKUP_INTACT=True`).  
**New recoverable backup created before editing:** `backups/p0_2_hardening_20261230/backup_manifest.json`.

| File | SHA-256 Before | SHA-256 After |
|---|---|---|
| [`backend/services/ai_service.py`](file:///C:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/backend/services/ai_service.py) | `d9f180d3f76ba0dde261e7c86a3ebff13c2f27cb6355784124807050bd51e198` | `a4a4d719a50254d522986b810e61979e662ca8c253dfade95af00f4c0e9a5e01` |
| [`scripts/orchestrator/orchestrator_agent.py`](file:///C:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/scripts/orchestrator/orchestrator_agent.py) | `4efb40e7e81c3c4ef50d393331eb45610577d3aa8584d3707a453ec960e0195d` | `b554a9a0dd78508caf1327cb4ef04be2483290a18734774b019e4e63ca834a95` |
| [`scripts/orchestrator/planner_tools.py`](file:///C:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/scripts/orchestrator/planner_tools.py) | `f4f662d2afb1bf11e8b7f1913c55feae301c9904594603a0158b040dc428ed3d` | `a7e085c24257e6df2b90551dde7665cb1ece3cd094f9fae8726a1d88f0085717` |
| [`scripts/orchestrator/test_numerical_integrity.py`](file:///C:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/scripts/orchestrator/test_numerical_integrity.py) | `20729d8e4bd58f81e936f3d1aff6da04b6e59b3a8c15b22fb9dd4ab011a6552d` | `a71dd2fbe867ae1b289c13a2040056eae9b62ef8a9ced02a1846aa563bc4f0df` |

---

## 3. Expanded Test Suite & Before/After Results

### `scripts/orchestrator/test_numerical_integrity.py` — **`18 / 18 PASSED`**
| # | Test | Before Hardening | After Hardening |
|---:|---|:---:|:---:|
| 01 | Fabricated expected views (`999,999,999 views`) | REJECT | **PASS (REJECT)** |
| 02 | Entity-bound fabricated trust score (`100/100` for `97.15`) | REJECT | **PASS (REJECT)** |
| 03 | Fabricated creator price (`INR 555,000/post`) | REJECT | **PASS (REJECT)** |
| 04 | Incorrect budget total (`INR 888,000`) | REJECT | **PASS (REJECT)** |
| 05 | Incorrect prediction interval (`[100 - 999,999,999]`) | REJECT | **PASS (REJECT)** |
| 06 | **Bypass 1:** `"one billion views"` | BYPASSED | **PASS (REJECT)** |
| 07 | **Bypass 2:** `"trust rating of 100"` | BYPASSED | **PASS (REJECT)** |
| 08 | **Bypass 3:** `"300,000 impressions"` (price disguised as reach) | BYPASSED | **PASS (REJECT)** |
| 09 | **Bypass 4:** `"Plan selects 85 creators"` (`rule_constants` collision) | BYPASSED | **PASS (REJECT)** |
| 10 | **Bypass 5:** `"Techno Gamerz will deliver 9 posts"` (single-digit skip) | BYPASSED | **PASS (REJECT)** |
| 11 | **Bypass 6:** Same-sentence multi-creator trust swap | BYPASSED | **PASS (REJECT — caught both!)** |
| 12 | **Bypass 7:** Unverified `comparison={"expenditure_delta": 777777}` | BYPASSED | **PASS (REJECT)** |
| 13 | Valid creator-specific values (`97.15`, `100`, `300k`, CI) | ACCEPT | **PASS (ACCEPT, `verified=9`)** |
| 14 | Valid calculated aggregates & revision delta (`9.84 lakh`, `98.4%`, `48,000`, `+120,000`) | ACCEPT | **PASS (ACCEPT, `verified=12`)** |
| 15 | **`compare_no_trend`** blocks hallucinated LLM text & safe-falls back | BYPASSED | **PASS (`fallback=True, calls=2`)** |
| 16 | **`explain_creator`** blocks hallucinated LLM text & safe-falls back | BYPASSED | **PASS (`fallback=True, calls=2`)** |
| 17 | Retry recovery accepts clean 2nd LLM response without fallback | N/A | **PASS (`calls=2, fallback=False`)** |
| 18 | **`ai_service.py`** validates actual `resp.content` (NOT `draft`) | BYPASSED (`draft`!) | **PASS (`fallback=True, llm_calls=2`)** |

### Regression & Integration Results (Clearly Distinguishing Mock vs Live)
| Suite | Provider Mode | Result |
|---|---|---|
| `scripts/orchestrator/test_numerical_integrity.py` | Scripted test double + `MockLLMProvider` | **`18 / 18 PASS`** |
| `scripts/orchestrator/test_orchestrator.py` | `MockLLMProvider` | **`18 / 18 PASS`** (`tokens=795`/`791`, zero spurious retries) |
| FastAPI `TestClient` (`generate-plan` + `follow-up`) | `MockLLMProvider` (isolated temp SQLite) | **`PASS`** (`passed=True`, `verified_count=85`, `8/8` entity checks passed, `safe_fallback_used=False`, follow-up revised to `₹12L`) |
| `scripts/planner/test_planner_agent.py` | Deterministic (no LLM) | **`PASS`** (`8` creators, `₹984,000`, `constraint_errors=[]`) |
| `scripts/planner/test_p0_constraints.py` | Deterministic (no LLM) | **`5 / 5 PASS`** |
| Live Gemini API (`gemini-3-flash-preview`) | **Not re-run** | Conserved Free Tier daily quota (`limit: 20/day`) as instructed |

---

## 4. Orchestrator Response Path Coverage Proof
| Response Path | Verification Call | Retry + Fail-Closed? |
|---|---|---|
| `initial` (`handle_request`) | `verify_numerical_integrity(txt, cur_plan_ref)` | **Yes** (`_generate_verified_text`) |
| `revised` (`handle_request`) | `verify_numerical_integrity(txt, cur_plan_ref, previous_plan=prev_plan_ref)` | **Yes** (`_generate_verified_text`) |
| `compare_no_trend` (`handle_request`) | `verify_numerical_integrity(txt, no_trend_plan, previous_plan=prev_plan_ref)` | **Yes** (`_generate_verified_text`) |
| `explain_creator` (`handle_request`) | `verify_evidence_integrity(txt, ev)` | **Yes** (`_generate_verified_text`) |
| Web `generate_plan_for_campaign` (`ai_service.py`) | `verify_numerical_integrity(txt, plan)` on `resp.content` | **Yes** (`orch._generate_verified_text`) |
| Web `run_followup` (`ai_service.py`) | Delegates directly to `orch.handle_request()` | **Yes** |

---

## 5. Preservation Verification & Remaining Limitations
- **Frozen v2 model SHA-256:** `7bb86f3bc146dd4e9c7438b2635ed387c8d3f4484004461b00dc0e798dc29625` (**EXACT MATCH**)
- **Default feature flag (`INFLUENCER_INTEL_V2_ENABLED`):** **`False`** (**OFF**)
- **Remaining non-P0 limitations:**
  1. Extremely creative non-cardinal approximations (e.g., `"nearly ten times bigger"`, `"roughly a grand"`) are not parsed by deterministic regexes.
  2. Live Gemini API was not invoked during this hardening run to preserve the `20/day` Free Tier quota; validation contract is identical between mock and live providers because both execute `_generate_verified_text()`.

*All P0-2 hardening acceptance criteria are satisfied. Stopping here — P1 has not been started.*
