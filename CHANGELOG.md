# CHANGELOG

## 2026-12-28 — Complete Application Upgrade
- Added `IMPLEMENTATION_PLAN.md`, `IMPLEMENTATION_REPORT.md`, `TESTING_REPORT.md`, `FINAL_COMPLETION_CHECKLIST.md`.
- Added Individual Creator Pricing Estimator (`scripts/planner/pricing_estimator.py`) alongside untouched IITG 5-tier challenge rate card (`rate_card.py`).
- Added `Fashion` domain keyword mapping (`81` posts across `37` verified creators) with transparent dataset coverage notes.
- Added `PUT /api/campaigns/{id}` with edit pre-population, `needs_recalculation` banner, and preserved plan versions (`v1`, `v2`, ...).
- Added full Account Settings (`AccountSettings.tsx`) and backend APIs (`change-password`, `resend-verification`, `preferences`, `ai-status`, `account` deletion).
- Added sanitized Markdown rendering (`MarkdownMessage.tsx` via `react-markdown`, `remark-gfm`, `rehype-sanitize`) in the AI Assistant.
- Centralized live Gemini model configuration via `GEMINI_MODEL` env var (`gemini-3-flash-preview` default; `gemini-4-hydrogen` verified alternate).
- Redesigned Subscription & Billing (`SubscriptionPage.tsx`) and built dedicated server-verified `CheckoutPage.tsx` with configurable GST (`GST_RATE=0.18`), test/live distinction, and removed frontend-side HMAC secret.
- Removed artificial `le=300` cap on `GET /api/creators` and added server-side pagination.
- Added subtle CSS animations, staggered hero entrance, Demo Allocation Preview hover scaling, and `prefers-reduced-motion` support.
- Fixed SQLite `ALTER TABLE` compatibility migration in `backend/main.py`.
