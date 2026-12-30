# Spend It Right
### AI-Powered Influencer Investment & Campaign Planning Platform

**Make Every Creator Investment Count.**

Spend It Right is an AI-powered influencer discovery and campaign planning platform developed for the **IIT Guwahati EnCode 2027 Spend It Right problem statement**.

The platform helps businesses make informed influencer marketing decisions by analysing creator performance, audience metrics, engagement patterns and campaign requirements.

Given a campaign brief and a fixed budget, Spend It Right helps determine:
- Which creators are suitable for a campaign.
- How much budget each creator should receive.
- How many posts should be purchased.
- What performance range can reasonably be expected.

---

## 1. Project Overview

Influencer marketing decisions often involve uncertainty. A creator with a large audience does not necessarily deliver the best campaign results.

Spend It Right addresses this challenge through multiple AI agents and an intelligent campaign planning system.

The platform combines creator performance prediction, trend analysis, engagement auditing and budget optimisation to support data-driven campaign decisions.

## 2. Key Features

- **AI-Powered Creator Evaluation:** Analyses creator performance against their usual performance baseline.
- **Trend Discovery:** Tracks topic growth across frozen trend topics.
- **Unseen Creator Prediction:** Supports performance prediction for creators excluded from model training.
- **Campaign Auditing:** Identifies unusual engagement patterns, posting gaps and domain drift.
- **Intelligent Budget Allocation:** Optimises campaign expenditure under budget and campaign constraints.
- **Performance Forecasting:** Provides expected performance ranges with prediction intervals.
- **Conversational AI:** Processes campaign briefs, explains recommendations and handles follow-up requests.
- **Multi-Agent Coordination:** Combines specialised agents to support campaign planning.

## 3. AI Architecture

Spend It Right uses a multi-agent architecture in which specialised agents perform different tasks.

### Agent 1 — Trend Scout

- Forecasts four-week topic growth.
- Works across 65 frozen topics.
- Uses historical topic information to identify emerging trends.

### Agent 2 — Influencer Intel

- Predicts creator-level video view performance.
- Evaluates performance relative to usual creator baselines.
- Uses logarithmic performance ratios.
- Provides calibrated 80% prediction intervals.
- Supports unseen creator performance evaluation.

### Agent 3 — Campaign Auditor

- Detects unusual engagement patterns.
- Identifies significant engagement spikes.
- Checks posting gaps and domain drift.
- Evaluates creator suitability.

### Agent 4 — Intelligent Planner

Coordinates the outputs of the specialised agents.

Its responsibilities include:
- Resolving disagreements between agent outputs.
- Calculating risk-adjusted reach using logarithmic transformations.
- Solving campaign allocation problems using Mixed-Integer Linear Programming (MILP).
- Enforcing campaign budget and posting constraints.

### Agent 5 — LLM Orchestrator

- Extracts structured information from campaign briefs.
- Explains campaign recommendations.
- Handles conversational follow-ups.
- Maintains numerical consistency.
- Uses Gemini 3 Flash Preview with a deterministic MockLLMProvider for controlled testing and fallback scenarios.

### Overall Workflow

```text
          Campaign Brief
                |
                v
          LLM Orchestrator
                |
                v
       Multi-Agent Coordination
                |
       +--------+---------+
       |        |         |
       v        v         v
     Trend   Influencer  Campaign
     Scout     Intel     Auditor
       |        |         |
       +--------+---------+
                |
                v
       Intelligent Planner
                |
                v
       Budget Optimisation
                |
                v
     Campaign Recommendations
```

## 4. Dataset

The project uses a curated Indian YouTube creator dataset.

| Dataset Component | Available Data |
|---|---:|
| Verified creators | 300 |
| Content domains | 12 |
| Video records | 12,000 |
| Videos per creator | 40 |
| Unseen creators | 10% held out |
| Frozen trend topics | 65 |

### Dataset Components

- `data/master_creators.csv` — Master creator dataset.
- `data/processed/processed_videos.csv` — Processed video records.
- `data/unseen_creators.csv` — Creators held out for unseen-creator evaluation.
- `models/trend_scout/frozen_topics.csv` — Frozen trend topics.

The dataset uses temporal training, tuning and testing splits to support controlled model evaluation.

## 5. Technology Stack

| Component | Technology |
|---|---|
| Frontend | React |
| Frontend tooling | Vite |
| Backend | Python, FastAPI |
| API Server | Uvicorn |
| AI Integration | Google Gemini API |
| AI Model | Gemini 3 Flash Preview |
| Optimisation | SciPy MILP |
| Testing | Python, Playwright |
| Containerisation | Docker |

## 6. Project Structure

```text
Spend-It-Right/
│
├── backend/             # FastAPI backend
├── frontend/            # React frontend
├── data/                # Creator and video datasets
├── models/              # Model-related files
├── reports/             # Evaluation and project reports
├── scripts/             # AI agents and orchestration
├── tests/               # Automated tests
│
├── .env.example         # Environment configuration template
├── .gitignore
├── docker-compose.yml
├── requirements.txt
├── API_DOCUMENTATION.md
├── ARCHITECTURE.md
├── RUN_PROJECT.md
├── TESTING_REPORT.md
└── README.md
```

## 7. Installation and Setup

### Prerequisites

Install the following before running the project:

- Python
- Node.js and npm
- Git
- A Gemini API key for live Gemini integration

### Step 1 — Clone the Repository

```powershell
git clone https://github.com/aniket525/Spend-It-Right.git
cd Spend-It-Right
```

### Step 2 — Install Backend Dependencies

From the project root:

```powershell
pip install -r requirements.txt
```

### Step 3 — Configure Environment Variables

Create your local environment file using the example:

```powershell
Copy-Item .env.example .env
```

Open `.env` and configure the required API credentials and application settings.

Do not upload your actual `.env` file or expose API keys publicly.

### Step 4 — Install Frontend Dependencies

```powershell
cd frontend
npm install
```

## 8. How to Run the Project

The backend and frontend run separately during local development.

### Terminal 1 — Start the Backend

From the project root:

```powershell
uvicorn backend.main:app --host 0.0.0.0 --port 8000 --reload
```

Backend address:

`http://localhost:8000`

API documentation:

`http://localhost:8000/docs`

### Terminal 2 — Start the Frontend

Open another terminal:

```powershell
cd frontend
npm run dev
```

Frontend address:

`http://localhost:5173`

The Vite development server proxies `/api/*` requests to the backend at port `8000`.

## 9. How to Use Spend It Right

The intended campaign-planning workflow is:

1. Start the backend and frontend.
2. Open the application in your browser.
3. Provide the campaign requirements and available advertising budget.
4. Evaluate suitable creators using the platform's creator intelligence capabilities.
5. Analyse creator performance and campaign suitability.
6. Use the Intelligent Planner to calculate campaign allocations.
7. Review the resulting creator recommendations, budget distribution and expected performance.

## 10. Testing

The project contains automated tests for backend functionality, orchestration, live Gemini integration and planner behaviour.

Run the tests from the project root.

### Backend End-to-End Tests

```powershell
python tests/test_backend_e2e.py
```

### Orchestrator Tests

```powershell
python scripts/orchestrator/test_orchestrator.py
```

### Live Gemini Integration Tests

```powershell
python scripts/orchestrator/test_live_gemini.py
```

### Planner Regression Tests

```powershell
python scripts/planner/test_planner_agent.py
```

### Frontend Tests

The frontend also contains Playwright-based acceptance and null-safety tests.

Refer to the frontend Playwright configuration for the available test commands.

## 11. Docker Setup

Docker configuration is available through `docker-compose.yml`.

To build and start the configured services:

```powershell
docker compose up --build
```

Refer to `DOCKER_SETUP.md` for additional Docker instructions.

## 12. Documentation

Additional project documentation:

- `API_DOCUMENTATION.md` — API endpoints and integration details.
- `ARCHITECTURE.md` — System architecture.
- `IMPLEMENTATION_PLAN.md` — Implementation planning.
- `IMPLEMENTATION_REPORT.md` — Implementation report.
- `TESTING_REPORT.md` — Testing information.
- `RUN_PROJECT.md` — Local execution instructions.
- `DOCKER_SETUP.md` — Docker setup instructions.

## 13. Known Limitations

- The current verified dataset covers YouTube creators only.
- Gemini 3 Flash Preview experienced upstream HTTP 503 high-demand errors during testing. Automatic fallback to the deterministic MockLLMProvider is configured for API error scenarios.
- Live Razorpay keys are optional; development mode uses HMAC-SHA256 backend signature verification.
- Docker daemon execution was not performed on the original authoring host because the Docker CLI was not installed on that machine.

---

## Project Information

**Project:** Spend It Right

**Category:** AI-Powered Influencer Discovery and Campaign Planning

**Repository:** [GitHub — Spend It Right](https://github.com/aniket525/Spend-It-Right)

**Tagline:** Make Every Creator Investment Count.