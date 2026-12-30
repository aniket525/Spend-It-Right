# Gemini 3.8 Flash HTTP 503 Diagnostic Report

**Project**: Spend It Right (EnCode 2027)  
**Date**: 2026-12-27  
**Diagnostic Script & Raw Sanitised Evidence**: `scripts/orchestrator/diagnose_gemini_503.py`, `reports/orchestrator/gemini_503_diagnostic.json`

---

## 1. Root Cause Established
**Model-specific temporary capacity / high-demand saturation on `gemini-3.8-flash` (`HTTP 503 UNAVAILABLE`)** — NOT an API configuration defect, NOT an authentication/key restriction, and NOT a global Gemini outage.

- **Evidence**:
  - `GET https://generativelanguage.googleapis.com/v1beta/models` returned `HTTP 200` with `gemini-3.8-flash` supporting `generateContent`.
  - Every `generateContent` call to `gemini-3.8-flash` returned Google's explicit high-demand error (`"status": "UNAVAILABLE"`).
  - Using the **exact same** endpoint structure, `x-goog-api-key` authentication header, and minimal JSON payload, `gemini-3-flash-preview` succeeded with **`HTTP 200 OK` (`"SUCCESS."`) in `2,426.34 ms`**.

---

## 2. Minimal Generation Test & 3-Attempt Retry Results (`gemini-3.8-flash`)
- **Endpoint**: `https://generativelanguage.googleapis.com/v1beta/models/gemini-3.8-flash:generateContent`
- **Payload**: `{"contents": [{"role": "user", "parts": [{"text": "Reply with the word SUCCESS."}]}]}` (no Planner, no agents, no JSON mode).

| Attempt | Backoff Before | HTTP Status | Latency (ms) | Google Error Status | Sanitised Response Body |
|---:|---|---:|---:|---|---|
| 1 | 0s | `503` | `3,782.75` | `UNAVAILABLE` | `"This model is currently experiencing high demand. Spikes in demand are usually temporary. Please try again later."` |
| 2 | 2s | `503` | `4,807.52` | `UNAVAILABLE` | `"This model is currently experiencing high demand. Spikes in demand are usually temporary. Please try again later."` |
| 3 | 4s | `503` | `1,974.83` | `UNAVAILABLE` | `"This model is currently experiencing high demand. Spikes in demand are usually temporary. Please try again later."` |

- **Response Headers Observed**: `content-type: application/json; charset=UTF-8`, `date: Sun, 27 Dec 2026 12:16:32–45 GMT`, `server: scaffolding on HTTPServer2`. No `retry-after` or correlation ID header was returned on the 503 responses.

---

## 3. API Configuration Findings
- **Model Name & Availability**: `gemini-3.8-flash` (`version: "3.0"`, `displayName: "Gemini 3.8 Flash"`) is listed in `v1beta/models` with `supportedGenerationMethods: ["generateContent", "countTokens", "createCachedContent", "batchGenerateContent"]`.
- **Endpoint & Auth**: `v1beta` endpoint construction, `x-goog-api-key` header, and request JSON structure are all valid (confirmed by `HTTP 200` on `gemini-3-flash-preview`).
- **API Key Restrictions**: None blocking `generateContent`.

---

## 4. Model Fallback Investigation (Single Minimal Probe Each)

| Candidate Model | HTTP Status / Outcome | Latency (ms) | Notes |
|---|---|---:|---|
| **`gemini-3-flash-preview`** | **`200 OK`** | `2,426.34` | Returned `"SUCCESS."` (`promptTokenCount=7`, `candidatesTokenCount=2`, `thoughtsTokenCount=101`, `totalTokenCount=110`, `responseId="zAExa9KdD8K6g8UPiqyvkAw"`). |
| `gemini-3.7-flash` | `ReadTimeout` | `30,313.88` | Timed out at 30s. |
| `gemini-2.5-flash` | `404 NOT_FOUND` | `867.77` | Deprecated for new users; Google message recommends `models/gemini-3.5-flash-lite`. |

*(Default model in `llm_provider.py` and `orchestrator_config.json` was **not** changed pending user approval.)*

---

## 5. Recommended Next Action
1. **Approve switching** `default_gemini_model` (and `GeminiHTTPProvider` default) to **`gemini-3-flash-preview`** (verified working `HTTP 200` in `2.43 s`), and re-run `scripts/orchestrator/test_live_gemini.py` to complete end-to-end live orchestration verification (NL extraction, clarification, Planner execution, follow-up, and token tracking).
2. *(Optional)* Keep `gemini-3.8-flash` as a secondary option once upstream high-demand capacity clears.
