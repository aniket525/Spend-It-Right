# Stage 7 – Planner Agent Contribution & Sensitivity Audit

**Project**: Spend It Right (EnCode 2027)  
**Audit Date**: 2026-12-27  
**Mode**: Read-only investigation & controlled in-memory experiments (no models, master datasets, processed datasets, or existing agent evaluations modified).

---

## 1. Files Inspected
- **Planner**: `scripts/planner/planner_agent.py`, `scripts/planner/optimizer.py`, `scripts/planner/baselines.py`, `scripts/planner/eligibility.py`, `scripts/planner/rate_card.py`, `scripts/planner/test_planner_agent.py`, `models/planner/planner_config.json`, `reports/planner/planner_development_report.md`
- **Specialised Agents**: `scripts/influencer_intel_agent.py`, `scripts/trend_scout/trend_scout_agent.py`, `scripts/campaign_auditor/campaign_auditor_agent.py`, `scripts/campaign_auditor/synthetic_alterations.py`
- **Audit Evidence**: `scripts/planner/audit_planner.py`, `reports/planner/audit_planner_results.json`

---

## 2. How Each Agent Connects to the Planner

| Agent | Consumed Fields | Where Consumed (`planner_agent.py`) | Eligibility Effect | Expected Perf & Risk Effect | Optimisation Objective Effect | Status |
|---|---|---|---|---|---|---|
| **Influencer Intel** | `expected_views`, `low_80_views`, `high_80_views`, `predicted_target` | Lines 113–129 | Rejects only on exception (`try/except`) | Sets `expected_views` and downside `max(0, exp_views - low_views)` (`lam = 0.25`) | `risk_adj_views = max(0, exp_views - 0.25 * downside)` | **PARTIAL** |
| **Trend Scout** | `all_eligible_topics[].topic_name`, `predicted_growth` | Lines 74–80, 162–170 | None | None | Multiplies `risk_adj_views` by `trend_boost = clip(1 + 0.15 * (matched_growth - 1), 0.85, 1.30)` | **FAIL** |
| **Campaign Auditor** | `trust_score`, `trust_category`, `anomalies_detected`, `is_suitable`, `reasons` | Lines 136–155 | Hard-rejects `is_suitable == False` or `trust_score < 35.0` | None directly on views; scales utility by `trust_score / 100.0` | `utility_per_post = risk_adj_views * trend_boost * (trust_score / 100)` | **PASS** |

---

## 3. Full vs. Ablation & Baseline Comparisons (`2026-10-01T00:00:00Z`, Budget ₹10,00,000)

Tested on Brief 1 (`topics=["gaming", "technology", "review"]`, `avoid=["gambling"]`) across the **full 22-creator eligible pool** from `filter_eligible_creators`:

| Configuration | Creators | Posts | Spent (INR) | Remaining (INR) | Expected Views | Low 80% Views | High 80% Views | Objective Value |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **A. Full Planner** | 8 | 20 | 984,000 | 16,000 | 26,191,254 | 8,786,687 | 147,981,715 | 20,987,257 |
| **B. No Influencer Intel** | 8 | 20 | 984,000 | 16,000 | 22,810,580 | 11,405,290 | 34,215,869 | 19,187,709 |
| **C. No Trend Scout** | 8 | 20 | 984,000 | 16,000 | 26,191,254 | 8,786,687 | 147,981,715 | 21,559,667 |
| **D. No Campaign Auditor** | 9 | 21 | 996,000 | 4,000 | 26,201,058 | 8,789,975 | 148,037,115 | 21,268,216 |
| **E. Planner Baseline (full pool)** | 9 | 21 | 996,000 | 4,000 | 22,821,225 | 11,410,613 | 34,231,838 | 22,821,225 |
| **F. Most-Followed Baseline (full pool)** | 11 | 21 | 996,000 | 4,000 | 10,906,563 | 5,453,281 | 16,359,844 | 10,906,563 |

*(Note: In `scripts/planner/test_planner_agent.py` line 62, baselines were inadvertently passed only 13 candidates (`selected + top 5 rejected`) instead of the full 22-creator eligible pool; above shows the true full-pool baseline results.)*

---

## 4. Creator-Level & Objective-Value Differences

- **A (Full) vs. B (No Influencer Intel)**:
  - **Identical creators and post counts**: `Techno Gamerz` (1), `Dhruv Rathee` (1), `The Mobile Indian` (3), `freefincal` (3), `TECHNICAL SK LIGHT` (3), `Jitin Chawla` (3), `ET Edge` (3), `TGR SUVO` (3).
  - **Why**: Candidate `utility_per_post` is dominated by raw view scale (`min=72.03`, `median=73,311.48`, `max=11,854,667.50`), and Influencer Intel predictions are tightly anchored to `usual_views` (Spearman rank correlation `rho = 0.998246` across all 19 post-auditor candidates; top-8 candidates by utility are identical).
  - **Brief 2 (`topics=["finance", "investing", "money"]`)**: Also produced identical 6-creator allocations (`INR 996,000`) between A, B, and C.

- **A (Full) vs. C (No Trend Scout)**:
  - **Identical creators, post counts, and expected views**; only `objective_value` changed (`20,987,257` vs `21,559,667`) because every candidate had `trend_boost = 0.9735` (in Brief 1) or `0.9377` (in Brief 2).

- **A (Full) vs. D (No Campaign Auditor)**:
  - **Selection changed**: Auditor rejected 3 low-trust (`< 35.0`) creators (`Diet & Fitness` `30.59`, `CodeWithHarry` `34.52`, `GAMER AZHAR` `10.67`). Without the auditor, `D` allocated 3 posts to `Diet & Fitness`, 3 posts to `GAMER AZHAR`, 1 post to `Jitin Chawla`, and dropped `ET Edge` (`9 creators`, `21 posts`, `INR 996,000`).
  - **20% Synthetic Alteration Test (seed=42, 4 of 22 eligible creators altered)**: Neither `Full Planner` nor `No Auditor` selected any of the 4 altered creators (`altered_selected_count = 0`), because none of the 4 randomly chosen creators were in the top-utility `1M+` or uncontested mid/low-tier slots needed to win allocation.

---

## 5. Controlled Sensitivity Experiments (Brief 1, `2026-10-01`)

| Experiment | Perturbation Applied | Creators/Posts Changed? | Objective Value | Explanation |
|---|---|---|---:|---|
| **Baseline (Full)** | None | — | 20,987,257 | `Techno Gamerz(1), Dhruv Rathee(1), ...` |
| **1a. Influencer Intel** | `freefincal` +40% views, `TGR SUVO` -40% views | **No** | 20,903,732 | Mid/low-tier creators had zero competition on `2026-10-01` (all 6 non-1M+ candidates maxed out at 3 posts within `₹400k` remaining budget). |
| **1b. Influencer Intel** | Boost `Mohak Mangal` (`1M+` #3) by +50% | **No** | 20,987,257 | `Mohak Mangal` (`1.36M` -> `2.05M`) remains >4x below `Techno Gamerz` (`8.85M`). |
| **2a. Trend Scout (Current)** | Set topic growth to `2.5x` under current matching rule | **No** | 26,410,592 | Current rule assigns identical `trend_boost = 1.225` to all creators; uniform scaling cannot change MILP argmax. |
| **2b. Trend Scout (Domain-specific)** | `Finance=2.0x`, `Gaming=0.6x` per creator domain | **No** | 21,004,386 | `trend_boost` bounds `[0.85, 1.30]` (`alpha=0.15`) are too small to overcome multi-fold view differences. |
| **3a. Campaign Auditor** | Lower `Techno Gamerz` trust `97.15 -> 45.0` | **No** | 16,235,000 | `0.45 * 9.36M = 4.21M` still beats `Mohak Mangal` (`1.36M`). |
| **3b. Campaign Auditor** | Lower `Techno Gamerz` trust `< 35.0` (excluded) | **Yes** (`Mohak Mangal` replaces `Techno Gamerz`) | 13,497,654 | Hard exclusion threshold (`< 35.0`) directly alters the `1M+` slot. |

---

## 6. Optimisation Behaviour & 5-Date Readiness

1. **Why Trend Scout has zero effect (Defect)**:
   In `planner_agent.py` line 165:
   `matched = [g for tname, g in topic_growth_map.items() if dom.lower() in tname or any(bt in tname for bt in brief_topics)]`
   Including `any(bt in tname for bt in brief_topics)` matches brief topics globally across **all creators**, and `max(matched)` returns the **exact same scalar** for every candidate (`0.9735` on `2026-10-01`). Multiplying a linear objective by a constant scalar has zero effect on the MILP solution.
2. **Why Influencer Intel rarely alters selection**:
   Raw view counts span 5 orders of magnitude (`72` to `11.85M`), while Influencer Intel's predictions correlate at `rho = 0.9982` with `usual_views`. Thus, within `1M+` creators (where `<= 2` cap is binding) and lower tiers, MILP selection is dictated by raw follower/view scale rather than predicted relative uplift.
3. **35% Concentration Constraint**:
   Verified in `optimizer.py` line 44: `max_spend_per_creator = max_budget_share * budget` (`₹350,000`), correctly computed against **total campaign budget** (`₹10,00,000`), not `total_spent`.
4. **5-Date Readiness (`2026-10-01` through `2026-10-29`)**:
   - All 5 dates ran cleanly with strict `< pred_dt` temporal cutoffs (`19`, `21`, `27`, `27`, `32` post-auditor eligible candidates).
   - **Influencer Intel** changed selection on **0/5 dates**.
   - **Trend Scout** changed selection on **0/5 dates**.
   - **Campaign Auditor** changed selection on **4/5 dates** (`Oct 01, 08, 15, 29`).

---

## 7. Defects Discovered & Prioritised Recommendations

1. **[HIGH] Trend Scout brief-global matching produces a constant multiplier (`planner_agent.py` line 165)**:
   - *Fix*: Match Trend Scout topics strictly against each creator's **own domain and recent post text/tags**, not `any(bt in tname for bt in brief_topics)` globally, so `trend_boost` differentiates rising vs. declining creator niches.
2. **[MEDIUM] `test_planner_agent.py` baseline pool truncation (`test_planner_agent.py` line 62)**:
   - *Fix*: Pass the full eligible candidate list from `filter_eligible_creators` to `run_most_followed_baseline` and `run_planner_baseline` instead of `selected + strongest_rejected[:5]`.
3. **[LOW/DESIGN] Raw-view scale dominance limits Influencer Intel & soft trust weighting**:
   - *Note*: Because `utility_per_post` is linear in raw views (which vary by `10^5`), moderate multiplicative factors (`trend_boost` in `[0.85, 1.30]`, `trust_score / 100`) only flip borderline candidates. Using diminishing returns (e.g., `log1p` or concave reach utility) or stronger uncertainty penalties would let Influencer Intel and Trend Scout influence allocation more meaningfully, if desired under competition rules.

---

## 8. Readiness for LLM Integration
- **Status**: **NOT YET READY** until **[HIGH] Trend Scout matching defect** is fixed (otherwise Trend Scout is a no-op in the Planner). Campaign Auditor (`PASS`) and MILP constraint enforcement are working, and Influencer Intel (`PARTIAL`) is wired correctly into `expected_views` and downside risk.
