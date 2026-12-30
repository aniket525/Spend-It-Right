# System Architecture — Spend It Right

## Overview
Spend It Right separates **transactional web state** (`database/spend_it_right.db`), **frozen ML datasets & models** (`data/`, `models/`), **specialized AI agents & MILP Planner** (`scripts/`), **FastAPI backend** (`backend/`), and **React SaaS frontend** (`frontend/`).

```
React SPA (frontend/)
   ↓ /api/* (JWT Bearer)
FastAPI Backend (backend/)
   ├── Auth & Trial/Subscription (SQLAlchemy + SQLite)
   └── AIServiceManager
         ├── CampaignOrchestrator (scripts/orchestrator/) [Gemini 3 Flash Preview / Mock]
         └── PlannerToolkit -> PlannerAgent (scripts/planner/)
               ├── TrendScoutAgent (65 frozen topics, 4w growth)
               ├── InfluencerIntelAgent (Ridge + 80% prediction intervals)
               ├── CampaignAuditorAgent (Isolation Forest + suitability + trust)
               └── MILP Optimizer (scipy.optimize.milp + 5 IITG constraints + rate card)
```

## Key Invariants
1. **No LLM Fabrication**: All view predictions, trust scores, growth forecasts, rate-card prices, and post allocations come strictly from Python ML/MILP components.
2. **Causal Evaluation**: All agent predictions use strictly historical data prior to `prediction_date` (`2026-10-01T00:00:00Z`).
3. **Human-in-the-Loop**: Approval marks a plan as reviewed without triggering real-world creator payouts.
