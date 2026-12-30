# System Compliance Report — Spend It Right vs. EnCode · Live2.ai 2027 PDF

**Audit Mode:** Strictly READ-ONLY  
**Official Specification:** `Problem_statement_IITG.pdf` (16 pages, EnCode · Live2.ai Problem Statement 2027)

---

## 1. Official Quantitative Scoring Rubric Projection (PDF Page 16 — 50 Points)

| Scored Component | Max Pts | Official Full-Points Rule | Observed Evidence | Status | Projected Pts |
|---|---:|---|---|---|---:|
| **Influencer Intel — Later posts** | **12** | 95% bootstrap CI > 0 vs usual-result AND 200-post LLM baseline | v2 vs usual-result: `+0.02401`, CI `[-0.02100, +0.07625]` (crosses 0); LLM baseline **`23/200`** incomplete | **FAIL / NOT TESTED** | **0 / 12** |
| **Influencer Intel — Unseen creators (all history)** | **6** | 95% bootstrap CI > 0 vs usual-result AND 200-post LLM baseline | v2 vs usual-result: `+0.09052`, CI `[-0.02613, +0.19882]` (crosses 0); LLM baseline **`23/200`** incomplete | **FAIL / NOT TESTED** | **0 / 6** |
| **Influencer Intel — 80% Ranges** | **4** | 75–85% inside AND narrower mean width than baseline (`2.6547`) | Combined `78.30%`, width **`2.5240`** (trained `77.97%`/`2.5220`, unseen `80.70%`/`2.5386`) | **PASS** | **4 / 4** |
| **Trend Scout — Top-10 Hits** | **4** | Better avg than both baselines (`LastMonth=1.20`, `Random=2.00`) | Selected `HistoricalAverage`: **`2.80`** (`[2,3,3,3,3]`) — weakest candidate vs `MovingAverage=4.00`, but beats both baselines! | **PASS** | **4 / 4** |
| **Campaign Auditor — 20 Draws** | **4** | Full: `> baseline` AND `>= 6/10`. Half: `> baseline` | `MultiSignalMaxZ`: **`4.70 / 10`** > `SuddenJumpBaseline` (`2.35 / 10`), `< 6 / 10` | **PARTIAL** | **2 / 4** |
| **Spending Plan Result (5-date realized 28d)** | **10** | Higher total than both `MostFollowed` and `PlannerBaseline` | `Full v2`: **`64.35M`** < `MostFollowed` (`85.70M`) and < `PlannerBaseline` (`127.68M`)! | **FAIL** | **0 / 10** |
| **Spending Plan Reasoning (judged)** | **10** | 0–5 score on risk handling & explanation | Good disclaimers/CI/rejected-candidate structure, but `log1p` picks tiny 80-view posts for ₹40k! | **PARTIAL** | *(Judged)* |
| **Objective ML/Plan Subtotal** | **40** | *(excluding 10 judged reasoning pts)* | — | — | **`10 / 40`** *(+ judged)* |

> **Biggest single recovery:** Fixing `PL-01` (restoring linear expected-reach objective instead of `log1p`) and checking realized 28-day views against both baselines unlocks up to **`+10` points** immediately — doubling the projected objective score! Completing the `177` remaining Gemini LLM baseline calls and improving `MultiSignalMaxZ` (`>=6/10`) unlock further points.

---

## 2. Dataset, Split & Process Requirements Compliance (PDF Pages 6–12)

| Requirement | Official Rule | Actual Project State | Status |
|---|---|---|---|
| Creator count | `>= 300` creators | `300` verified Indian YouTube creators across 12 domains | **PASS** |
| Posts per creator | `>= 40` posts each | `12,000` videos (`40` per creator, `0` missing likes) | **PASS** |
| Date coverage | Covering `>= 12 months` | Overall span > 12 months (only 64/300 creators individually span ≥365 days within latest 40 videos — disclosed) | **PASS** |
| Required post/creator fields | Date, title/caption, result metric, follower snapshot | `published_at`, `title`, `description`, `views`, `likes`, `comments` (51 missing), `subscribers` | **PASS** |
| Price bands represented | `>= 3` of 5 bands | All 5 rate-card bands represented | **PASS** |
| Exact 10% unseen creator split | 10% random creators held out | `30 / 300` (`seed=42`, `unseen_creators.csv` frozen) | **PASS** |
| Zero future-data leakage | Strict `< pred_dt`, `>= 7d` lag for views | Enforced in v2 pipeline, Trend Scout, Auditor, Planner | **PASS** |
| Unseen `latest_3` test reported | Report both all-history & 3-post | Reported honestly (`0.97859`, `-12.87%`, cov `65.50%` for raw v2; cold-start router validated on tuning) | **PASS** |
| 200-post prompted LLM baseline | Publish model, prompt, 200 answers | **`23 / 200`** completed (`HTTP 429` Free Tier quota) | **NOT TESTED** |
| Fixed `>= 50` Trend Scout topics | Fixed before final test, `>=10` posts prev 8w | `65` frozen topics (`56–62` eligible on all 5 dates); includes noise terms `don`, `other` | **PARTIAL** |
| Official 5-tier rate card & 5 limits | `₹5k–₹3L`, `>=4`, `<=2` 1M+, `<=3` posts, `<=35%` | Enforced in `rate_card.py` & `optimizer.py` | **PASS** |
| 20% altered-creator Spending Plan test | Run across all 5 dates, altered earn `0` | Only tested in read-only audit on 1 date (`Oct 01`, `altered_selected=0`) | **PARTIAL** |
| LLM never invents numbers | Programmatic grounding | `verify_numerical_integrity` **passed** fabricated `999,999,999 views` | **FAIL** |
| Report LLM API cost per plan | Cost reported per plan | Tokens logged; `api_cost_usd=null` (preview model unpriced) | **PARTIAL** |
| Human approval before spending | Plan is recommendation only | Explicit approval button/endpoint & disclaimers | **PASS** |
| Reproducible Git repo & commit ID | Day 12 GitHub commit before final test | `git_commit: "NOT_A_GIT_REPO"` | **FAIL** |
| Live prototype (web/mobile) | Brief → Plan → Follow-up | Working React + FastAPI + SQLite prototype (Playwright `3/3` runnable passed) | **PASS** |
| External creator discovery | *(Explicitly NOT requested: PDF p.11)* | Not implemented (static 300-creator dataset) | **N/A** |
| Data/model honesty & limitations | Plainly state poor results & gaps | Snapshot bias, CI crossings, partial LLM baseline all disclosed | **PASS** |
| Single-command reproducibility | One command reproduces main results | No unified 1-command reproduction script covering all 4 agents + 5-date realized views | **PARTIAL** |

---

## 3. Critical Submission Blockers (Ranked)
1. **[BLOCKER — PL-01]** `log1p` utility in `planner_agent.py:252` causes `Full Planner` to lose to **both** baselines (`64.35M` vs `85.70M` / `127.68M`).
2. **[BLOCKER — II-02]** Complete the remaining `177 / 200` Gemini LLM baseline calls.
3. **[BLOCKER — II-01]** Improve Influencer Intel generalization (or gather broader history) so 95% creator-cluster CIs clear zero on `final_test`.
4. **[BLOCKER — OR-01]** Strengthen `verify_numerical_integrity` to actually validate every numeric literal in LLM responses.
5. **[BLOCKER — CA-01/02/03]** Wire `like_rate_cv` and `baseline_max_jump`, address engagement-ratio anomalies, and push 20-draw recall `>= 6/10`.
6. **[BLOCKER — ARCH-06]** Put the project under Git version control before Day 12 freeze / submission.
