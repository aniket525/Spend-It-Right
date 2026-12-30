# PROJECT AUDIT — Spend It Right (EnCode 2027)

**Audit Date**: 2026-12-27  
**Repository**: `C:\Users\Nitro V\.gemini\antigravity\scratch\spend-it-right`

---

## 1. Existing Implementation Status
The core data engineering, ML modeling, competition compliance, constrained MILP optimization, and LLM orchestration layers are **complete, tested, and frozen** against the IITG *Spend It Right* problem statement. No web backend, transactional database, frontend UI, or Docker containerization exists yet.

---

## 2. Completed Components
- **Data (`data/`)**:
  - `data/master_creators.csv` (300 verified Indian YouTube creators across 12 domains and 5 rate-card bands).
  - `data/master_videos.csv` & `data/processed/processed_videos.csv` (12,000 videos, 40 latest per creator, 0 missing likes, 0 duplicate video IDs).
  - `unseen_creators.csv` (10% / 30 unseen creators excluded from training and tuning) and `reproducibility_config.json`.
- **Specialized AI Agents (`scripts/`, `models/`)**:
  - **Trend Scout** (`scripts/trend_scout/trend_scout_agent.py`, `models/trend_scout/frozen_topics.csv` with 65 frozen topics, `HistoricalAverage` 4-week growth forecasting).
  - **Influencer Intel** (`scripts/influencer_intel_agent.py`, `models/influencer_intel/influencer_intel_model.joblib` predicting `log((views+1)/(usual+1))` and calibrated 80% prediction intervals).
  - **Campaign Auditor** (`scripts/campaign_auditor/campaign_auditor_agent.py`, `content_classifier.joblib`, `isolation_forest.joblib` for anomaly detection, trust scoring, and brief suitability).
- **Intelligent Planner (`scripts/planner/`)**:
  - `planner_agent.py`, `optimizer.py` (`scipy.optimize.milp`), `eligibility.py`, `rate_card.py`, `baselines.py`, and `models/planner/planner_config.json`.
  - Enforces all 5 IITG constraints (`>=4` creators, `<=2` 1M+ creators, `<=3` posts/creator, `<=35%` budget/creator, `<= total_budget`).
- **LLM Orchestrator (`scripts/orchestrator/`, `models/orchestrator/`)**:
  - `orchestrator_agent.py`, `planner_tools.py`, `schemas.py`, `llm_provider.py` (`GeminiHTTPProvider` using `gemini-3-flash-preview`, `OpenAICompatibleHTTPProvider`, and deterministic `MockLLMProvider`).
  - `18/18` mock tests and live `gemini-3-flash-preview` integration tests pass.

---

## 3. Missing Components
1. **Backend Web API (`backend/`)**: FastAPI REST service for auth, users, subscriptions, campaigns, async/tracked plan generation, follow-up conversations, approvals, reports, and usage tracking.
2. **Transactional Database (`database/`)**: SQLite + SQLAlchemy tables for `users`, `campaigns`, `campaign_plans`, `subscriptions`, `payments`, and `usage_logs` (kept separate from CSV datasets and `.joblib` artifacts).
3. **Authentication & Subscription Architecture**: Password hashing (`bcrypt`/`passlib`), JWT session tokens, 7-day free trial tracking, Starter/Professional/Enterprise plans, Razorpay signature/webhook verification + clearly labelled development payment mode + controlled IITG judge/evaluator demo mode.
4. **Frontend SaaS Application (`frontend/`)**: React + Vite + Tailwind CSS SaaS landing page (white background, soft pink/coral & light cyan accents, creator cards, workflow, pricing, FAQ, footer) + authenticated dashboard (Overview, Create Campaign multi-step wizard, My Campaigns, Creator Recommendations, AI Insights, Reports, Subscription, Settings, Final Spending Plan Dashboard, Interactive AI Assistant).
5. **Docker & Documentation**: `backend/Dockerfile`, `frontend/Dockerfile`, `docker-compose.yml`, `.dockerignore`, `.env.example`, `DOCKER_SETUP.md`, `RUN_PROJECT.md`, `API_DOCUMENTATION.md`, `ARCHITECTURE.md`, `ENVIRONMENT_SETUP.md`, and updated `README.md`.

---

## 4. Existing Dependencies & Host Runtimes
- **Python**: `3.13.3` with `fastapi`, `uvicorn`, `sqlalchemy`, `pyjwt` (`jwt`), `passlib`, `bcrypt`, `httpx`, `pydantic`, `scipy`, `scikit-learn`, `pandas`, `numpy`, `python-dotenv`, `joblib`.
- **Node.js**: `v24.15.0` and `npm 11.14.1`.
- **Docker**: `docker` / `docker compose` CLI is **not installed** on the current Windows host (`CommandNotFoundException`). Dockerfiles and `docker-compose.yml` can be authored and syntax-checked, while live container execution (`docker compose up --build`) must be noted as requiring a Docker-enabled host.

---

## 5. Current Execution Workflow
Currently executed solely via standalone Python CLI scripts:
- `python scripts/planner/test_planner_agent.py`
- `python scripts/orchestrator/test_orchestrator.py`
- `python scripts/orchestrator/test_live_gemini.py`

---

## 6. Integration Problems Identified & Status
- **Stage 7 Trend Scout & Scale Issues**: Already resolved in `planner_agent.py` (causal creator-specific frozen-topic matching + `log1p` reach normalization).
- **Gemini 3.8 Flash `503 UNAVAILABLE`**: Upstream capacity issue documented in `reports/orchestrator/gemini_503_diagnostic_report.md`; primary Gemini model is `gemini-3-flash-preview`.
- **Live Key Security**: `.env` contains `YOUTUBE_API_KEY` and `GEMINI_API_KEY`; backend must never expose `.env` keys or raw `.joblib` files via public endpoints.

---

## 7. Recommended Implementation Sequence
1. **Stage 2–3**: Build `backend/` (FastAPI + SQLAlchemy SQLite DB, JWT auth, 7-day trial + evaluator demo mode, Razorpay/dev payment verification, campaign CRUD).
2. **Stage 4–6**: Connect `PlannerToolkit` + `CampaignOrchestrator` to backend endpoints (`/generate-plan`, `/follow-up`, `/approve`, `/reports/{id}`, `/subscription/*`) with execution timings and LLM cost tracking.
3. **Stage 5 (Frontend)**: Build `frontend/` (React + Vite + Tailwind) implementing the SaaS landing page, auth/trial UX, multi-step campaign wizard, Final Spending Plan Dashboard (with Recharts allocation chart & agent insights), and interactive AI assistant.
4. **Stage 7**: Add `backend/Dockerfile`, `frontend/Dockerfile`, `docker-compose.yml`, `.dockerignore`, `.env.example`, `requirements.txt`.
5. **Stage 8–10**: Run full backend + frontend build + E2E API tests + existing Stage 4–8 ML/Orchestrator regression tests, and write all required docs (`README.md`, `DOCKER_SETUP.md`, `RUN_PROJECT.md`, `API_DOCUMENTATION.md`, `ARCHITECTURE.md`, `ENVIRONMENT_SETUP.md`).
