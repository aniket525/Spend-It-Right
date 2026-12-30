# Environment Setup

Copy `.env.example` to `.env` and configure:

| Variable | Required | Description |
|---|---|---|
| `GEMINI_API_KEY` | Optional (for live Gemini) | Google AI Studio key for `gemini-3-flash-preview`. Falls back to `MockLLMProvider` if unset. |
| `YOUTUBE_API_KEY` | Only for data collection | Not needed to run inference or the web app. |
| `LLM_PROVIDER` | Optional | `gemini` (default if `GEMINI_API_KEY` is set) or `mock`. |
| `JWT_SECRET` | Yes in production | Secret key for signing JWT auth tokens. |
| `EVALUATOR_DEMO_MODE` | Optional (`true`) | Enables 1-click IITG Judge / Evaluator demo login. |
| `RAZORPAY_KEY_ID` / `RAZORPAY_KEY_SECRET` | Optional | Leave blank for clearly labelled development payment signature verification. |
