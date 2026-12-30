# Stage 8 – Live Gemini API Integration Report (`gemini-3-flash-preview`)

**Project**: Spend It Right (EnCode 2027)  
**Date**: 2026-12-27

---

## 1. Configuration & Bug Fix Summary
- **Primary Gemini Model**: Switched from `gemini-3.8-flash` (preserved in `reports/orchestrator/gemini_503_diagnostic_report.md` for reference; currently experiencing upstream `HTTP 503 UNAVAILABLE`) to **`gemini-3-flash-preview`** in:
  - `models/orchestrator/orchestrator_config.json` (`"default_gemini_model": "gemini-3-flash-preview"`)
  - `scripts/orchestrator/llm_provider.py` (`GeminiHTTPProvider` default `model="gemini-3-flash-preview"`, `x-goog-api-key` header auth, `.env` loading via `python-dotenv`, 3-attempt retry on `429`/`503`)
- **Live Integration Fix (`scripts/orchestrator/planner_tools.py`)**: Guarded optional follow-up modification fields (`avoid_add`, `min_trust_score`, `exclude_creators`, `max_creators`) against explicit JSON `null` values returned by the live LLM (`TypeError: 'NoneType' object is not iterable` resolved).
- **Mock Provider Preserved**: `MockLLMProvider` (`default_provider: "mock"`) remains intact for deterministic offline CI/automated tests.

---

## 2. Live Gemini API Results (`gemini-3-flash-preview`)
Executed via `python -u scripts/orchestrator/test_live_gemini.py` (`reports/orchestrator/live_gemini_test_results.json`):

| Check | Status | Observed Result |
|---|---|---|
| **Model Availability** | **PASS** | `gemini-3-flash-preview` listed in `v1beta/models` (`model_listed_available: true`). |
| **Live NL Campaign Extraction + Full Planner** | **PASS** | `status="planned"`, `total_expenditure=INR 984,000.0`, `nl_integrity={"passed": true, "issues": []}`. |
| **Missing-Budget Clarification** | **PASS** | `status="clarification_needed"` (did not invent budget or call Planner). |
| **Follow-Up Budget Modification (`₹12 lakh`)** | **PASS** | `status="revised"`, `total_expenditure=INR 1,104,000.0`. |
| **Numerical Integrity** | **PASS** | All figures match Planner outputs (`984,000` / `1,104,000`); no invented metrics or guarantees. |

### Live Token Usage & Response Times
- **Initial Campaign Request (`2` LLM calls)**: `input_tokens=1,527`, `output_tokens=1,022`, `total_tokens=2,549`, `api_cost_usd=null` (not invented because preview-model pricing is not configured in `orchestrator_config.json`), `planner_time_ms=1,239.78`, `total_response_time_ms=15,970.03`.
- **Follow-Up Revision (`2` LLM calls)**: `input_tokens=1,713`, `output_tokens=968`, `total_tokens=2,681`, `api_cost_usd=null`, `planner_time_ms=1,755.38`, `total_response_time_ms=14,280.82`.

---

## 3. Mock-Provider & Stage 7 Regression Results
- **Mock-Provider Orchestrator Suite (`scripts/orchestrator/test_orchestrator.py`)**: **18 / 18 PASSED** (`tokens=759` / `755`, `planner_ms=1702.87`, `selected=8`, `errors=[]`).
- **Stage 7 Planner Regression (`scripts/planner/test_planner_agent.py`)**: **PASSED** (`exit code 0`, `8` creators, `INR 984,000` spent, `constraint_errors=[]`).

---

## 4. Preview-Model & Remaining Limitations
1. **Preview-Model Pricing & Stability**: `gemini-3-flash-preview` is a preview model; official USD per-1M-token pricing is not hardcoded, so `api_cost_usd` is recorded as `null` rather than estimated, and Google may deprecate or rate-limit preview endpoints over time.
2. **Latency**: Live end-to-end requests take ~`14.3–16.0 s` (dominated by two LLM round-trips plus ~`1.2–1.8 s` MILP Planner execution).
3. **Previous Model Reference**: `gemini-3.8-flash` remains documented in `reports/orchestrator/gemini_503_diagnostic_report.md` and can be re-enabled once upstream `HTTP 503` capacity issues clear.
4. **Dataset & Model Integrity**: Confirmed untouched — no trained models, master datasets, processed datasets, `.env` keys, or Planner constraints were modified.
