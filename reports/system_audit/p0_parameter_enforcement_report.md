# P0-3 Report — Creator Limits and Trust Threshold Enforcement

**Status:** **FIXED & VALIDATED (`5 / 5` unit tests + FastAPI `TestClient` integration `PASS`)**  
**Date:** 2026-12-30  
**Scope:** End-to-end parameter flow across `backend/routers/campaigns_router.py`, `backend/services/ai_service.py`, `scripts/orchestrator/planner_tools.py`, `scripts/planner/planner_agent.py`, and `scripts/planner/optimizer.py`. New permanent regression suite: `scripts/planner/test_p0_constraints.py`.

---

## 1. Root Causes Identified
1. **`max_creators` & `max_posts_per_creator` silently dropped:** Accepted by `CampaignCreateRequest` (`campaigns_router.py`), placed in `brief["additional_requirements"]` (`ai_service.py`), **never read** by `PlannerToolkit.generate_campaign_plan()`, `PlannerAgent.build_plan()`, or `optimizer.solve_budget_allocation()`.
2. **`min_trust_score` single-pass bypass:** `planner_tools.py:79-89` ran `build_plan()`, excluded only low-trust creators selected on **pass 1**, and re-ran `build_plan()` without passing `min_trust_score` — allowing **`The Mobile Indian` (`trust_score=39.3`)** to enter the campaign when `min_trust_score=85.0`!
3. **No `applied_limits` reflection in API responses:** Callers could not verify which constraints were actually enforced.

---

## 2. Exact Corrections (Full End-to-End Trace)
`API/UI Request → FastAPI (campaigns_router.py) → ai_service.py → PlannerToolkit → PlannerAgent → Pre-MILP Eligibility & Trust Filtering → MILP (optimizer.py) → API Response (applied_limits)`

| File | SHA-256 Before → After | Change |
|---|---|---|
| [`scripts/planner/optimizer.py`](file:///C:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/scripts/planner/optimizer.py) | `13c1da5f...` → `3dc1ba92...` | Added validated `max_creators: int \| None = None` constraint (`min_creators <= sum(y_i) <= max_creators`); validated `min_creators >= 1`, `max_posts_per_creator in [1, 3]`. |
| [`scripts/planner/planner_agent.py`](file:///C:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/scripts/planner/planner_agent.py) | `ed87e977...` → `193ba641...` | Added strict validation & pre-MILP enforcement for `max_creators`, `max_posts_per_creator`, `min_trust_score` (`effective_min_trust = max(low_trust_thresh, user_min_trust)`); clear infeasibility reasons when trust filtering breaks feasibility; emits `applied_limits`. |
| [`scripts/orchestrator/planner_tools.py`](file:///C:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/scripts/orchestrator/planner_tools.py) | `b343f9a5...` → `f4f662d2...` | Removed buggy single-pass `min_trust_score` re-run; forwards all three limits directly to `build_plan()`; supports `max_posts_per_creator` in `revise_campaign_plan()`; mirrors `applied_limits` inside `summary_metrics`. |
| [`backend/services/ai_service.py`](file:///C:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/backend/services/ai_service.py) | `649a4e7e...` → `d9f180d3...` | Forwards `max_creators`, `max_posts_per_creator`, and optional `min_trust_score` in both `generate_plan_for_campaign()` and `run_followup()`. |
| [`backend/routers/campaigns_router.py`](file:///C:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/backend/routers/campaigns_router.py) | `3544afcf...` → `f10bf8ba...` | Added optional `min_trust_score: float \| None = Field(default=None, ge=0.0, le=100.0)` to `GeneratePlanRequest` and exposed `applied_limits` in `_serialize_plan()` (zero DB migration needed). |

---

## 3. Before vs. After Validation Results

### Unit & Regression Suite (`scripts/planner/test_p0_constraints.py` — **`5 / 5 PASSED`**)
| Check | Before | After |
|---|---|---|
| `max_creators=5, max_posts_per_creator=2` | **`8` creators, `max_posts=3`** (silently ignored!) | **`selected=5`, `max_posts=2`**, `applied_limits` exact |
| `min_trust_score=85.0` | **Selected `The Mobile Indian` (`trust_score=39.3`)!** | **`violations=[]`, `tmi_present=False`** (`selected=5`, all `>= 85.0`) |
| `min_trust_score=99.0` (infeasible) | Generic HiGHS message | **`feasible=False`, `"Infeasible after trust filtering (18 creator(s) excluded for trust_score < 99.0; 4 remained): ..."`** |
| Invalid parameter values (`max_creators=2/True`, `max_posts=0/4`, `min_trust=-5/105/'abc'`) | Ignored | **7 / 7 rejected with `ValueError`** |
| `summary_metrics.applied_limits` | Missing | **Matches `plan["applied_limits"]` verbatim** |

### FastAPI Integration Check (`TestClient`, Isolated Temp SQLite DB)
- `POST /api/campaigns` (`max_creators=5, max_posts_per_creator=2`) → **`201 Created`**
- `POST /api/campaigns/{id}/generate-plan` (`min_trust_score=105`) → **`422 Unprocessable Entity`**
- `POST /api/campaigns/{id}/generate-plan` (`min_trust_score=85.0`) → **`200 OK`**:
  - `selected_creators = 5` (`<= 5`)
  - `max(posts_bought) = 2` (`<= 2`)
  - `min(trust_score) = 86.05` (`>= 85.0`)
  - `applied_limits = {"min_creators": 4, "max_creators": 5, "max_posts_per_creator": 2, "min_trust_score": 85.0, "effective_min_trust_score": 85.0, "max_million_plus_creators": 2, "max_budget_share_per_creator": 0.35}`
  *(Note: the one-liner's trailing `os.unlink(db.name)` threw Windows `WinError 32` strictly after `API_P03_PASS` printed because SQLAlchemy held an open pool handle; zero assertion failures.)*

---

## 4. Remaining Limitations (Outside P0 Scope)
- Multi-turn follow-up persistence of `min_trust_score` / `excluded_creators` in SQLite across separate HTTP turns remains a **P2** schema improvement (`ARCH-03`).
- Frontend UI does not yet expose an input slider for `min_trust_score` (API supports it cleanly; unrelated frontend components were left untouched per P0 rules).
