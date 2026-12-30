# Stage 8 – LLM Orchestrator Development Report

**Project**: Spend It Right (EnCode 2027)  
**Date**: 2026-12-27

---

## 1. Architecture
The Stage 8 LLM Orchestrator (`scripts/orchestrator/`) sits above the Stage 7 Planner without duplicating any specialised agent or MILP logic:
- **`models/orchestrator/orchestrator_config.json`**: Provider, model, default evaluation date (`2026-10-01T00:00:00Z`), currency (`INR`), and token pricing table.
- **`scripts/orchestrator/schemas.py`**: Pydantic v2 schema (`CampaignBriefSchema`) and strict validator (`validate_campaign_brief_dict`) that never invents missing budgets or unclear objectives.
- **`scripts/orchestrator/llm_provider.py`**: Configurable `BaseLLMProvider` interface with `GeminiHTTPProvider`, `OpenAICompatibleHTTPProvider` (both via `httpx`), and `MockLLMProvider` (`mock-deterministic-v1`).
- **`scripts/orchestrator/planner_tools.py`**: Deterministic `PlannerToolkit` exposing the 5 tool contracts plus `verify_numerical_integrity`.
- **`scripts/orchestrator/orchestrator_agent.py`**: `CampaignOrchestrator` managing conversation state, grounded explanations, follow-up revisions, and token/cost tracking.

---

## 2. Selected Model, Provider & Reasoning
- **Active Tested Provider / Model**: `mock` / `mock-deterministic-v1` (reproducible offline provider).
- **Live-Ready Providers**: `gemini` (`gemini-2.5-flash` via REST `responseMimeType: "application/json"`) and `openai_compatible` (`gpt-4o-mini` / Groq / local vLLM via `response_format: json_object`).
- **Reasoning**: Environment inspection confirmed `.env` contains only `YOUTUBE_API_KEY` (no live LLM API keys) and `httpx`/`pydantic` are installed while vendor SDKs are absent. Implementing REST providers via `httpx` keeps the system vendor-agnostic, zero-dependency, and immediately ready for live execution once `GEMINI_API_KEY` or `OPENAI_API_KEY` is added.

---

## 3. Agent & Planner Integration + Tool Contracts
All numerical predictions, trust scores, topic forecasts, rate-card prices, and MILP allocations originate strictly from `PlannerAgent.build_plan` (which coordinates `InfluencerIntelAgent`, `TrendScoutAgent`, and `CampaignAuditorAgent`).

| Tool Contract | Responsibility |
|---|---|
| `validate_campaign_brief` | Validates `campaign_objective`, `budget > 0`, `topics`, and ISO dates; returns focused clarification questions on missing/invalid fields. |
| `generate_campaign_plan` | Calls `PlannerAgent.build_plan`, computes aggregate reach/uncertainty `summary_metrics`, and sets `human_approval_required = True`. |
| `get_creator_evidence` | Retrieves exact Influencer Intel, Trend Scout, Campaign Auditor, and rate-card figures for selected/rejected creators, including agent conflict explanations. |
| `compare_campaign_plans` | Computes exact creator, post, expenditure, and expected-view deltas between two plans (e.g., Full vs. No Trend Scout). |
| `revise_campaign_plan` | Merges follow-up modifications, re-validates, re-runs `PlannerAgent.build_plan`, and returns the revised plan + delta. |

---

## 4. Conversation Handling & Numerical Integrity Safeguards
- **Follow-Up State**: `CampaignOrchestrator` retains `current_brief`, `current_plan`, `plan_history`, and `usage_log`, supporting budget changes, low-trust filtering, creator replacement, topic updates, creator evidence queries, and ablation comparisons.
- **Safeguards**:
  1. Missing budgets or unclear objectives trigger `clarification_needed` rather than silent defaults.
  2. Explanations are generated from grounded Planner outputs, explicitly distinguish **predicted** reach from **guaranteed** results, and state that **human approval is required before any spending**.
  3. `verify_numerical_integrity` checks every explanation against `total_expenditure`, guarantee language, and human-approval notices.

---

## 5. Token & Cost Tracking
Every request records `provider`, `model`, `input_tokens`, `output_tokens`, `total_tokens`, `api_cost_usd` (or `None` if pricing/usage is unavailable—never invented), `llm_requests`, `planner_time_ms`, and `total_response_time_ms`, kept strictly separate from campaign expenditure.

---

## 6. Test Results (`scripts/orchestrator/test_orchestrator.py`)
- **18 / 18 Orchestrator Tests Passed** (`reports/orchestrator/orchestrator_test_results.json`):
  - Valid NL request, missing budget, invalid budget, missing objective, ambiguous request, valid JSON extraction, invalid JSON error handling, all 5 Planner tool contracts, plan generation + usage tracking, agent disagreement explanation, follow-up budget modification (`₹12 lakh`), creator replacement (`TGR SUVO`), Full vs. No-Trend-Scout comparison, numerical hallucination prevention, 5 hard constraint checks, simulated LLM API failure, invalid model / missing credentials rejection, and reproducible mock-provider runs (`716` tokens).
- **Stage 7 Regression Check (`scripts/planner/test_planner_agent.py`)**: Passed (`exit code 0`, `8` creators, `INR 984,000`, `constraint_errors=[]`).

---

## 7. Known Limitations
1. **Live LLM Credentials**: Only `MockLLMProvider` was executed against end-to-end conversations because no live LLM API key (`GEMINI_API_KEY` or `OPENAI_API_KEY`) is configured in `.env`. Live HTTP provider calls remain untested until credentials are provided.
2. **Follow-Up Routing**: Follow-up detection uses keyword heuristics in `CampaignOrchestrator.handle_request`; a live LLM router can classify ambiguous multi-turn intents more flexibly once credentials are added.
