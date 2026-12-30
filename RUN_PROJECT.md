# Running Spend It Right Locally (Without Docker)

## 1. Backend (FastAPI)
From the project root:
```powershell
pip install -r requirements.txt
uvicorn backend.main:app --host 0.0.0.0 --port 8000 --reload
```
API docs: `http://localhost:8000/docs`

## 2. Frontend (React + Vite)
```powershell
cd frontend
npm install
npm run dev
```
Open: `http://localhost:5173` (Vite proxies `/api/*` to `http://localhost:8000`).

## 3. Running All Tests
```powershell
python tests/test_backend_e2e.py
python scripts/orchestrator/test_orchestrator.py
python scripts/orchestrator/test_live_gemini.py
python scripts/planner/test_planner_agent.py
```
