# Docker Setup — Spend It Right

## Prerequisites
- Docker Desktop / Docker Engine with Docker Compose v2 (`docker compose`).
- CPU-only execution is used by default (no GPU required).
- Copy `.env.example` to `.env` and set `GEMINI_API_KEY` (optional; falls back cleanly to deterministic `MockLLMProvider` if omitted) and `JWT_SECRET`.

## Services (`docker-compose.yml`)
1. **`backend`** (`backend/Dockerfile`): Python 3.13-slim + FastAPI + Uvicorn + SQLite + Trend Scout, Influencer Intel, Campaign Auditor, MILP Planner, and LLM Orchestrator on port `8000`.
2. **`frontend`** (`frontend/Dockerfile`): Multi-stage Node 22 build + Nginx reverse proxy serving the React SaaS UI on port `3000` and forwarding `/api/*` to `backend:8000`.

## Commands
Start the full stack:
```bash
docker compose up --build
```
Local URLs once healthy:
- **Frontend UI**: `http://localhost:3000`
- **Backend API & Swagger Docs**: `http://localhost:8000/docs`
- **Health Check**: `http://localhost:8000/api/health`

Stop services (preserving the `spend_it_right_db` SQLite volume):
```bash
docker compose down
```
Remove containers and persistent database volume:
```bash
docker compose down -v
```

*(Note: The development host used to author these files did not have the `docker` CLI installed, so live `docker compose up --build` execution must be run on a Docker-enabled machine.)*
