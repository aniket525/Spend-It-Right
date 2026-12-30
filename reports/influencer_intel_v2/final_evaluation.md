# Influencer Intel v2 — Locked Final Evaluation Report

**Freeze gate:** Executed strictly **after** freezing `FS3_plus_format__Ridge_a100` + `blend_std_asym_trainOOF_cal` (`freeze_manifest.json` SHA-256 `7bb86f3bc146dd4e9c7438b2635ed387c8d3f4484004461b00dc0e798dc29625`).  
**Bootstrap protocol:** 1,000-repetition **creator-cluster** bootstrap (`channel_id` resampling, `seed = 42`).  
**Evidence files:** [`final_evaluation_metrics.json`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/reports/influencer_intel_v2/final_evaluation_metrics.json), [`final_evaluation_metrics.csv`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/reports/influencer_intel_v2/final_evaluation_metrics.csv).

## 1. Main Locked `final_test` Results (All 4 Required Slices)

| Slice | Model | Posts | Creators | MAE | Imp vs. Base (`base - mod`) | % Imp | 95% Bootstrap CI vs. Base | CI > 0? | 80% Cov | Mean Width |
|---|---|---:|---:|---:|---:|---:|---|---|---:|---:|
| **`final_test` (trained creators)** | Usual-result baseline | 1,230 | 145 | 0.91175 | 0.00000 | 0.000% | — | — | 79.02% | 2.6547 |
| **`final_test` (trained creators)** | Influencer Intel v1 | 1,230 | 145 | 0.91354 | -0.00179 | -0.196% | `[-0.03151, +0.02828]` | No | 77.56% | 2.8238 |
| **`final_test` (trained creators)** | **Influencer Intel v2** | **1,230** | **145** | **0.88775** | **+0.02401** | **+2.633%** | **`[-0.02100, +0.07625]`** | **No** | **77.97%** | **2.5220** |
| **`final_test` (unseen, all history)** | Usual-result baseline | 171 | 17 | 0.86697 | 0.00000 | 0.000% | — | — | 80.12% | 2.6547 |
| **`final_test` (unseen, all history)** | Influencer Intel v1 | 171 | 17 | 0.86416 | +0.00282 | +0.325% | `[-0.04802, +0.05436]` | No | 78.95% | 2.8238 |
| **`final_test` (unseen, all history)** | **Influencer Intel v2** | **171** | **17** | **0.77645** | **+0.09052** | **+10.441%** | **`[-0.02613, +0.19882]`** | **No** | **80.70%** | **2.5386** |
| **`final_test` (unseen, latest 3)** | Usual-result baseline | 171 | 17 | 0.86697 | 0.00000 | 0.000% | — | — | 80.12% | 2.6547 |
| **`final_test` (unseen, latest 3)** | Influencer Intel v1 | 171 | 17 | 0.88353 | -0.01656 | -1.910% | `[-0.04512, +0.01162]` | No | 76.61% | 2.8238 |
| **`final_test` (unseen, latest 3)** | **Influencer Intel v2** | **171** | **17** | **0.97859** | **-0.11161** | **-12.874%** | **`[-0.25322, +0.00332]`** | **No** | **65.50%** | **2.1815** |
| **`final_test` (combined)** | Usual-result baseline | 1,401 | 162 | 0.90629 | 0.00000 | 0.000% | — | — | 79.16% | 2.6547 |
| **`final_test` (combined)** | Influencer Intel v1 | 1,401 | 162 | 0.90751 | -0.00122 | -0.135% | `[-0.02952, +0.02964]` | No | 77.73% | 2.8238 |
| **`final_test` (combined)** | **Influencer Intel v2** | **1,401** | **162** | **0.87416** | **+0.03213** | **+3.545%** | **`[-0.01315, +0.08531]`** | **No** | **78.30%** | **2.5240** |

## 2. Direct Head-to-Head Bootstrap: `v2 vs v1` (1,000 Creator-Cluster Resamples)

| Slice | v1 MAE | v2 MAE | Improvement (`v1 - v2`) | % Imp | 95% Bootstrap CI | CI > 0? |
|---|---:|---:|---:|---:|---|---|
| `final_test` (trained creators) | 0.91354 | 0.88775 | **+0.02579** | +2.823% | `[-0.00753, +0.06449]` | No |
| `final_test` (unseen, all history) | 0.86416 | 0.77645 | **+0.08771** | +10.149% | `[-0.01632, +0.18364]` | No |
| `final_test` (unseen, latest 3) | 0.88353 | 0.97859 | **-0.09505** | -10.759% | `[-0.22242, +0.00895]` | No |
| `final_test` (combined) | 0.90751 | 0.87416 | **+0.03335** | +3.675% | `[-0.00165, +0.07100]` | No |

## 3. Prompted Gemini LLM Baseline (Partial: `23 / 200` completed)
Full details in [`llm_baseline_report.md`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/reports/influencer_intel_v2/llm_baseline_report.md). On the 23 completed live `gemini-3-flash-preview` posts:
- Baseline MAE: `0.71293` | Gemini LLM MAE: `0.79379` (`-11.341%` vs baseline) | v1 MAE: `0.68017` | **v2 MAE: `0.58042` (`+18.586%` vs baseline; `+26.879%` vs Gemini LLM, 95% CI `[+0.03144, +0.40797]`)**.
- Status remains **NOT VERIFIED** for the full 200-post requirement due to the Gemini Free Tier RPD=20 quota.

## 4. Honest Synthesis: Where v2 Improved vs. Where v2 Still Fails

### Clear Practical Gains (All-History Regime, `>= 10` earlier posts)
- **Point MAE:** v2 substantially outperforms **both** the usual-result baseline and v1 across every all-history `final_test` slice (`+2.633%` trained, **`+10.441%` unseen**, `+3.545%` combined), reversing v1's negative overall performance (`-0.135% → +3.545%`).
- **Prediction Interval Width:** v2 beats **both** the baseline (`2.6547`) and v1 (`2.8238`) on every all-history `final_test` slice (`2.5220`–`2.5386`, **-4.37% to -5.00% narrower than baseline, -10.10% to -10.69% narrower than v1**).
- **Prediction Interval Coverage:** Dead-center inside `[75%, 85%]` on every all-history slice (`77.97%` trained, **`80.70%` unseen**, `78.30%` combined).

### Clear Limitations & Remaining Failures (Do NOT Hide)
1. **Statistical significance on `final_test` (95% creator-cluster bootstrap):** Although v2 passed significance strictly on `tuning` (`[+0.01064, +0.11357]`), on `final_test` **every** creator-cluster 95% CI vs baseline still crosses zero (e.g., combined `[-0.01315, +0.08531]`, unseen all-history `[-0.02613, +0.19882]`). Thus we **cannot** claim statistically significant improvement at the 95% confidence level on `final_test` yet.
2. **Cold-start (`latest_3`) degradation — critical defect in v2:** On `final_test_unseen_latest_3`, v2 scored **`0.97859` MAE (`-12.874%` worse than baseline)** and **`65.50%` coverage (below 75%)** with overly narrow width **`2.1815`**.
   - **Root cause:** (a) Sample `std` with `ddof=0` computed on just 3 posts severely underestimates creator volatility, shrinking `s = 0.4403 + 0.4211 * std` and collapsing PI coverage; (b) `FS3` tail/format statistics (`max_minus_med`, `med_minus_min`, `skew`, `iqr`, `same_fmt60`) become noisy extremes on 3 posts when the model was trained on 10 posts.
   - **Do NOT re-tune on `final_test`.** For any future v3 iteration, train a dedicated 3-post cold-start fallback model (or apply shrinkage toward the baseline `0` + finite-sample Bessel/Bayesian volatility floor when `n_hist < 10`) evaluated purely via `training` + `tuning`.
3. **LLM baseline incomplete (`23 / 200`):** Blocked by Free Tier daily quota (`HTTP 429`).
4. **Effective unseen-creator sample size:** Only `17 / 30` unseen creators have `>= 10` eligible `final_test` posts (`171` rows), creating wide bootstrap CIs (`±0.11` MAE).
5. **Single-date collection snapshot:** `views`/`likes`/`comments` reflect December 2026 cumulative totals, not exact 7-day point-in-time counts.
