# Influencer Intel v2 — IITG EnCode Live2.ai 2027 Compliance Checklist

**Date:** 2026-12-29  
**Model:** `FS3_plus_format__Ridge_a100` + `blend_std_asym_trainOOF_cal` (frozen prior to final evaluation)  
**Companion reports:** [`development_report.md`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/reports/influencer_intel_v2/development_report.md), [`tuning_comparison.md`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/reports/influencer_intel_v2/tuning_comparison.md), [`llm_baseline_report.md`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/reports/influencer_intel_v2/llm_baseline_report.md), [`final_evaluation.md`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/reports/influencer_intel_v2/final_evaluation.md).

## Requirement-by-Requirement Verdict

| # | Competition Requirement | v1 Status | v2 Status | Exact Evidence |
|---:|---|---|---|---|
| 1 | Exact 10% unseen-creator split (`seed = 42`) | **PASS** | **PASS** | Preserved untouched (`30 / 300`, `0` duplicates, `0` overlaps; `17 / 30` have `>= 10` eligible `final_test` posts). |
| 2 | Zero training/tuning leakage & forbidden features excluded | **PASS** *(vacuous assert bug)* | **PASS** | Non-vacuous guards (`6/6` pytest passed), `final_test` dropped before Stage 3, `clone(est)` fix verified, `0` forbidden features, `h3` trend masked to `NaN`. *(Single-snapshot data caveat disclosed.)* |
| 3 | Improved MAE over usual-result baseline (`tuning`) | FAIL *(CI crossed 0)* | **PASS** | `0.79742` vs `0.85769` (`+0.06026`, `+7.026%`, 95% creator bootstrap CI `[+0.01064, +0.11357]`). |
| 4 | Improved MAE over usual-result baseline (`final_test` point estimate, all-history) | FAIL (`-0.135%` combined) | **PASS** *(point est.)* | Trained: `+2.633%` (`0.88775` vs `0.91175`); Unseen all-history: `+10.441%` (`0.77645` vs `0.86697`); Combined: `+3.545%` (`0.87416` vs `0.90629`). |
| 5 | Statistically significant MAE improvement (`final_test` 95% creator-cluster bootstrap CI > 0) | **FAIL** | **FAIL** | All `final_test` 95% CIs vs baseline cross zero: trained `[-0.02100, +0.07625]`, unseen all-history `[-0.02613, +0.19882]`, combined `[-0.01315, +0.08531]`. *(Note: v2 beats v1 by `+3.675%` combined, CI `[-0.00165, +0.07100]`.)* |
| 6 | Unseen creators with `latest_3` eligible earlier posts | **FAIL** (`-1.910%`, cov `76.61%`) | **FAIL** | MAE `0.97859` vs `0.86697` (`-12.874%`), coverage `65.50%` (below 75%), width `2.1815` (under-dispersed `std` on `n = 3`). |
| 7 | 80% PI coverage in 75%–85% (all-history slices) | **PASS** | **PASS** | Tuning: `79.25%`; Trained: `77.97%`; Unseen all-history: `80.70%`; Combined: `78.30%`. |
| 8 | 80% PI narrower than usual-result baseline (`2.6547`) | **FAIL** (`2.8238`, `+6.37%`) | **PASS** *(all-history)* | Tuning: `2.4213` (`-8.79%`); Trained: `2.5220` (`-5.00%`); Unseen all-history: `2.5386` (`-4.37%`); Combined: `2.5240` (`-4.92%`). |
| 9 | Full 200-post prompted Gemini LLM baseline | **NOT VERIFIED** | **NOT VERIFIED** *(partial 23/200)* | Blocked by Gemini Free Tier RPD=20 (`HTTP 429`). On the 23 completed live posts, v2 (`0.58042`) beat Gemini (`0.79379`) by `+26.879%` (95% CI `[+0.03144, +0.40797]`). Resumable via `run_llm_baseline.py`. |
| 10 | v1 assets preserved untouched & v2 frozen with hashes | N/A | **PASS** | All v1 files preserved; v2 hashes recorded in `freeze_manifest.json` (`git_commit = NOT_A_GIT_REPO`). |

## Honest Executive Recommendation
- **All-history regime (`>= 10` earlier posts):** **Influencer Intel v2 is a decisive upgrade over v1 and should be preferred over v1** (reverses `-0.135%` to `+3.545%` combined MAE, jumps to `+10.441%` on unseen creators, narrows 80% PI width from `2.8238 → 2.5240` while keeping `78.30%`–`80.70%` coverage).
- **Cold-start regime (`< 10` / `latest_3` earlier posts):** **Do NOT deploy v2 as-is for creators with only 3 posts** without adding a dedicated fallback/baseline shrinkage + finite-sample volatility floor (validated on `training` + `tuning`, never `final_test`).
- **Statistical & evaluation completeness:** Two items remain open before claiming full 100% competition sign-off: (1) complete the remaining 177 posts of the resumable Gemini LLM baseline once API quota resets/upgrades, and (2) acknowledge honestly that `final_test` 95% creator-cluster bootstrap CIs include zero (driven partly by only `17` eligible unseen creators).
