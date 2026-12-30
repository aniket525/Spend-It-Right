# Architecture Audit — Spend It Right (Complete Four-Agent System Audit)

**Audit Mode:** Strictly READ-ONLY (zero code, model, dataset, config, or frontend mutations)  
**Repository:** `C:\Users\Nitro V\.gemini\antigravity\scratch\spend-it-right`  
**Audit Date:** 2026-12-30  
**Frozen V2 SHA-256 Verified:** `7bb86f3bc146dd4e9c7438b2635ed387c8d3f4484004461b00dc0e798dc29625` (`MATCH`)  
**Default Feature Flag:** `backend.config.INFLUENCER_INTEL_V2_ENABLED == False` (legacy v1 active by default)

---

## 1. End-to-End Architecture Map

```mermaid
flowchart TD
    U["User / Brand Manager (Web UI)"] --> FE["React + Vite Frontend\n(frontend/src/api.ts, SpendingPlanDashboard.tsx)"]
    FE -->|"REST JSON + Bearer JWT"| BE["FastAPI Backend\n(backend/main.py, campaigns_router.py)"]
    BE -->|"Initial Plan: POST /api/campaigns/{id}/generate-plan"| AIS["AIServiceManager\n(backend/services/ai_service.py)"]
    BE -->|"Follow-Up: POST /api/campaigns/{id}/follow-up"| AIS
    AIS -->|"Initial Plan bypasses handle_request()"| TK["PlannerToolkit\n(scripts/orchestrator/planner_tools.py)"]
    AIS -->|"Follow-Up invokes handle_request()"| ORCH["CampaignOrchestrator\n(scripts/orchestrator/orchestrator_agent.py)"]
    ORCH -->|"JSON extract / text format"| LLM["BaseLLMProvider\n(GeminiHTTPProvider gemini-3-flash-preview\nor MockLLMProvider fallback)"]
    ORCH --> TK
    TK --> PL["PlannerAgent\n(scripts/planner/planner_agent.py)"]
    PL --> EL["eligibility.py\n(>=3 posts prev 28d, >=10 posts >=7d lag)"]
    PL --> TS["TrendScoutAgent\n(HistoricalAverage smoothing formula)"]
    PL --> II["InfluencerIntelAgent (v1, default OFF)\nor InfluencerIntelV2RouterAgent (flag ON)"]
    PL --> CA["CampaignAuditorAgent\n(MultiSignalMaxZ + content_classifier.joblib)"]
    TS --> OPT["optimizer.py (scipy.optimize.milp)\nlog1p utility * trend_boost * trust/100"]
    II --> OPT
    CA --> OPT
    OPT --> PR["pricing_estimator.py\n(display-only market estimate)"]
    OPT --> DB["SQLite Database\n(CampaignPlan versions, UsageLog, Messages)"]
    DB --> FE
```

---

## 2. Actual Component Inventory

| Layer | Component | Implementation File | Runtime Artifacts / Models | Status |
|---|---|---|---|---|
| **Dataset** | 300 creators, 12,000 videos, 12 domains | `data/master_creators.csv`, `data/processed/processed_videos.csv` | Static CSV snapshot (no live YouTube ingestion / no external creator discovery) | **PARTIAL** |
| **Frontend** | React + TypeScript + Tailwind SPA | `frontend/src/api.ts`, `SpendingPlanDashboard.tsx`, `DashboardShell.tsx`, `CampaignWizard.tsx` | Built `dist/`; Playwright E2E `3 passed, 1 skipped, 0 failed` | **PASS** |
| **Backend API** | FastAPI + SQLAlchemy + SQLite | `backend/main.py`, `backend/config.py`, `backend/routers/campaigns_router.py`, `backend/services/ai_service.py` | `database/spend_it_right.db`; JWT auth, trial limits, plan versioning, Markdown/JSON export | **PARTIAL** |
| **LLM Orchestrator** | Brief extraction, follow-up routing, explanation formatting | `scripts/orchestrator/orchestrator_agent.py`, `llm_provider.py`, `planner_tools.py` | `gemini-3-flash-preview` (Free Tier RPD=20 quota-blocked → `MockLLMProvider` fallback) | **PARTIAL** |
| **Agent 1: Trend Scout** | 4-week topic growth ranking | `scripts/trend_scout/trend_scout_agent.py`, `topic_mapper.py` | `models/trend_scout/frozen_topics.csv` (65 topics), `model_config.json`; `trend_scout_ridge_model.joblib` loaded **unused** | **PARTIAL** |
| **Agent 2: Influencer Intel** | View forecast + 80% PI | `scripts/influencer_intel_agent.py` (v1) / `scripts/influencer_intel_cold_start/v2_router_adapter.py` (v2) | Frozen v2 Ridge (`7bb86f...`), cold-start bundle (`F3`/`F2`, `57a50a...`) | **PARTIAL** |
| **Agent 3: Campaign Auditor** | Anomaly trust score + brief suitability | `scripts/campaign_auditor/campaign_auditor_agent.py`, `features.py` | `content_classifier.joblib`, `trust_scaler_stats.json`; `isolation_forest.joblib` on disk **unused** | **PARTIAL** |
| **Agent 4: Intelligent Planner** | Exact MILP budget allocator | `scripts/planner/planner_agent.py`, `optimizer.py`, `eligibility.py`, `rate_card.py`, `baselines.py` | `models/planner/planner_config.json` (`scipy.optimize.milp`) | **FAIL** |

---

## 3. Structural Coupling & Integration Gaps Found

### Defect ARCH-01 — Initial Campaign Plan Bypasses `CampaignOrchestrator.handle_request()` (`MEDIUM`)
- **Evidence:** `backend/services/ai_service.py:229` calls `toolkit.generate_campaign_plan(brief, ...)` directly, then invokes `orch.provider.generate_text(...)` only to rephrase `_build_grounded_explanation`. By contrast, `/follow-up` (`ai_service.py:332`) goes through `orch.handle_request()`.
- **Root cause:** Web wizard collects structured form fields, so extraction was bypassed in `ai_service.py`.
- **Impact:** Initial web plans do not exercise LLM brief extraction or dynamic agent selection; there is no unified orchestration path between structured and natural-language campaign creation.
- **Recommended fix:** Route both structured and NL requests through a single orchestrator entry point (with a structured-brief fast path inside `CampaignOrchestrator`).
- **How to test:** Assert `POST /api/campaigns/{id}/generate-plan` logs a consistent orchestrator execution trace including agent-invocation decisions.

### Defect ARCH-02 — UI/API Parameters `max_creators` and `max_posts_per_creator` Are Silently Dropped (`HIGH`)
- **Evidence:**
  - `backend/routers/campaigns_router.py:27-28` accepts and stores `max_creators` (4–50) and `max_posts_per_creator` (1–3).
  - `backend/services/ai_service.py:224-227` places both inside `brief["additional_requirements"]`.
  - `scripts/orchestrator/planner_tools.py:48-76` reads only `excluded_creators`, `target_duration_seconds`, and `min_trust_score` — **never** `max_creators` or `max_posts_per_creator`.
  - Executed Scenario 1 (`additional_requirements={"max_creators": 5, "max_posts_per_creator": 2}`) returned **`8` creators** and **`max_posts_bought = 3`**.
- **Root cause:** Missing plumbing between `PlannerToolkit.generate_campaign_plan`, `PlannerAgent.build_plan`, and `solve_budget_allocation`.
- **Impact:** Brand-manager limits entered in the UI wizard or requested via follow-up (`"reduce the number of creators"`) are silently ignored.
- **Recommended fix:** Pass `max_creators` and `max_posts_per_creator` through `PlannerAgent.build_plan` into `optimizer.solve_budget_allocation` (`sum(y_i) <= max_creators`, `p_ub <= min(3, max_posts_per_creator)`).
- **How to test:** Re-run Scenario 1 with `max_creators=5, max_posts_per_creator=2` and verify `len(selected) <= 5` and `max(posts_bought) <= 2`.

### Defect ARCH-03 — Multi-Turn Follow-Up Constraints Are Not Persisted in DB (`MEDIUM`)
- **Evidence:** `backend/services/ai_service.py:317-328` rebuilds `base_brief` strictly from `campaign_dict` columns (`budget_inr`, `topics`, `avoid`). `campaigns_router.py:366-369` updates only `budget_inr`, `topics_json`, and `avoid_json` on revised plans — `excluded_creators`, `min_trust_score`, and `max_creators` are lost on the next follow-up turn.
- **Root cause:** Missing `additional_requirements_json` persistence on the `Campaign` SQLAlchemy table.
- **Recommended fix:** Persist `additional_requirements_json` (or derive active brief from latest `CampaignPlan` metadata) across turns.
- **How to test:** Follow up turn 1 `"exclude TGR SUVO"`, turn 2 `"increase budget to 12 lakh"`, and verify `TGR SUVO` remains excluded.

### Defect ARCH-04 — Cold-Start V2 Router Is Unreachable Through `PlannerAgent` (`MEDIUM`)
- **Evidence:** `scripts/planner/planner_agent.py:72-75` enforces `min_earlier_posts_7d_lag=10` via `filter_eligible_creators` before invoking `InfluencerIntelV2RouterAgent`. Every scenario ran with `route_counts={"frozen_v2_full_history": N}` (`k < 10` routes `F3`/`F2`/`baseline_zero_history` were never invoked).
- **Root cause:** Competition evaluation rule requires `>= 10` earlier posts for scoring, so the same hard pre-filter is applied unconditionally inside live app planning.
- **Impact:** Live users evaluating newer creators (`k = 1..9`) see a pre-rejection instead of the validated cold-start fallback router.
- **Recommended fix:** Keep `min_earlier_posts_7d_lag=10` strictly in benchmark/compliance evaluation scripts, and allow optional cold-start inclusion (`use_cold_start_routes=True` with clear UI disclosure) in exploratory live planning.
- **How to test:** Inject a `k=3` active creator (`>= 3` posts in prev 28d? Note `k=3` with all 3 posts in `[pred-28d, pred-7d]`) and verify `F3_compact_ridge_EB_PI` executes end-to-end.

### Defect ARCH-05 — No External Creator Discovery / Static Dataset Boundary (`INFO / PARTIAL`)
- **Evidence:** `GET /api/creators` (`ai_service.py:114-179`) serves only the static 300-row `data/master_creators.csv`. There is no YouTube API search endpoint or live ingestion route.
- **Honesty note:** Unseen-creator ML generalization (`30/300` holdout) is NOT external creator discovery. Also note the IITG PDF page 11 explicitly states: *"What we are not looking for: A creator search engine"*.

### Defect ARCH-06 — Workspace Not Under Git Version Control (`LOW`)
- **Evidence:** `models/influencer_intel_v2/freeze_manifest.json` records `"git_commit": "NOT_A_GIT_REPO"`.
- **Competition impact:** Day 12 submission (PDF page 10) expects a GitHub commit ID recorded prior to final test.
- **Recommended fix:** Initialize a Git repository (excluding `.env`, SQLite DB, and large caches) and tag freeze commits cleanly.

---

## 4. Architecture Status Verdict

| Criterion | Status | Evidence Summary |
|---|---|---|
| Clean separation of ML agents, Planner, Orchestrator, Backend, Frontend | **PASS** | Distinct modules under `scripts/`, `backend/`, `frontend/` |
| Zero secret exposure / isolated API key handling | **PASS** | `x-goog-api-key` header via `.env`; no keys printed or hardcoded |
| Frozen v2 SHA-256 & default-OFF flag integrity | **PASS** | `7bb86f...` exact match; `INFLUENCER_INTEL_V2_ENABLED == False` |
| Consistent orchestration & parameter propagation | **PARTIAL** | Initial plan bypasses `handle_request()`; `max_creators` & `max_posts_per_creator` dropped |
| Version control / reproducibility commit trail | **FAIL** | `NOT_A_GIT_REPO` |
