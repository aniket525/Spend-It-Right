# Influencer Intel Audit — Spend It Right (Complete Four-Agent System Audit)

**Audit Mode:** Strictly READ-ONLY  
**Implementations:**
- **v1 (default in `backend/config.py`):** `scripts/influencer_intel_agent.py` (`Ridge_a10`, 18 features)
- **v2 (frozen, behind `INFLUENCER_INTEL_V2_ENABLED=true`):** `models/influencer_intel_v2/` (`FS3_plus_format__Ridge_a100` + `blend_std_asym_trainOOF_cal`, 44 features)
- **v2 Cold-Start Router Adapter:** `scripts/influencer_intel_cold_start/v2_router_adapter.py` + `cold_start_router.py`

**Frozen V2 SHA-256 Verified:** `7bb86f3bc146dd4e9c7438b2635ed387c8d3f4484004461b00dc0e798dc29625` (`MATCH`)  
**Overall Agent Status:** **PARTIAL** *(solid v2 MAE & interval gains over v1/baseline and clean cold-start routing, but 95% creator-cluster CIs cross zero on `final_test`, LLM baseline is 23/200 incomplete, default flag keeps v1 active, and cold-start routes are bypassed inside `PlannerAgent`)*

---

## 1. Official Locked `final_test` Performance (`reports/influencer_intel_v2/final_evaluation.md`)

Target: `log((actual_views + 1) / (usual_views + 1))`, 1,000-rep creator-cluster bootstrap (`seed=42`).

| Slice | Model | Posts | Creators | MAE | % Imp vs Base | 95% Bootstrap CI vs Base | CI > 0? | 80% Cov | Mean Width |
|---|---|---:|---:|---:|---:|---|:---:|---:|---:|
| Trained creators | Usual-result baseline | 1,230 | 145 | 0.91175 | 0.000% | — | — | 79.02% | 2.6547 |
| Trained creators | Influencer Intel v1 | 1,230 | 145 | 0.91354 | -0.196% | `[-0.03151, +0.02828]` | No | 77.56% | 2.8238 |
| Trained creators | **Influencer Intel v2** | 1,230 | 145 | **0.88775** | **+2.633%** | `[-0.02100, +0.07625]` | **No** | **77.97%** | **2.5220** |
| Unseen (all history) | Usual-result baseline | 171 | 17 | 0.86697 | 0.000% | — | — | 80.12% | 2.6547 |
| Unseen (all history) | Influencer Intel v1 | 171 | 17 | 0.86416 | +0.325% | `[-0.04802, +0.05436]` | No | 78.95% | 2.8238 |
| Unseen (all history) | **Influencer Intel v2** | 171 | 17 | **0.77645** | **+10.441%** | `[-0.02613, +0.19882]` | **No** | **80.70%** | **2.5386** |
| Unseen (`latest_3`) | Usual-result baseline | 171 | 17 | 0.86697 | 0.000% | — | — | 80.12% | 2.6547 |
| Unseen (`latest_3`) | Influencer Intel v1 | 171 | 17 | 0.88353 | -1.910% | `[-0.04512, +0.01162]` | No | 76.61% | 2.8238 |
| Unseen (`latest_3`) | Raw frozen v2 (no router) | 171 | 17 | **0.97859** | **-12.874%** | `[-0.25322, +0.00332]` | **No** | **65.50%** | 2.1815 |
| Combined | Usual-result baseline | 1,401 | 162 | 0.90629 | 0.000% | — | — | 79.16% | 2.6547 |
| Combined | Influencer Intel v1 | 1,401 | 162 | 0.90751 | -0.135% | `[-0.02952, +0.02964]` | No | 77.73% | 2.8238 |
| Combined | **Influencer Intel v2** | 1,401 | 162 | **0.87416** | **+3.545%** | `[-0.01315, +0.08531]` | **No** | **78.30%** | **2.5240** |

### Prompted Gemini LLM Baseline (`reports/influencer_intel_v2/llm_baseline_report.md`)
- **Completion status:** **`23 / 200`** (`13` training + `10` unseen creators; `177` blocked by Free Tier daily quota `HTTP 429 RESOURCE_EXHAUSTED, limit: 20/day` for `gemini-3-flash`).
- **On the 23 completed rows only (NOT statistically representative of 200):** Baseline `0.71293`, Gemini LLM `0.79379` (`-11.341%`), v1 `0.68017`, **v2 `0.58042`** (`+26.879%` vs Gemini LLM, CI `[+0.03144, +0.40797]`).
- **Official status:** **`NOT TESTED` / `NOT VERIFIED`** for the full 200-post requirement.

---

## 2. Executed Live Routing & Validation Checks (Read-Only)

Tested `InfluencerIntelV2RouterAgent` against a real creator with `>= 15` eligible posts published `<= 2026-09-24T00:00:00Z`, predicting on `2026-10-01T00:00:00Z`:

| `k` (eligible earlier posts) | `model_used` | `reliability_tier` | `duration_source` (when `duration_seconds=None`) | Result |
|---:|---|---|---|---|
| `0` | `baseline_zero_history` | `no_history_baseline` | `unavailable` | **PASS** |
| `1` | `F3_compact_ridge_EB_PI` | `high_uncertainty_cold_start` | `creator_historical_median` | **PASS** |
| `3` | `F3_compact_ridge_EB_PI` | `high_uncertainty_cold_start` | `creator_historical_median` | **PASS** |
| `5` | `F3_compact_ridge_EB_PI` | `high_uncertainty_cold_start` | `creator_historical_median` | **PASS** |
| `6` | `F2_v2_shrunk_0p5_EB_PI` | `moderate_cold_start` | `creator_historical_median` | **PASS** |
| `9` | `F2_v2_shrunk_0p5_EB_PI` | `moderate_cold_start` | `creator_historical_median` | **PASS** |
| `10` | `frozen_v2_full_history` | `full_history` | `creator_historical_median` | **PASS** |

- **Explicit duration (`duration_seconds=420.0`):** `duration_source = "campaign_requested"` (**PASS**).
- **Missing historical durations (`duration_seconds=None`, all history `None`):** `duration_source = "unavailable"` — never falls back to a fabricated `300.0s` (**PASS**).
- **Direct cold-start test (`k=3` synthetic creator):** `F3_compact_ridge_EB_PI`, `expected_views=7,553.77`, `80% CI [2,051.80, 28,169.48]` (**PASS**).
- **Legacy v1 on `k=3`:** Raises `ValueError: Empty creator_history: at least 10 eligible earlier posts (or 3 in short-history mode) are required.` *(Misleading message text `"Empty creator_history"` when 3 posts were passed!)*

---

## 3. Defects & Limitations

### Defect II-01 — 95% Bootstrap CIs Cross Zero on `final_test` (`HIGH` — Competition Scoring)
- **Evidence:** Both trained (`[-0.02100, +0.07625]`) and unseen all-history (`[-0.02613, +0.19882]`) cross zero. Only `17 / 30` unseen creators had `>= 10` eligible `final_test` posts (`171` rows), inflating variance.
- **Impact:** Under PDF page 16 ("clear win = 95% bootstrap CI > 0"), v2 earns **0 / 12** (later posts) and **0 / 6** (unseen) vs the usual-result baseline today.
- **Recommended fix:** Collect broader history (`>40` videos per creator, longer span) and engineer stronger domain-generalized features (e.g., creator momentum ratios, format tags, time-of-week) strictly inside `training`+`tuning` for a future v3; do NOT re-tune on `final_test`.

### Defect II-02 — Prompted Gemini LLM Baseline Incomplete (`23 / 200`) (`HIGH` — Compliance)
- **Evidence:** `177 / 200` posts blocked by `HTTP 429` (`limit: 20/day`).
- **Recommended fix:** Resume `scripts/influencer_intel_v2/run_llm_baseline.py` once daily quota resets or API billing is enabled (script is resumable via `llm_baseline_raw_log.jsonl`).

### Defect II-03 — Default Config Runs Legacy V1 Instead of V2 (`MEDIUM`)
- **Evidence:** `backend/config.py:25` defaults `INFLUENCER_INTEL_V2_ENABLED=false`, serving v1 (which had **negative** MAE improvement `-0.135%` and **wider** PI `2.8238 > 2.6547` on `final_test`) to default users.
- **Recommended fix:** After final evaluation/approval (and fixing the Planner objective!), flip the flag ON so production serves frozen v2.

### Defect II-04 — Cold-Start Routes Unreachable in `PlannerAgent` (`MEDIUM`)
- **Evidence:** `eligibility.py` rejects creators with `< 10` posts `>= 7d` prior before `InfluencerIntelV2RouterAgent` runs.

### Defect II-05 — Single-Timestamp Collection Snapshot (`INFO` — Data Limitation)
- Cumulative December 2026 view counts are used for earlier posts (`>= 7d` prior) instead of true point-in-time 7-day view counts. Disclosed properly in compliance reports.

### Defect II-06 — Misleading Error Message in Legacy v1 on Short History (`LOW`)
- **Evidence:** Passing 3 posts raises `"Empty creator_history: at least 10 eligible earlier posts..."`.

---

## 4. Checklist Verdict

| Requirement | Status | Evidence |
|---|---|---|
| Trained model (not prompted LLM) predicts relative log target | **PASS** | Ridge v2 trained on `training`, selected on `tuning` |
| Exact 10% unseen creator split (`30/300`, `seed=42`) & zero leakage | **PASS** | Locked manifests verified in `freeze_manifest.json` |
| 80% PI coverage inside `[75%, 85%]` & narrower than baseline (`2.6547`) | **PASS** | Combined `78.30%`, width `2.5240` (**4 / 4 pts**) |
| Clear 95% CI > 0 win vs usual-result baseline on `final_test` | **FAIL** | Trained & unseen CIs both cross zero (**0 / 18 pts**) |
| Full 200-post prompted LLM baseline completed | **NOT TESTED** | `23 / 200` done (`HTTP 429` quota block) |
| Cold-start router (`k=0..9`) works independently | **PASS** | `k=0,1,3,5,6,9,10` all route accurately with causal duration |
| External creator discovery (beyond 300-row dataset) | **FAIL / N/A** | Not implemented (static CSV only) |
