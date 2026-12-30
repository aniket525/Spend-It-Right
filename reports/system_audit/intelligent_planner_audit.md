# Intelligent Planner Audit — Spend It Right (Complete Four-Agent System Audit)

**Audit Mode:** Strictly READ-ONLY  
**Implementation:** `scripts/planner/{planner_agent.py, optimizer.py, eligibility.py, rate_card.py, baselines.py}`  
**Config:** `models/planner/planner_config.json`  
**Overall Agent Status:** **FAIL** *(MILP hard constraints and exact optimization work cleanly, **BUT** on the official 5-date realized next-28-day views benchmark, `Full Planner (v2)` earns **`64.35M`** views — **-49.6% worse than `PlannerBaseline` (`127.68M`)** and **-24.9% worse than `MostFollowedBaseline` (`85.70M`)** — scoring **0 / 10 points** on the competition's Spending Plan Result criterion!)*

---

## 1. Official 5-Date Realized Next-28-Day Views Evaluation (PDF Page 15 Rule)

> *Note:* During this audit we discovered that `scripts/planner/` contained **zero** evaluation code computing **realized next-28-day views** (it reported only *predicted* views on `2026-10-01`). We executed the official PDF Page 15 rule directly in read-only mode across all 5 evaluation dates (`2026-10-01` .. `2026-10-29`, `₹10,00,000/date`, `₹50,00,000` total; bought posts unpublished in `[pred_dt, pred_dt + 28d)` count as `0` views with full cost spent).

### 5-Date Totals (`2026-10-01` .. `2026-10-29`, `₹50,00,000` Total Budget)
| Configuration | Total Spent (INR) | Posts Bought | Published Counted | **Realized Next-28d Views** | vs `MostFollowed` | vs `PlannerBaseline` |
|---|---:|---:|---:|---:|---:|---:|
| **`PlannerBaseline`** (linear `usual_views`, no Trend/Auditor) | ₹4,972,000 | 89 | 54 | **`127,682,661`** | +49.0% | — |
| **`MostFollowedBaseline`** (greedy subscriber desc) | ₹4,988,000 | 61 | 50 | **`85,701,340`** | — | -32.9% |
| **`Full Planner (v2)`** | ₹4,876,000 | 157 | 108 | **`64,351,846`** | **`-24.9%`** | **`-49.6%`** |
| **`Full Planner (v1)`** | ₹4,876,000 | 157 | 107 | **`64,344,039`** | **`-24.9%`** | **`-49.6%`** |
| `No Influencer Intel (v2)` | ₹4,876,000 | 157 | 107 | `64,345,326` | -24.9% | -49.6% |
| `No Trend Scout (v2)` | ₹4,876,000 | 157 | 108 | `64,351,846` | -24.9% | -49.6% |
| `No Campaign Auditor (v2)` | ₹4,856,000 | 184 | 130 | `39,670,115` | -53.7% | -68.9% |

### Per-Date Breakdown (Realized Next-28-Day Views)
| Date | Elig. Pool | `Full v2` | `No Intel v2` | `No Trend v2` | `No Auditor v2` | `MostFollowed` | `PlannerBaseline` |
|---|---:|---:|---:|---:|---:|---:|---:|
| `2026-10-01` | 22 | 35,810,347 | 35,810,347 | 35,810,347 | 11,037,102 | 26,100,268 | **35,996,349** |
| `2026-10-08` | 23 | 28,084,372 | 28,084,372 | 28,084,372 | 28,111,014 | 28,681,373 | **31,755,092** |
| **`2026-10-15`** | **30** | **`70,786`** | `70,786` | `70,786` | `83,686` | `13,224,770` | **`15,805,084`** |
| **`2026-10-22`** | **31** | **`131,269`** | `124,749` | `131,269` | `138,614` | `10,706,804` | **`21,826,261`** |
| **`2026-10-29`** | **36** | **`255,072`** | `255,072` | `255,072` | `299,699` | `6,988,125` | **`22,299,875`** |

---

## 2. Exact Mathematical Root Cause — `log1p` Objective Destroys Campaign ROI

In `scripts/planner/planner_agent.py:252`:
```python
utility_per_post = float(np.log1p(risk_adj_views) * trend_boost * trust_factor)
```
Stage 7 introduced `np.log1p()` to let `trend_boost` (`[0.85, 1.30]`) and `trust_score / 100` compete with raw view scale. **That introduced a catastrophic cost-efficiency inversion in the MILP:**

- Buying **3 posts** from a **2,000-view creator** costs **`₹36,000`** (`3 × ₹12k`) and earns **`3 × log1p(2,000) = 22.8`** utility.
- Buying **1 post** from a **10,000,000-view creator** costs **`₹300,000`** and earns only **`1 × log1p(10,000,000) = 16.1`** utility.
- So the optimizer **abandons mega-creators completely** once enough small/mid-tier creators fill the `₹10L` budget!

**Direct Proof (`2026-10-15`, `Full v2` actual selections):**
`Full v2` spent `₹976,000` buying `37` posts across `13` small/mid creators and **`0` creators with 1M+ subscribers** — including:
- `Suman Sangeet` (50.9k subs): `1` post @ `₹40,000`, **`80.6` expected views**
- `ET Edge` (10.8k subs): `3` posts @ `₹36,000`, **`112.58` expected views/post**
- `Jitin Chawla` (28.7k subs): `3` posts @ `₹36,000`, **`302.72` expected views/post**
- `TECHNICAL SK LIGHT` (44.3k subs): `3` posts @ `₹36,000`, **`468.95` expected views/post**
- `The Mobile Indian` (102k subs): `3` posts @ `₹120,000`, **`1,178.42` expected views/post**

Result: **`70,786` realized views** vs **`15,805,084`** for `PlannerBaseline` (**223× worse** on a single date!).

*(By contrast, `PlannerBaseline` optimizes linear `usual_views`, directly maximizing total views per rupee spent.)*

---

## 3. Constraint & Optimization Verification

All 5 hard competition constraints (`budget`, `min_creators >= 4`, `max_million_creators <= 2`, `max_posts_per_creator <= 3`, `max_budget_share <= 0.35`) passed with **`constraint_errors == []`** across all single-date ablations, all 5 dates, and all feasible scenarios.

| Check | Result | Status |
|---|---|---|
| Exact MILP via `scipy.optimize.milp` | Feasible optimal solutions returned cleanly | **PASS** |
| Official 5-tier rate card (`rate_card.py`) | Matches PDF page 7 (`₹5k`, `₹12k`, `₹40k`, `₹1.2L`, `₹3L`) | **PASS** |
| Budget share cap `<= 35%` computed on total budget | Verified (`optimizer.py:40`) | **PASS** |
| Infeasible budget (`₹10,000`) cleanly rejected | `feasible=False`, min cost `₹48,000` reported | **PASS** |
| UI/API `max_creators` & `max_posts_per_creator` enforced | Ignored (`max_creators=5, max_posts=2` returned `8` creators, `3` posts) | **FAIL** |
| `min_trust_score=85.0` filter (`planner_tools.py:79-89`) | Selected `The Mobile Indian` (`trust=39.3`) on pass 2! | **FAIL** |
| `PlannerBaseline` risk penalty fidelity | `baselines.py:63` sets `utility_per_post=usual` (ignores baseline range downside) | **PARTIAL** |

---

## 4. Defects Identified

### Defect PL-01 — `log1p` Objective Collapses Realized 28-Day Views by -49.6% (`CRITICAL`)
- **Severity:** Competition-losing (`0 / 10` points on Spending Plan Result).
- **Evidence:** `64.35M` vs `127.68M` (`PlannerBaseline`) and `85.70M` (`MostFollowedBaseline`). On `Oct 15/22/29`, `Full v2` picked `0` mega-creators and returned `70k–255k` realized views!
- **Root cause:** `np.log1p(risk_adj_views)` inside `maximize sum(utility_per_post * p_i)` is mathematically incompatible with additive total-view evaluation across disparate cost tiers (`₹5k–₹300k`).
- **Recommended fix:** Restore **expected-value linear reach objective** `risk_adj_views * trend_boost * trust_factor` (so maximizing `sum` actually maximizes risk-and-trust-adjusted campaign views!), or test concave *portfolio-level* penalties — validate strictly via **5-date realized next-28-day views** (on tuning dates first, never peeking at final_test to tune hyperparameters!).
- **How to test:** Run the official 5-date realized 28-day view evaluator and confirm `Full Planner` beats **both** `MostFollowedBaseline` and `PlannerBaseline`.

### Defect PL-02 — Missing Official 5-Date Realized Next-28-Day Views Script (`HIGH`)
- **Evidence:** `scripts/planner/` contains no script measuring realized post-plan views in `[pred_dt, pred_dt + 28d)`. Previous Stage 7 reports evaluated only *predicted* views on `2026-10-01`.
- **Recommended fix:** Add a permanent, reproducible `scripts/planner/evaluate_5date_realized.py` implementing PDF Page 15 verbatim (including the 20% altered-creator test across all 5 dates).

### Defect PL-03 — Single-Pass `min_trust_score` Filter Violation (`HIGH`)
- **Evidence:** `planner_tools.py:79-89` drops only creators `< min_trust_score` that were picked on **pass 1**. Testing `min_trust_score=85.0` returned **`The Mobile Indian` with `trust_score = 39.3`**!
- **Recommended fix:** Pass `min_trust_score` directly into `PlannerAgent.build_plan` and enforce `trust_score >= max(low_trust_thresh, min_trust_score)` for **every** candidate before MILP.

### Defect PL-04 — Ignored `max_creators` and `max_posts_per_creator` (`HIGH`)
- **Evidence:** See Defect `ARCH-02`.

### Defect PL-05 — 20% Altered-Creator Evaluation Inconclusive on `2026-10-01` (`MEDIUM`)
- **Evidence:** Under seed `42`, `4 / 22` altered creators (`UCsNxHPbaCWL1tKw2hxGQD6g`, `UCYC6Vcczj8v-Y5OgpEJTFBw`, `UCO2WJZKQoDW4Te6NHx4KfTg`, `UCdVmeIX3xVnQcTa5OMRz-hw`) had `altered_selected = 0` for **both** `with_auditor` and `without_auditor`. Needs evaluation across all 5 dates and multiple random seeds once PL-01 is fixed.

---

## 5. Checklist Verdict

| Requirement | Status | Evidence |
|---|---|---|
| Enforces all 5 official MILP budget constraints | **PASS** | `constraint_errors == []` across all runs |
| Beats `MostFollowedBaseline` (`85.70M`) on 5-date realized views | **FAIL** | `64.35M` (`-24.9%`) |
| Beats `PlannerBaseline` (`127.68M`) on 5-date realized views | **FAIL** | `64.35M` (`-49.6%`) |
| Honors user-specified `max_creators`, `max_posts`, `min_trust_score` | **FAIL** | All three broken/bypassed |
| Explains risk, rejected candidates, and uncertainties | **PASS** | `strongest_rejected_candidates`, `80% CI`, `uncertainties_and_change_triggers` populated |
| Requires human approval before spending | **PASS** | `human_approval_required = True`; explicit approval endpoint |
