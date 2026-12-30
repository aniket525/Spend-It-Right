# Stage 7 – Planner Development & Validation Report

## 1. Architecture & Agent Integration
- `scripts/planner/rate_card.py`: Official EnCode 2027 5-tier rate card (`₹5k`, `₹12k`, `₹40k`, `₹1.2L`, `₹3L`).
- `scripts/planner/eligibility.py`: Fixed competition eligibility rule (`>= 3` posts in prev 28 days, `>= 10` posts `>= 7` days prior, brief topic match & avoid-term filter).
- `scripts/planner/optimizer.py`: Exact MILP (`scipy.optimize.milp`) enforcing all 5 hard constraints (`>= 4` creators, `<= 2` 1M+ creators, `<= 3` posts/creator, `<= 35%` budget share, `<= budget`).
- `scripts/planner/baselines.py`: `MostFollowedBaseline` & `PlannerBaseline`.
- `scripts/planner/planner_agent.py`: Standalone `PlannerAgent` integrating `InfluencerIntelAgent`, `TrendScoutAgent`, and `CampaignAuditorAgent` with ablation flags.

## 2. Objective Function
- Per-post utility: `log1p(max(0, expected_views - 0.25 * max(0, expected_views - low_80_views))) * trend_boost * (trust_score / 100)`.
- Creators with `trust_score < 35.0` or `is_suitable == False` are excluded before optimization.

## 3. Controlled Validation Results (`2026-10-01T00:00:00Z`, Budget ₹10,00,000)
- **Full 3-Agent Plan**: feasible=`True`, selected=`9` creators, spent=`INR 996,000`, remaining=`INR 4,000`, constraint_errors=`[]`
- **Ablation (No Influencer Intel)**: feasible=`True`, selected=`9`, spent=`INR 996,000`
- **Ablation (No Trend Scout)**: feasible=`True`, selected=`9`, spent=`INR 996,000`
- **Ablation (No Campaign Auditor)**: feasible=`True`, selected=`9`, spent=`INR 996,000`
- **Most-Followed Baseline**: feasible=`True`, selected=`11`, spent=`INR 996,000`
- **Planner Baseline**: feasible=`True`, selected=`9`, spent=`INR 996,000`
- **Infeasible Budget Test (INR 10,000)**: feasible=`False` (`Budget INR 10,000 is insufficient to back 4 creators (minimum 1-post cost = INR 48,000).`)
- **Invalid Input Rejection**: **PASS**

## 4. Selected Creators in Full Plan (`2026-10-01`)
| Creator | Domain | Subs | Posts | Cost/Post | Total Cost | Expected Views/Post | Trust |
|---|---|---:|---:|---:|---:|---:|---:|
| Techno Gamerz | Gaming | 54,400,000 | 1 | INR 300,000 | INR 300,000 | 11,509,849 | 97.15 |
| Dhruv Rathee | Education | 33,500,000 | 1 | INR 300,000 | INR 300,000 | 14,684,449 | 100.0 |
| Diet & Fitness | Fitness | 20,700 | 3 | INR 12,000 | INR 36,000 | 2,943 | 30.6 |
| The Mobile Indian | Technology | 102,000 | 3 | INR 40,000 | INR 120,000 | 4,737 | 88.1 |
| freefincal - Prudent DIY Investing (freefincal) | Finance | 179,000 | 3 | INR 40,000 | INR 120,000 | 15,916 | 86.05 |
| TECHNICAL SK LIGHT | Technology | 44,300 | 3 | INR 12,000 | INR 36,000 | 974 | 70.43 |
| GAMER AZHAR | Gaming | 10,900 | 3 | INR 12,000 | INR 36,000 | 702 | 27.73 |
| ET Edge | News | 10,800 | 1 | INR 12,000 | INR 12,000 | 163 | 88.75 |
| TGR SUVO | Gaming | 24,700 | 3 | INR 12,000 | INR 36,000 | 121,544 | 100.0 |

## 5. Readiness
- **5-Date & Ablation Evaluation Readiness**: **READY** (all 5 dates `2026-10-01`..`2026-10-29`, both baselines, and all 3 single-agent ablations are supported without modifying any underlying models or datasets).