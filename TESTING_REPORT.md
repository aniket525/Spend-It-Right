# TESTING REPORT — Spend It Right

**Date**: 2026-12-28

| Suite | Command | Result | Key Evidence |
|---|---|---|---|
| **Pricing Estimator Unit Tests** | `python tests/test_pricing_estimator.py` | **PASS (100%)** | `mega_high: ₹10,82,000`, `mega_low: ₹97,000` (both benchmark `₹3,00,000`), `small: ₹2,500` |
| **Backend E2E Suite** | `python tests/test_backend_e2e.py` | **PASS (18/18)** | Auth, trial, edit without duplicate, plan versions, settings, AI status, Fashion filter, pagination (`total=300`, `page_size=500` accepted), pricing attached, GST checkout, server-side test payment, failed payment, duplicate rejection, cross-user isolation, account deletion |
| **Orchestrator Mock Suite** | `python scripts/orchestrator/test_orchestrator.py` | **PASS (18/18)** | NL extraction, clarifications, agent disagreement, follow-up, numerical integrity, failure handling, reproducibility |
| **Stage 7 Planner Regression** | `python scripts/planner/test_planner_agent.py` | **PASS** | `8` creators, `INR 984,000`, `constraint_errors=[]`, infeasible test passed |
| **Live Gemini Integration** | `python -u scripts/orchestrator/test_live_gemini.py` | **PASS (`EXECUTED`)** | `gemini-3-flash-preview` live NL extraction, clarification, follow-up (`₹10L -> ₹12L`), integrity passed |
| **Frontend Production Build** | `cd frontend && npm run build` | **PASS** | `tsc && vite build` (`2259` modules transformed in `5.84 s`, `0` errors) |
| **Docker Compose Runtime** | `docker compose up --build` | **BLOCKED (Host)** | `docker` CLI not installed on this Windows host |

## Preservation Verification
- Original datasets (`data/master_creators.csv`, `data/master_videos.csv`, `data/processed/processed_videos.csv`, `unseen_creators.csv`): **Untouched**.
- Frozen ML artifacts (`models/influencer_intel/`, `models/trend_scout/`, `models/campaign_auditor/`, `models/planner/`): **Untouched**.
- Previous evaluation reports (`reports/planner/`, `reports/orchestrator/`): **Preserved**.
