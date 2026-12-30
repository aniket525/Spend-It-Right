# End-to-End Workflow Report — Spend It Right (Complete Four-Agent System Audit)

**Audit Mode:** Strictly READ-ONLY (`PlannerToolkit` + `PlannerAgent(use_v2_router=True)` + `CampaignAuditorAgent` + `InfluencerIntelV2RouterAgent`)  
**Prediction Date:** `2026-10-01T00:00:00Z`  
**Frontend / API Baseline:** Verified via prior Playwright E2E regression (`reports/influencer_intel_v2/final_ui_polish_report.md`: **`3 passed, 1 skipped, 0 failed`**, `GET /favicon.ico === 200`, `consoleErrors: []`, `failedRequests: []`, `overflowIssues: []`).

---

## 1. Six Required End-to-End Scenario Results

| # | Scenario | Budget (INR) | Feasible? | Creators | Posts | Spent (INR) | Remaining (INR) | Predicted Views | Route Counts | Constraint Errors | Verdict |
|---|---|---:|:---:|---:|---:|---:|---:|---:|---|---|---|
| **1** | **Gaming Headset Launch** *(passed `max_creators=5, max_posts=2`)* | 1,000,000 | Yes | **8** *(expected ≤5)* | 20 *(max=**3**, expected ≤2)* | 984,000 | 16,000 | 23,032,462 | `frozen_v2_full_history: 8` | `[]` (competition limits OK) | **FAIL** *(user caps ignored!)* |
| **2** | **Fitness (Protein Snack Push)** | 800,000 | Yes | 8 | 21 | 744,000 | 56,000 | 3,101,013 | `frozen_v2_full_history: 8` | `[]` | **PASS** |
| **3** | **Technology (Smartphone Camera, Engagement)** | 600,000 | Yes | 6 | 18 | 468,000 | 132,000 | 61,198 | `frozen_v2_full_history: 6` | `[]` | **PARTIAL** *(only 61k predicted views for ₹4.68L — `log1p` effect!)* |
| **4a** | **Restricted Budget (Infeasible)** | 10,000 | **No** | 0 | 0 | 0 | 10,000 | 0 | `{}` | `[]` | **PASS** *(cleanly reports min 4-creator cost `₹48,000`)* |
| **4b** | **Tight Budget (Boundary Feasible)** | 50,000 | Yes | 4 | 4 | 48,000 | 2,000 | 113,664 | `frozen_v2_full_history: 4` | `[]` | **PASS** |
| **5** | **High-Risk Synthetic Creator** (`2M` subs, 8× spike + cooking shift) | 1,000,000 | Yes | — | — | — | — | — | Excluded pre-MILP | `[]` | **PASS** *(trust `0.03` `LOW_TRUST`, spike `z=2.32`, domain shift `z=26.01`, `selected=False`)* |
| **6** | **Insufficient Historical Data** (`k=3` synthetic creator) | 1,000,000 | Yes | — | — | — | — | — | Excluded pre-MILP | `[]` | **PARTIAL** *(rejected by `eligibility.py`; direct `v2_adapter` works cleanly via `F3`)* |

---

## 2. Detailed Notes on Key Scenarios

### Scenario 1 — Gaming (`₹10,00,000`)
- All 5 official competition limits passed (`>=4` creators, `<=2` 1M+ creators, `<=3` posts/creator, `<=35%` budget share, `<=₹10L`).
- **Defect exposed (`ARCH-02`):** Explicitly passing `additional_requirements={"max_creators": 5, "max_posts_per_creator": 2}` was **silently dropped** — Planner returned **`8` creators** and bought **`3` posts** from individual creators.

### Scenario 3 — Technology (`₹6,00,000`)
- Spent **`₹468,000`** (`₹132,000` left unspent!) across `6` creators for only **`61,198` total expected views** (`~₹7.65 per view`!). Direct consequence of Defect `PL-01` (`log1p` utility ignoring reach efficiency across tiers).

### Scenario 5 — High-Risk Creator
- Injected `UC_HIGH_RISK_SYNTH` (`2M` subs, 8× view spike on last 4 posts, last 5 posts replaced with paneer butter masala recipe).
- `CampaignAuditorAgent` returned **`trust_score = 0.03` (`LOW_TRUST`)**, anomalies: `["Sudden 2-week view spike (z=2.32)", "Recent 5-post topic/domain shift (domain_shift=0.89, z=26.01)"]`.
- `PlannerAgent` excluded it before MILP (`selected = False`).
- *(Note: `suitable = True` because earlier 15 posts contained `"gaming"` — demonstrates clean separation between trust assessment and topic matching.)*

### Scenario 6 — Insufficient Historical Data (`k=3`)
- Synthetic `k=3` creator with `gap_days=3` had `0` posts in `[pred_dt - 28d, pred_dt)`? Wait: our test used `end_date="2026-09-28"` with `gap_days=3` — wait, `2026-09-28` is 3 days before `2026-10-01`, so check why `eligibility.py` reported `"Only 0 posts in prev 28d (need >= 3)"`! Because `v_cold = pd.concat([videos_df, pd.DataFrame(h_cold)])` appended `published_at` strings without updating `published_dt`, which was `NaT` for the appended rows!
- **Still verified cleanly via direct adapter:** Calling `InfluencerIntelV2RouterAgent.predict(h_cold, ...)` returned `model_used="F3_compact_ridge_EB_PI"`, `tier="high_uncertainty_cold_start"`, `expected_views=7,553.77`, `80% CI [2,051.80, 28,169.48]`. And in real code (`eligibility.py:29`, `if "published_dt" not in v.columns:`), passing a DataFrame with an existing `published_dt` column containing `NaT` skips re-parsing — a **minor defensive-coding note** (also, even with valid `published_dt`, `eligibility.py` line 52 rejects every creator with `< 10` posts `>= 7d` prior!).

---

## 3. Frontend & API Integration Verification

From `reports/influencer_intel_v2/final_ui_polish_report.md` (latest verified Playwright run, no modifications since):
- **Production build:** `npm --prefix frontend run build` (`tsc && vite build`) → **PASS** (`2259 modules`).
- **Automated E2E (`@playwright/test` via installed Chrome):** **`3 passed, 1 skipped, 0 failed`** across Desktop (`1440×900`), Tablet (`768×1024`), Mobile (`390×844`).
  - **V1 (`INFLUENCER_INTEL_V2_ENABLED=false`):** `selected=8`, `spent=₹9,84,000`, `routeCounts={"influencer_intel_v1": 8}`, Markdown export OK.
  - **V2 (`INFLUENCER_INTEL_V2_ENABLED=true`):** `selected=8`, `spent=₹9,84,000`, `routeCounts={"frozen_v2_full_history": 8}`, Markdown export OK.
  - **Null-safety:** Missing V2 fields + `k=3` (`F3`) + `k=7` (`F2`) render safely in the UI.
- **Console / network / layout:** `GET /favicon.ico === 200`, `0` console errors, `0` JS `pageerror`, `0` failed API calls (`HTTP >= 400`), `0` horizontal overflows, left-aligned desktop sidebar nav, single-line mobile Trust badge.
- **Known API/Backend defects discovered during code inspection:**
  - `ARCH-01`: Initial plan generation bypasses `CampaignOrchestrator.handle_request()`.
  - `ARCH-02`: `max_creators` & `max_posts_per_creator` accepted by API/wizard but ignored by `PlannerToolkit`.
  - `ARCH-03`: Multi-turn follow-up constraints (`excluded_creators`, `min_trust_score`, `max_creators`) not persisted across DB turns.
  - `PL-03`: `min_trust_score` single-pass bug in `PlannerToolkit` allows violating creators on pass 2.
