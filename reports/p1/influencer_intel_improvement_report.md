# P1-C Report — Influencer Intel Generalization & Cold-Start Analysis

**Status:** **PASS (Investigation & Experimental Candidate Validated on Tuning; Frozen v1/v2 Preserved Untouched)**  
**Date:** 2026-12-30  
**Strict Data Discipline:** `eval_p1c_tuning_analysis.py` dropped **all `final_test` rows immediately on load**. Frozen v2 SHA-256 confirmed untouched: `7bb86f3bc146dd4e9c7438b2635ed387c8d3f4484004461b00dc0e798dc29625`. `INFLUENCER_INTEL_V2_ENABLED` remains `False`.

---

## 1. Original Problems Investigated
1. Locked `final_test` 95% creator-cluster CIs crossed zero (`[-0.02100, +0.07625]` trained, `[-0.02613, +0.19882]` unseen).
2. Raw frozen v2 degraded on `latest_3` unseen creators (`0.97859`, `-12.874%`, cov `65.50%`).
3. Gemini LLM baseline remained incomplete at **`23 / 200`** (`177` blocked by Free Tier daily quota `HTTP 429`).

---

## 2. Per-Domain Generalization on `tuning` (`n = 453`, `79` creators, NO `final_test`)

| Domain | Posts (`n`) | Creators | Baseline MAE | Frozen v2 MAE | Imp % |
|---|---:|---:|---:|---:|---:|
| Entertainment | 56 | 11 | 0.9753 | 0.7637 | **+21.69%** |
| Finance | 27 | 5 | 0.7425 | 0.6533 | **+12.01%** |
| Fitness | 68 | 9 | 1.0570 | 0.9302 | **+12.00%** |
| Travel | 54 | 6 | 0.6443 | 0.5825 | **+9.59%** |
| Education | 58 | 7 | 0.7800 | 0.7096 | **+9.02%** |
| Lifestyle | 14 | 2 | 0.8423 | 0.8117 | +3.63% |
| Gaming | 57 | 12 | 0.7339 | 0.7293 | +0.63% |
| Technology | 39 | 8 | 0.9107 | 0.9194 | **-0.95%** |
| Beauty | 29 | 8 | 0.6731 | 0.6855 | **-1.84%** |
| News | 29 | 6 | 1.1850 | 1.2076 | **-1.91%** |
| **Food** | 22 | 5 | 0.8608 | 0.9671 | **-12.35%** |

**Root cause:** One-hot `domain` weights overfit small-sample categories (`Food` `n=22`, `Beauty` `n=29`, `News` `n=29`).

---

## 3. Experimental Tuning Candidates (NO Frozen Model Overwritten)

| Candidate | `tuning` MAE | Imp vs Base (`0.85769`) | 95% Creator-Cluster Bootstrap CI | CI > 0? |
|---|---:|---:|---|:---:|
| Frozen v2 artifact (`Ridge_a100`, with `domain`) | `0.79742` | `+7.026%` | `[+0.01064, +0.11357]` | Yes |
| Refit `Ridge_a100` (with `domain`) | `0.79872` | `+6.875%` | `[+0.00963, +0.11047]` | Yes |
| **`exp_Ridge100_nodom` (domain-free)** | **`0.79590`** | **`+7.204%`** | **`[+0.01201, +0.11306]`** | **Yes** |
| `exp_Ridge300_nodom` | `0.79908` | `+6.834%` | `[+0.01137, +0.10695]` | Yes |
| `exp_Ridge300_dom` | `0.79993` | `+6.734%` | `[+0.01113, +0.10645]` | Yes |
| `exp_Huber_a10_nodom` | `0.80606` | `+6.019%` | `[-0.00174, +0.10738]` | No |

- **Key finding:** Dropping one-hot `domain` improves `tuning` MAE (`0.79872 → 0.79590`, **`+0.33 pts`**) and raises the lower 95% CI bound (`+0.00963 → +0.01201`). **Preserved strictly as an experimental v3 candidate** — frozen v2 was **not** overwritten.

---

## 4. Cold-Start Generalization (`k = 0..10`, Existing Tuning Summary)
| Route Method | Mean MAE | Mean Imp % | Cov Range | Mean Width | `k=3` MAE | `k=3` Cov |
|---|---:|---:|---|---:|---:|---:|
| `F2_v2_shrunk_0p5_EB_PI` (`k=6..9`) | `0.8367` | `+2.45%` | `79.03%–80.35%` | `2.6587` | `0.8427` | `79.25%` |
| `F3_compact_ridge_EB_PI` (`k=1..5`) | `0.8380` | `+2.30%` | `79.25%–81.46%` | `2.6312` | **`0.8397`** | **`80.79%`** |
| `F1_usual_baseline` (`k=0`) | `0.8577` | `0.00%` | `78.37%` | `2.6547` | `0.8577` | `78.37%` |
| `F0_frozen_v2_direct` (no router) | `0.8605` | `-0.32%` | `46.58%–79.03%` | `2.0741` | `0.8825` | `68.43%` |

*(Verified in [`scripts/influencer_intel_cold_start/eval_p1c_tuning_analysis.py`](file:///C:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/scripts/influencer_intel_cold_start/eval_p1c_tuning_analysis.py).)*

---

## 5. Remaining Limitations
- **Gemini LLM baseline:** Still **`23 / 200` `OK`** (`177` `QUOTA_EXCEEDED_429`); NOT claimed complete.
- **Sample size:** Only `17/30` unseen creators have `>= 10` eligible `final_test` posts, keeping confidence intervals wide without collecting longer creator histories.
- **Frozen v1/v2 artifacts:** Untouched and verified.
