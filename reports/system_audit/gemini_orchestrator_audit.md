# Gemini Orchestrator Audit — Spend It Right (Complete Four-Agent System Audit)

**Audit Mode:** Strictly READ-ONLY  
**Implementation:** `scripts/orchestrator/{orchestrator_agent.py, llm_provider.py, planner_tools.py, schemas.py}`  
**Config:** `models/orchestrator/orchestrator_config.json`, `backend/config.py`  
**Configured Live Model:** `gemini-3-flash-preview` (`x-goog-api-key` header auth, `v1beta` REST)  
**Overall Component Status:** **PARTIAL** *(clean architectural separation from numerical ML models and verified past live integration, **BUT** live Gemini is quota-blocked at 20 RPD, `verify_numerical_integrity` fails to catch fabricated creator stats, follow-up routing uses a brittle 13-keyword heuristic, Gemini cannot dynamically select individual agents, and `min_trust_score` / `max_creators` have bugs in `PlannerToolkit`)*

---

## 1. Live vs Mock Provider Status

| Provider | Model | Status | Evidence |
|---|---|---|---|
| **Gemini REST (`GeminiHTTPProvider`)** | `gemini-3-flash-preview` | **PARTIAL (Quota-Blocked)** | Past live test (`reports/orchestrator/live_gemini_integration_report.md`): model listed available, NL extraction + clarification + ₹12L revision passed (`2,549` / `2,681` tokens, `14.3–16.0s`, `api_cost_usd=null`). Later LLM baseline hit **`HTTP 429 RESOURCE_EXHAUSTED` (Free Tier `limit: 20/day`)**; `ai_service.py` falls back cleanly to `MockLLMProvider`. |
| **Previous Model (`gemini-3.8-flash`)** | `gemini-3.8-flash` | **FAIL (Upstream 503)** | `reports/orchestrator/gemini_503_diagnostic_report.md`: 3/3 retries returned `HTTP 503 UNAVAILABLE` (high demand). |
| **Offline Deterministic (`MockLLMProvider`)** | `mock-deterministic-v1` | **PASS (for CI)** | `18/18` mock orchestrator tests pass offline; used cleanly as deterministic fallback when Gemini is unavailable. |

---

## 2. Executed Read-Only Orchestrator Tests (`MockLLMProvider`)

| Test | Input | Observed Result | Status |
|---|---|---|---|
| Missing budget clarification | `"Plan a gaming launch awareness campaign for India"` | `status="clarification_needed"` (did not invent budget) | **PASS** |
| Initial NL request | `"Launch a gaming headset awareness campaign with budget INR 10 lakh, avoid gambling"` | `status="planned"`, **`topics=['gaming']`**, `spent=₹756,000` (4 creators) | **PARTIAL** *(missed `"technology"`/`"review"` in mock regex)* |
| Follow-up budget raise | `"Increase the budget to INR 12 lakh"` | `status="revised"`, `budget=1,200,000`, `spent=₹756,000` *(eligible gaming pool already exhausted)* | **PASS** |
| Follow-up reduce creators | `"Please reduce the number of creators"` | `status="revised"`, `selected_count=4` *(unchanged from 4; `max_creators=6` ignored downstream)* | **FAIL** |
| Comparison query | `"Compare the plan without trend scout"` | `status="compared"` (re-runs Planner with `use_trend_scout=False`) | **PASS** |
| Creator explanation | `"Explain why Techno Gamerz was selected"` | `status="explained"` (reads `get_creator_evidence`) | **PASS** |
| **Non-keyword follow-up** | **`"Can we pick a cheaper option?"`** | **`status="clarification_needed"`** (bypassed follow-up branch!) | **FAIL** |
| **Fabricated stats integrity check** | `"Total spent INR 756,000. Techno Gamerz will get 999,999,999 views with trust score 100/100. Not guaranteed. Human approval is required."` | **`{"passed": true, "issues": []}`** | **FAIL** |
| **`min_trust_score=85.0` enforcement** | `additional_requirements={"min_trust_score": 85.0}` | **Selected `The Mobile Indian` (`trust_score=39.3`)!** | **FAIL** |

---

## 3. Defects Identified

### Defect OR-01 — `verify_numerical_integrity` Fails to Catch Fabricated Creator Numbers (`HIGH`)
- **Evidence:** Passing `"Techno Gamerz will get 999,999,999 views with trust score 100/100"` alongside the real `total_expenditure` (`INR 756,000`) returned **`{"passed": true, "issues": []}`**.
- **Root cause:** `scripts/orchestrator/planner_tools.py:232-244` checks **only** three conditions: (1) `"human approval"` / `"approve"` present, (2) `"guaranteed"` not used without `"not guaranteed"`, (3) exact `total_expenditure` string present. It never extracts or verifies other numbers against the `plan` dict!
- **Impact:** Directly weakens the competition's core integrity rule (*"The language model must not invent numbers"* — PDF page 6).
- **Recommended fix:** Extract all numeric literals from the LLM's output text and assert each belongs to an allowlist built from `plan` (expenditure, budget, remaining, creator views/CI, trust scores, subscriber counts, post counts, rate card prices, percentages, and brief dates), rejecting or flagging ungrounded figures.
- **How to test:** Re-run the `999,999,999 views` / `100/100` test and confirm `passed == False` with offending tokens listed.

### Defect OR-02 — Brittle 13-Keyword Follow-Up Router (`MEDIUM`)
- **Evidence:** `orchestrator_agent.py:114-117` triggers follow-up mode only if the message contains a substring in `["increase", "decrease", "budget", "remove", "low trust", "focus", "avoid", "reduce", "compare", "explain", "why", "replace", "without trend"]`. Asking **`"Can we pick a cheaper option?"`** bypassed follow-up mode completely and restarted brief extraction (`clarification_needed`).
- **Recommended fix:** When `self.current_plan is not None`, classify intent via the LLM JSON schema (`initial` vs `followup` vs `clarify`) instead of keyword matching.

### Defect OR-03 — No Dynamic Agent Selection by Orchestrator (`MEDIUM`)
- **Evidence:** `CampaignOrchestrator` always calls `PlannerToolkit.generate_campaign_plan` with all three agents enabled, except for the single hardcoded `compare_no_trend` action. It cannot run only `TrendScout`, only `CampaignAuditor`, or `compare_no_auditor` / `compare_no_intel` dynamically from natural language.
- **Recommended fix:** Expose explicit tool actions for `compare_no_influencer_intel`, `compare_no_campaign_auditor`, `inspect_trend_scout`, and `audit_creator`.

### Defect OR-04 — Gemini Free Tier Quota Blocks Live Usage & No Priced Cost Tracking (`MEDIUM`)
- **Evidence:** `gemini-3-flash-preview` Free Tier limit is **`20 requests/day`** (`HTTP 429`), causing production fallback to `MockLLMProvider`. Also `api_cost_usd` is recorded as **`null`** because preview-model USD pricing is absent from `orchestrator_config.json` (honest — not invented — but PDF page 6 requests *"report its cost for each plan"*).
- **Recommended fix:** Configure billed Gemini API tier (or add a secondary free/paid provider fallback) and add verified token pricing once the production model ID is finalized.

### Defect OR-05 — `PlannerToolkit` Single-Pass `min_trust_score` & Dropped `max_creators` / `max_posts` (`HIGH`)
- **Evidence:** Covered in `intelligent_planner_audit.md` (`PL-03`, `PL-04`) and `architecture_audit.md` (`ARCH-02`).

### Defect OR-06 — Initial Web Campaign Plan Bypasses `handle_request()` (`MEDIUM`)
- **Evidence:** Covered in `architecture_audit.md` (`ARCH-01`).

### Defect OR-07 — Multi-Turn Constraints Lost in Web API (`MEDIUM`)
- **Evidence:** Covered in `architecture_audit.md` (`ARCH-03`).

---

## 4. Checklist Verdict

| Requirement | Status | Evidence |
|---|---|---|
| Reads plain-language brief & refuses to invent missing budget | **PASS** | `clarification_needed` verified on both Mock and live Gemini |
| Grounded explanation includes disclaimer & human approval notice | **PASS** | Verified in `_build_grounded_explanation` |
| Blocks fabricated LLM numbers programmatically | **FAIL** | Passed `999,999,999 views` / `100/100` fake trust score |
| Reliable multi-turn follow-up intent routing | **FAIL** | Keyword list broke on `"Can we pick a cheaper option?"` |
| Live Gemini API operational continuously | **PARTIAL** | Worked previously (`200 OK`), blocked today by `20/day` Free Tier quota |
| API token usage & cost reported per plan | **PARTIAL** | Tokens logged (`2,549` / `2,681`); `api_cost_usd=null` (preview model unpriced) |
| Dynamic orchestrator choice of individual agents | **FAIL** | Hardcoded all-3 except `compare_no_trend` |
