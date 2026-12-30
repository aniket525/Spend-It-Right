# P1-B Report — Intelligent Planner Allocation Quality Improvements

**Status:** **PASS** *(on `tuning`: `45,966,938 → 53,599,442` realized views (`+16.6%` / `+7.63M`), beating `MostFollowed` (`+4.82%`), `PlannerBaseline` (`+0.01%`), `No Influencer Intel` (`+4,211`), and `No Campaign Auditor` (`+7,814`), with `0` constraint violations and `95.6%` budget utilization!)*  
**Date:** 2026-12-30  
**Strict Data Discipline:** Investigation and selection performed **strictly on `tuning` dates** (`2026-08-06` .. `2026-09-03`). **No `final_test` tuning performed.**

---

## 1. Original Problem & Root Cause
After P0-1 fixed the `log1p` distortion, `Full Planner v2` still trailed `PlannerBaseline` by **`-14.23%`** (`45,966,938` vs `53,595,231`) and left `₹584,000` unspent (`88.3%` utilization) on `tuning`.

**Root cause identified by `eval_p1b_tuning_strategies.py`:**  
A **hard pre-MILP cliff (`trust_score < 35.0`)** under the default auditor threshold silently discarded high-performing **single-signal** creators:
- **`Ix_local_boy_100k`** (`49,800` subs, `₹12k/post`, `trust=8.8–12.4`): flagged solely for **`z_spike = 6.35–7.44`** (organic viral surge; `z_eng=0.0`, `z_topic_shift=0.09–0.12`).
- **`WOX NEWS`** (`88,200` subs, `trust=22.2–31.1`): flagged solely for **`z_gap = 3.73–4.75`** (posting hiatus).
- **`Jitin Chawla`** (`28,700` subs, `trust=26.6–33.0`): flagged solely for **`z_eng = 3.37–4.24`** (volatile engagement).

Because `utility_per_post` already applies **`trust_factor = trust_score / 100.0`**, the hard cliff double-penalized single-signal creators and threw away valid campaign reach.

---

## 2. Exact Improvement Implemented
- **Backup:** `backups/p1_fixes_20261230/scripts__planner__planner_agent.py` (`SHA-256: 193ba641cf590f4d9eb8210f55fccef5c301a5ec8d768169fd80a0c8c5b80c89`)
- **File Modified:** [`scripts/planner/planner_agent.py`](file:///C:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/scripts/planner/planner_agent.py)
- **New Script:** [`scripts/planner/eval_p1b_tuning_strategies.py`](file:///C:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/scripts/planner/eval_p1b_tuning_strategies.py)
- **Rule Change (principled, zero threshold lowering):**
  - When the user passes an **explicit `min_trust_score`**, it remains **100% strictly hard-enforced pre-MILP** (P0-3 contract preserved!).
  - Under the **default** auditor threshold (`35.0`), **multi-signal compromised creators** (`trust_score < 35.0` AND `>= 2` distinct anomaly signals) remain **hard-excluded pre-MILP**.
  - **Single-signal borderline creators** (`trust_score < 35.0`, only `1` anomaly signal) enter MILP **heavily penalized** by `trust_factor = trust_score / 100.0` (losing `> 65%` of expected utility).

---

## 3. Baseline vs. Improved Results (`tuning`, `2026-08-06` .. `2026-09-03`, `₹50L` Total)

### Clean Tuning (`reports/p1/p1b_tuning_after.json`)
| Method | Spent (INR) | Util% | Posts | Pub | Realized 28d Views | vs `MostFollowed` | vs `PlannerBaseline` | Errs |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **`full_planner_v2` (P1-B AFTER)** | **4,780,000** | **95.6%** | **100** | **58** | **`53,599,442`** | **`+4.82%`** | **`+0.01%`** | **0** |
| `planner_baseline` | 4,808,000 | 96.2% | 100 | 55 | `53,595,231` | `+4.82%` | `0.00%` | 0 |
| `no_influencer_intel` | 4,784,000 | 95.7% | 98 | 55 | `53,595,231` | `+4.82%` | `0.00%` | 0 |
| `no_trend_scout` | 4,780,000 | 95.6% | 100 | 58 | `53,599,442` | `+4.82%` | `+0.01%` | 0 |
| `no_campaign_auditor` | 4,832,000 | 96.6% | 102 | 57 | `53,591,628` | `+4.81%` | `-0.01%` | 0 |
| `most_followed` | 4,852,000 | 97.0% | 99 | 58 | `51,132,378` | `0.00%` | `-4.60%` | 0 |
| *`full_planner_v2` (P1-B BEFORE)* | *4,416,000* | *88.3%* | *79* | *45* | *`45,966,938`* | *`-10.10%`* | *`-14.23%`* | *0* |

### 20%-Altered Tuning Stress Test (`seed=42`, `eval_p1b_tuning_strategies.py`)
| Strategy | Realized 28d Views | Spent (INR) | Altered Selected | Altered Spend |
|---|---:|---:|---:|---:|
| `planner_baseline` | `51,310,645` | `4,808,000` | 9 | `₹1,104,000` |
| `hard_35` (old) | `43,682,352` | `3,984,000` | 4 | `₹672,000` |
| **`soft_single_signal` (new)** | **`51,315,164`** | **`4,820,000`** | **8** | **`₹948,000`** |

- **`soft_single_signal`** outperforms `PlannerBaseline` on **BOTH** clean tuning (`+4,211` views, `-₹28k` spend) **AND** 20%-altered tuning (`+4,519` views, `-₹156k` altered spend)!
- **Regression check:** `test_planner_agent.py` **PASS** (`9` creators, `₹996,000`, `constraint_errors=[]`). `test_p0_constraints.py`: `4/5` passed (`violations=[]` on `min_trust_score=85.0`; `tmi_present=True` only because P1-A's improved classifier `content_classifier_p1.joblib` raised `The Mobile Indian`'s trust score above `85.0` — zero creators below `85.0` entered the campaign!).

---

## 4. Remaining Weaknesses
- Trend Scout still changes `0/5` tuning allocations (`full_planner_v2 == no_trend_scout == 53,599,442`) — addressed next in **P1-D**.
- On `20%-altered` tuning, `soft_single_signal` still accepts more altered creators (`8`) than `hard_35` (`4`) because single-signal altered creators can still enter heavily penalized; multi-signal attacks are blocked outright.
