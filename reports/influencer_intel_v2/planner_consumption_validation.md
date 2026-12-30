# Planner Consumption Validation Report — Influencer Intel v2

**Date:** 2026-12-29  
**Evidence:** [`live_backend_e2e_evidence.json`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/reports/influencer_intel_v2/live_backend_e2e_evidence.json).

## 1. Proof That Planner Consumes Live v2 Predictions & Intervals

On the exact same `₹10,00,000` Gaming campaign, switching `INFLUENCER_INTEL_V2_ENABLED` from `false` (v1) to `true` (v2) changed **every single creator's** predicted views, 80% prediction interval, risk-adjusted views, and `utility_per_post`:

| Creator | v1 Expected Views | v2 Expected Views | Delta | v2 80% Interval (`[low, high]`) | v2 `risk_adj_views_pre_mult` | v2 `utility_per_post` | Interval Ordered? |
|---|---:|---:|---:|---|---:|---:|---|
| Dhruv Rathee | 14,695,594.10 | **12,000,067.08** | -2,695,527.02 | `[3.90M, 37.34M]` | 9,974,917.00 | 14.223155 | **PASS** |
| Techno Gamerz | 11,518,584.18 | **10,654,214.15** | -864,370.03 | `[4.25M, 26.95M]` | 9,053,061.06 | 13.706454 | **PASS** |
| TGR SUVO | 121,636.36 | **113,460.74** | -8,175.62 | `[47.2K, 275.0K]` | 96,898.70 | 10.049037 | **PASS** |
| freefincal | 15,928.38 | **16,527.38** | +599.00 | `[4.9K, 56.4K]` | 13,620.79 | 7.451081 | **PASS** |
| TECHNICAL SK LIGHT | 974.62 | **534.78** | -439.84 | `[155, 1,859]` | 439.90 | 3.765623 | **PASS** |
| Jitin Chawla's Centre | 326.93 | **351.04** | +24.11 | `[93, 1,335]` | 286.52 | 4.383408 | **PASS** |
| Suman Sangeet | 107.69 | **63.78** | -43.91 | `[23, 175]` | 53.61 | 2.885161 | **PASS** |
| ET Edge | 163.51 | **158.71** | -4.80 | `[51, 497]` | 131.74 | 3.545284 | **PASS** |

- **Total objective value changed:** `126.6493` (v1) → **`124.1684`** (v2).
- **Aggregate expected views changed:** `26,631,590.75` (v1) → **`23,047,570.52`** (v2).
- **Selected creator set:** Identical `8` creators on this specific campaign (`selected_set_changed = false`) because `Techno Gamerz` and `Dhruv Rathee` still dominate the 2 allowed `1M+` slots and low-cost creators fill the remaining 6 slots.

## 2. Hard MILP Budget Allocation Verification (Flag ON)
- `total_budget`: `₹1,000,000.00`
- `total_expenditure`: `₹984,000.00` (**`<= budget` — PASS**)
- `remaining_budget`: `₹16,000.00`
- `selected_count`: `8` (**`>= 4` — PASS**)
- `million_plus_count`: `2` (**`<= 2` — PASS**)
- `max_posts_per_creator`: `3` (**`<= 3` — PASS**)
- `max_budget_share`: `30.0%` (**`<= 35%` — PASS**)

## 3. Ineligible Creator Safety Verification (`PlannerAgent(use_v2_router=True)`)
Tested directly with a 2-creator synthetic pool (`ZeroPost`: `0` posts; `ThreePost`: `3` posts):
- `feasible`: **`false`** (`"Only 0 eligible candidates available; at least 4 creators are required."`)
- `pre_rejected_count`: **`2`** (`ZeroPost`: `"Only 0 posts in prev 28d (need >= 3)"`, `ThreePost`: `"Only 2 posts in prev 28d (need >= 3)"`)
- `agent_failures`: **`[]`** (zero crashes, zero fabricated estimates)

## 4. Verification Summary
- [x] Real predictions consumed by Planner utility and MILP objective (**PASS**)
- [x] 80% prediction intervals preserved and propagated into downside penalty (`risk_adj_views_pre_mult`) (**PASS**)
- [x] Reliability metadata (`model_used`, `eligible_previous_post_count`, `reliability_tier`, `history_disclosure`) propagated cleanly (**PASS**)
- [x] Ineligible creators rejected safely without fabricated numbers (**PASS**)
- [x] Frozen v2 artifact SHA-256 unchanged (**PASS**)
- [ ] Minor metadata bug to patch in next approved edit: `duration_source` mislabeled `"campaign_requested"` when `planner_agent.py` pre-resolves `creator_historical_median`.
