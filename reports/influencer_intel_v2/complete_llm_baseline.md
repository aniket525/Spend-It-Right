# Complete Gemini LLM Baseline — Status Report

**Date:** 2026-12-29  
**Status:** **INCOMPLETE / NOT VERIFIED (23 / 200 completed; 177 remaining due to Free Tier `HTTP 429` daily quota)**  
**Model ID:** `gemini-3-flash-preview`  
**Sample:** [`data/processed/influencer_intel_llm_baseline_sample.csv`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/data/processed/influencer_intel_llm_baseline_sample.csv) (`100` `training_creator` + `100` `unseen_creator`; **no creator names** provided).  
**Checkpoint files (preserved intact):**
- Raw audit log (exact prompts, responses, tokens, latency, errors): `reports/influencer_intel_v2/llm_baseline_raw_log.jsonl`
- Predictions CSV: [`reports/influencer_intel_v2/llm_baseline_predictions.csv`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/reports/influencer_intel_v2/llm_baseline_predictions.csv)

## 1. Exact Checkpoint & Live Quota Verification

A **single** minimal probe call was sent to `gemini-3-flash-preview` on `2026-12-29` before attempting any resume, confirming the Free Tier daily limit remains exhausted:

```text
HTTP 429 RESOURCE_EXHAUSTED
Quota exceeded for metric: generativelanguage.googleapis.com/generate_content_free_tier_requests,
limit: 20, model: gemini-3-flash, description: Generate content requests per day limit exceeded on Free Tier.
Please retry in 20h38m5.440913489s.
```

| Category | Required | Completed (`OK`) | Remaining (`QUOTA_EXCEEDED_429`) |
|---|---:|---:|---:|
| `training_creator` | 100 | **13** | **87** |
| `unseen_creator` | 100 | **10** | **90** |
| **Total** | **200** | **23** | **177** |

No duplicate API requests were sent, no predictions were fabricated, and execution stopped safely once the quota block was confirmed.

## 2. Partial Matched Comparison (`n = 23` ONLY — NOT the full 200-post baseline)

*(Taken unchanged from locked [`final_evaluation_metrics.json`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/reports/influencer_intel_v2/final_evaluation_metrics.json); `1,000x` creator-cluster bootstrap, `seed = 42`.)*

| Model | Posts | Creators | MAE | Imp vs Baseline | % Imp | 95% CI vs Baseline | 80% Cov | Mean Width |
|---|---:|---:|---:|---:|---:|---|---:|---:|
| Usual-result baseline | 23 | 20 | 0.71293 | 0.00000 | 0.000% | — | 86.96% | 2.6547 |
| **`Gemini_LLM_Baseline`** | 23 | 20 | **0.79379** | **-0.08085** | **-11.341%** | `[-0.22221, +0.06529]` | 82.61% | 2.5548 |
| Influencer Intel v1 | 23 | 20 | 0.68017 | +0.03276 | +4.596% | `[-0.08436, +0.15743]` | 86.96% | 2.8238 |
| **Influencer Intel v2** | 23 | 20 | **0.58042** | **+0.13251** | **+18.586%** | `[-0.01835, +0.30009]` | 91.30% | 2.6358 |

- Direct `v2 vs Gemini LLM` bootstrap (`n = 23`, 20 creators): **`+0.21336`** (`+26.879%`), 95% CI **`[+0.03144, +0.40797]`**.
- **Important:** Do NOT treat `n = 23` as fulfilling the 200-post competition baseline requirement.

## 3. Resume Instructions (Once Quota Resets or Billing Is Enabled)
```powershell
python -u scripts/influencer_intel_v2/run_llm_baseline.py
python scripts/influencer_intel_v2/evaluate_final_v2.py
```
Because `llm_baseline_raw_log.jsonl` already checkpoints all 23 valid rows, resuming will send **at most 177 API calls** (zero wasted duplicates). Note that at the Free Tier limit of `20` requests/day, completing all 177 remaining calls without billing would take ~9 calendar days; enabling pay-as-you-go billing on Google AI Studio allows completing all 177 in one run (~1–2 minutes).
