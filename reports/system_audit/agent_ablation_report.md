# Agent Ablation Report — Spend It Right (Complete Four-Agent System Audit)

**Audit Mode:** Strictly READ-ONLY  
**Brief:** Budget Gaming Headset Launch (`topics=["gaming", "technology", "review"]`, `avoid=["gambling"]`, `budget=₹10,00,000/date`)  
**Evaluation Dates:** `2026-10-01`, `2026-10-08`, `2026-10-15`, `2026-10-22`, `2026-10-29`

---

## 1. Single-Date Ablation Snapshot (`2026-10-01T00:00:00Z`)

| Configuration | Creators | Posts | Spent (INR) | Predicted Views | Objective (`log1p`) | Realized 28d Views | Changed Selection vs `Full v2`? |
|---|---:|---:|---:|---:|---:|---:|:---:|
| `Full Planner (v1)` | 8 | 20 | 984,000 | 26,611,393 | 126.64 | 35,810,347 | No *(same 8 creators)* |
| **`Full Planner (v2)`** | **8** | **20** | **984,000** | **23,029,682** | **124.16** | **35,810,347** | — |
| `No Influencer Intel (v2)` | 8 | 20 | 984,000 | 22,800,305 | 124.14 | 35,810,347 | No |
| `No Trend Scout (v2)` | 8 | 20 | 984,000 | 23,029,682 | 140.31 | 35,810,347 | No |
| `No Campaign Auditor (v2)` | 10 | 28 | 876,000 | 12,403,255 | 183.90 | 11,037,102 | **Yes** |

---

## 2. Five-Date Realized Next-28-Day Views Ablation (`₹50,00,000` Total Budget)

| Configuration | Total Spent (INR) | Posts Bought | Published Counted | **Total Realized 28d Views** | Dates Changed vs `Full v2` | Realized Δ vs `Full v2` |
|---|---:|---:|---:|---:|:---:|---:|
| **`PlannerBaseline` (official linear)** | **4,972,000** | 89 | 54 | **`127,682,661`** | — | **+63,330,815 (+98.4%)** |
| **`MostFollowedBaseline` (official)** | **4,988,000** | 61 | 50 | **`85,701,340`** | — | **+21,349,494 (+33.2%)** |
| `Full Planner (v2)` | 4,876,000 | 157 | 108 | `64,351,846` | — | — |
| `Full Planner (v1)` | 4,876,000 | 157 | 107 | `64,344,039` | 1 / 5 (`Oct 22` / `Oct 29`) | -7,807 (-0.01%) |
| `No Influencer Intel (v2)` | 4,876,000 | 157 | 107 | `64,345,326` | **1 / 5** (`Oct 22`) | -6,520 (-0.01%) |
| **`No Trend Scout (v2)`** | **4,876,000** | **157** | **108** | **`64,351,846`** | **0 / 5** | **`0 (0.00%)`** |
| `No Campaign Auditor (v2)` | 4,856,000 | 184 | 130 | `39,670,115` | **5 / 5** | **-24,681,731 (-38.4%)** |

---

## 3. Agent-by-Agent Contribution Verdict

### A. Trend Scout — **NO MEASURABLE CONTRIBUTION (`FAIL`)**
- Removing Trend Scout changed **0 / 5** campaign allocations and produced **exactly `0` view difference** (`64,351,846` vs `64,351,846`).
- **Why:** Even though Stage 7 fixed the constant brief-global matching bug, on `2026-10-01` **100% of eligible topics (57/57) were predicted to decline (`[0.1412, 0.8230]`)** due to recency-skewed `hist_4w_avg`. Multiplying by a narrow downward factor (`trend_boost` in `[0.87, 0.91]`) shifted objective values (`140.31 → 124.16`) without flipping a single creator selection across all 5 dates.

### B. Influencer Intel — **NEGLIGIBLE ALLOCATION CONTRIBUTION (`PARTIAL`)**
- Removing Influencer Intel (replacing v2 predictions with `usual_views`) changed selection on only **1 / 5 dates** (`2026-10-22`: `131,269` vs `124,749` realized views, net **`+6,520` views = `+0.01%`** over 5 dates!).
- **Why:** Under the broken `log1p` utility, tiny creators with 100–2,000 views outranked mega-creators regardless of whether Influencer Intel predicted `-10%` or `+10%`. On `2026-10-01`, all 8 selected creators were identical.

### C. Campaign Auditor — **STRONGEST ACTIVE INFLUENCE, BUT MIXED EVIDENCE (`PARTIAL`)**
- Removing Campaign Auditor changed selection on **5 / 5 dates** (`39.67M` vs `64.35M` realized views, **`+24.68M` views saved!**).
- **Important nuance:** On `2026-10-01`, excluding 3 low-trust creators (`Diet & Fitness`, `CodeWithHarry`, `GAMER AZHAR`) forced the MILP to keep `Techno Gamerz` (1 post, `₹300k`), which drove almost the entire `+24.77M` gain on that single date! On `Oct 08`, `Oct 15`, `Oct 22`, and `Oct 29`, `No Auditor` actually scored *slightly higher* realized views than `Full v2` (`28.11M vs 28.08M`, `83.7k vs 70.8k`, `138.6k vs 131.3k`, `299.7k vs 255.1k`).
- **20% altered-creator test (`2026-10-01`, `seed=42`):** `altered_selected = 0` for **both** `with_auditor` and `without_auditor` — inconclusive on a single draw/date.

### D. Combined System vs Official Baselines — **FAIL (`CRITICAL`)**
- Both `Full Planner (v2)` (`64.35M`) and `Full Planner (v1)` (`64.34M`) lost decisively to:
  - `MostFollowedBaseline` (`85.70M`, **`-24.9%`**)
  - `PlannerBaseline` (`127.68M`, **`-49.6%`**)
- **Single biggest reason:** `log1p(risk_adj_views)` inside `planner_agent.py:252` systematically abandons `1M+` creators on `Oct 15`, `Oct 22`, and `Oct 29` (buying 35–37 tiny posts for `70k–255k` total views instead of `15.8M–22.3M`).

---

## 4. Prioritized Explanation Required by IITG Rubric (Page 9)
> *"reports the plan with each agent removed, and explains any agent that did not help"*

We have **complete, honest evidence** explaining why Trend Scout did not change allocations (`0/5` dates), why Influencer Intel had negligible net effect (`+0.01%`), why Campaign Auditor drove the entire `log1p`-era difference on `Oct 01`, and **exactly why fixing `planner_agent.py`'s `log1p` objective is the #1 prerequisite before any competition submission**.
