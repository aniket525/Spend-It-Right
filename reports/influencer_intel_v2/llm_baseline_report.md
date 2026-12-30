# Prompted Gemini LLM Baseline Report — Spend It Right

**Status:** **NOT VERIFIED (PARTIAL — 23 / 200 completed; blocked by Gemini Free Tier daily quota `HTTP 429`)**  
**Model ID:** `gemini-3-flash-preview` (via Google Generative Language REST API v1beta)  
**Prompt template:** Verbatim [`reports/influencer_intel/llm_baseline_prompt_template.txt`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/reports/influencer_intel/llm_baseline_prompt_template.txt)  
**Input sample:** [`data/processed/influencer_intel_llm_baseline_sample.csv`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/data/processed/influencer_intel_llm_baseline_sample.csv) (`100` `training_creator` + `100` `unseen_creator` `final_test` posts; **no creator names** provided).  
**Saved artifacts:**
- Resumable raw audit log (prompts + raw responses + tokens + latency): `reports/influencer_intel_v2/llm_baseline_raw_log.jsonl`
- Scored predictions CSV: [`reports/influencer_intel_v2/llm_baseline_predictions.csv`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/reports/influencer_intel_v2/llm_baseline_predictions.csv)

## 1. Execution Status & Quota Block

| Status | Count | Breakdown |
|---|---:|---|
| `OK` (valid JSON prediction parsed) | **23** | `13` `training_creator` + `10` `unseen_creator` (`20` unique creators) |
| `QUOTA_EXCEEDED_429` | **177** | Blocked before completion; **not fabricated** |
| **Total sample** | **200** | `100` `training_creator` + `100` `unseen_creator` |

**Exact API Error Captured (verified with single probe):**
```text
HTTP 429 RESOURCE_EXHAUSTED
Quota exceeded for metric: generativelanguage.googleapis.com/generate_content_free_tier_requests,
limit: 20, model: gemini-3-flash, description: Generate content requests per day limit exceeded on Free Tier.
Please retry in 21h11.497188233s.
```
*(Three requests beyond 20 succeeded concurrently before quota enforcement cut off subsequent calls.)*

## 2. Token Usage & Latency (23 Completed Live Requests)
- `input_tokens` sum: **8,898**
- `output_tokens` sum: **759**
- `total_tokens` sum: **40,242** *(includes ~30,585 internal reasoning/thinking tokens emitted by `gemini-3-flash-preview`)*
- Latency (ms): mean **6,297.2**, median **5,991.3**, max **9,912.6**

## 3. Matched Subset Results (23 Completed Rows ONLY — NOT the full 200-post requirement!)

*(1,000-repetition creator-cluster bootstrap, `seed = 42`. Do NOT generalize from `n = 23`!)*

| Subset | Model | Posts | Creators | MAE | Imp vs. Baseline | % Imp | 95% CI vs. Baseline | 80% Cov | Mean Width |
|---|---|---:|---:|---:|---:|---:|---|---:|---:|
| `llm_200_all` *(partial)* | Usual-result baseline | 23 | 20 | 0.71293 | 0.00000 | 0.000% | — | 86.96% | 2.6547 |
| `llm_200_all` *(partial)* | **`Gemini_LLM_Baseline`** | 23 | 20 | **0.79379** | **-0.08085** | **-11.341%** | `[-0.22221, +0.06529]` | 82.61% | 2.5548 |
| `llm_200_all` *(partial)* | Influencer Intel v1 | 23 | 20 | 0.68017 | +0.03276 | +4.596% | `[-0.08436, +0.15743]` | 86.96% | 2.8238 |
| `llm_200_all` *(partial)* | **Influencer Intel v2** | 23 | 20 | **0.58042** | **+0.13251** | **+18.586%** | `[-0.01835, +0.30009]` | 91.30% | 2.6358 |
| `llm_100_training_creators` *(partial)* | `Gemini_LLM_Baseline` | 13 | 13 | 0.79244 | -0.09273 | -13.253% | `[-0.32116, +0.12872]` | 76.92% | 2.4123 |
| `llm_100_training_creators` *(partial)* | Influencer Intel v2 | 13 | 13 | 0.53416 | +0.16555 | +23.660% | `[-0.00146, +0.34095]` | 92.31% | 2.5846 |
| `llm_100_unseen_creators` *(partial)* | `Gemini_LLM_Baseline` | 10 | 7 | 0.79554 | -0.06542 | -8.960% | `[-0.18267, +0.09149]` | 90.00% | 2.7400 |
| `llm_100_unseen_creators` *(partial)* | Influencer Intel v2 | 10 | 7 | 0.64057 | +0.08956 | +12.266% | `[-0.17665, +0.45217]` | 90.00% | 2.7023 |

- **Direct `v2 vs Gemini LLM` bootstrap (`n = 23`, 20 creators):** improvement **`+0.21336`** (`+26.879%`), 95% CI **`[+0.03144, +0.40797]`** (strictly > 0 on this partial subset).

## 4. How to Complete the Remaining 177 Posts
`run_llm_baseline.py` is **100% resumable** via `llm_baseline_raw_log.jsonl`. After the Free Tier daily quota resets (or once Gemini API billing is enabled on the Google AI Studio project), re-running:
```powershell
python -u scripts/influencer_intel_v2/run_llm_baseline.py
python scripts/influencer_intel_v2/evaluate_final_v2.py
```
will automatically skip the 23 completed `OK` posts, collect the remaining 177, and refresh the matched 200-post evaluation without touching any frozen model.
