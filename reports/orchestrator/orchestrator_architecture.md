# Stage 8 – LLM Orchestrator Architecture

**Project**: Spend It Right (EnCode 2027)  
**Date**: 2026-12-27

---

## 1. Current System Architecture (Stages 1–7)
The existing system consists of four independent Python components under `scripts/`:
1. **Influencer Intel** (`scripts/influencer_intel_agent.py`): `InfluencerIntelAgent.predict(creator_history, prediction_date, domain, title, description, duration_seconds)` returns `predicted_target`, `usual_views`, `expected_views`, `low_80_views`, `high_80_views`, and `explanation`.
2. **Trend Scout** (`scripts/trend_scout/trend_scout_agent.py`): `TrendScoutAgent.predict(prediction_date, top_k=10)` returns `eligible_topic_count`, `top_10_topics`, and `all_eligible_topics` over 65 frozen topics (`models/trend_scout/frozen_topics.csv`).
3. **Campaign Auditor** (`scripts/campaign_auditor/campaign_auditor_agent.py`): `CampaignAuditorAgent.audit(creator_info, post_history, campaign_brief, prediction_date)` returns `trust_assessment` (`trust_score`, `trust_category`, `anomalies_detected`, `evidence`) and `campaign_suitability` (`is_suitable`, `classified_domain`, `topic_matches`, `avoid_hits`, `reasons`).
4. **Planner** (`scripts/planner/planner_agent.py`): `PlannerAgent.build_plan(campaign_brief, creators_df, videos_df, prediction_date, total_budget, ...)` filters eligible creators (`eligibility.py`), prices creators via the official 5-tier rate card (`rate_card.py`), collects outputs from all three agents, and solves an exact MILP (`optimizer.py` via `scipy.optimize.milp`) enforcing all 5 hard competition constraints.

---

## 2. Available LLM Integration Options
Environment & dependency inspection showed:
- **`.env` credentials**: Only `YOUTUBE_API_KEY` is present. No live LLM API keys (`GEMINI_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GROQ_API_KEY`) are configured.
- **Installed Python packages**: `httpx`, `requests`, and `pydantic` are installed; vendor SDKs (`google-genai`, `openai`, `anthropic`, `groq`) are not installed.

| Option | Structured JSON | Cost / Latency | Status in Workspace |
|---|---|---|---|
| **Google Gemini REST (`GeminiHTTPProvider`)** | Native `responseMimeType: application/json` | Low cost (`gemini-2.5-flash`), low latency | Implemented via `httpx`; requires `GEMINI_API_KEY` |
| **OpenAI-Compatible REST (`OpenAICompatibleHTTPProvider`)** | `response_format: json_object` | Configurable (OpenAI / Groq / local vLLM) | Implemented via `httpx`; requires `OPENAI_API_KEY` |
| **Deterministic Mock (`MockLLMProvider`)** | Deterministic Pydantic-validated JSON | Zero API cost, <5 ms | Active default for offline/reproducible testing |

---

## 3. Proposed Orchestration Architecture & Data Flow

```mermaid
flowchart TD
    U[User Natural-Language Request] --> O[CampaignOrchestrator]
    O --> L1[LLM Provider: Extract Brief JSON]
    L1 --> V[validate_campaign_brief]
    V -->|Missing Budget / Objective / Invalid| C[Clarification Question to User]
    V -->|Valid Schema| P[generate_campaign_plan -> PlannerAgent]
    P --> I[InfluencerIntelAgent]
    P --> T[TrendScoutAgent]
    P --> A[CampaignAuditorAgent]
    I & T & A --> M[MILP Optimizer + Rate Card]
    M --> G[Validated Campaign Plan]
    G --> L2[LLM Provider: Grounded Explanation]
    L2 --> NI[Numerical Integrity Check + Human Approval Notice]
    NI --> U
    U -->|Follow-up Change| R[revise_campaign_plan / compare_campaign_plans / get_creator_evidence]
    R --> P
```

---

## 4. Deterministic Tool Contracts (`scripts/orchestrator/planner_tools.py`)
1. `validate_campaign_brief(raw_brief)` — Validates required fields (`campaign_objective`, `budget > 0`, `topics`, valid ISO dates) without inventing missing values.
2. `generate_campaign_plan(validated_brief, prediction_date, ...)` — Calls `PlannerAgent.build_plan` and attaches exact plan summary, agent evidence, and constraint checks.
3. `get_creator_evidence(plan, creator_query)` — Retrieves exact Influencer Intel, Trend Scout, Campaign Auditor, and rate-card figures for any selected or rejected creator, including agent conflict explanations.
4. `compare_campaign_plans(plan_a, plan_b, label_a, label_b)` — Computes exact creator, post, expenditure, expected-view, and objective diffs between two plans.
5. `revise_campaign_plan(current_brief, modifications, prediction_date)` — Merges follow-up changes, re-validates, re-runs `PlannerAgent.build_plan`, and returns the revised plan plus exact delta.
