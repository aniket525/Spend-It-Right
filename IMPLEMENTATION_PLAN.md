# IMPLEMENTATION PLAN — Spend It Right (Complete Application Upgrade)

**Date**: 2026-12-28  
**Project**: Spend It Right (IITG EnCode / Live2.ai Challenge)  
**Mode**: Incremental upgrade preserving all existing datasets, frozen ML artifacts, unseen-creator splits, evaluation reports, and official IITG constraints.

---

## 1. Current Architecture & Existing Functionality
- **ML & Agent Layer (`scripts/`, `models/`, `data/`)**:
  - `data/master_creators.csv` (300 unique verified Indian YouTube creators across 12 primary domains: Gaming, Technology, Finance, News, Entertainment, Education, Travel, Fitness, Food, Beauty, Lifestyle, Sports) + `data/processed/processed_videos.csv` (12,000 videos, 40 latest per creator). Note: extra rows in `creator_batch3/5/6` are the 18 disqualified creators replaced by `replacement_creators.csv` and must NOT be reintroduced.
  - **Trend Scout**: 65 frozen topics (`HistoricalAverage` 4-week growth forecasting).
  - **Influencer Intel**: Ridge + calibrated 80% prediction intervals (`log((views+1)/(usual+1))`).
  - **Campaign Auditor**: Isolation Forest + content classifier + trust scoring.
  - **Intelligent Planner**: Exact MILP (`scipy.optimize.milp`) enforcing the 5 IITG constraints and 5-tier challenge rate card (`₹5k`, `₹12k`, `₹40k`, `₹1.2L`, `₹3L`).
  - **LLM Orchestrator**: `GeminiHTTPProvider`, `OpenAICompatibleHTTPProvider`, and deterministic `MockLLMProvider`.
- **Web Application (`backend/`, `frontend/`, `database/`)**:
  - FastAPI backend + SQLite (`database/spend_it_right.db`) + JWT auth + 7-day free trial + Razorpay/dev HMAC verification.
  - React + Vite + TypeScript + Tailwind CSS frontend with SaaS landing page, 5-step campaign wizard, Spending Plan Dashboard, and Recharts allocation chart.
  - Docker Compose (`backend/Dockerfile`, `frontend/Dockerfile`, `frontend/nginx.conf`, `docker-compose.yml`).

---

## 2. Problems Discovered (10 Requested Updates)
1. **Edit Campaign broken**: `DashboardShell.tsx` opens a blank wizard instead of pre-populating the existing campaign; `backend/routers/campaigns_router.py` lacks `PUT /api/campaigns/{id}` and recalculation/versioning support.
2. **Account Settings minimal**: Only displays static name/email/role; lacks editable profile, password change with current-password verification, email verification status, preferences, AI config status, and account deletion.
3. **No individual creator pricing**: Only displays subscriber-bracket challenge rate-card prices (causing many creators to show `₹3,00,000/post`). Needs a separate **Individual Creator Pricing Estimator** alongside the official challenge benchmark.
4. **Fashion category missing**: No creator has primary `domain == 'Fashion'`, though **81 historical posts across 37 verified creators** mention fashion/style/outfit/clothing keywords. Category options and filtering omit Fashion.
5. **AI Assistant renders raw Markdown**: `SpendingPlanDashboard.tsx` renders plain text (`**`, `##`, tables unformatted) instead of sanitized React Markdown.
6. **Gemini model configuration hardcoded**: Model IDs are split across config and provider defaults rather than centralized via `GEMINI_MODEL` env var; candidate Gemini 4 / Helium / Flash models must be verified live.
7. **Subscription & Billing page sparse**: Missing days remaining, AI ops remaining, trial benefits, full plan feature comparison, usage statistics, and full billing history table.
8. **Artificial 300-creator API/UI cap**: `campaigns_router.py` enforces `le=300` on `/api/creators` without pagination (`page`/`page_size`/`total`), and frontend text hardcodes `300` instead of using dynamic dataset totals.
9. **Homepage animations missing**: Lacks smooth fade-in-up hero entrance, subtle Demo Allocation Preview hover scale (`1.015`) + shadow/border enhancement, card hover elevation, viewport counters, and `prefers-reduced-motion` support.
10. **Subscription upgrade lacks proper checkout flow**: Clicking Upgrade in `DashboardShell.tsx` computes a dev HMAC signature in the browser and immediately activates the subscription. Must move to a **dedicated Checkout Page** with base price + configurable GST + total payable, clearly labelled **Test Payment Mode**, server-side verification only (no secret in frontend!), plus failure/cancellation flows.

---

## 3. Proposed Changes & Files to Modify/Create
- **New Backend / ML Helper**:
  - `scripts/planner/pricing_estimator.py`: Deterministic Individual Creator Pricing Estimator (returns `estimated_price_inr`, `benchmark_price_inr`, `price_range_low_inr`, `price_range_high_inr`, `pricing_confidence`, `pricing_explanation`). Keeps `rate_card.py` untouched!
- **Backend Updates**:
  - `backend/config.py`: Central `GEMINI_MODEL` env var, `GST_RATE` (default `0.18`), plan catalog with explicit campaign limits/features.
  - `backend/models.py` + backward-compatible startup migration in `backend/main.py`: Add `email_verified`, `preferences_json` on `users`; `needs_recalculation` on `campaigns`; `base_amount_inr`, `gst_amount_inr`, `total_amount_inr`, `currency` on `payments`.
  - `backend/services/ai_service.py`: Include `pricing_estimator` outputs per creator, support `Fashion` keyword mapping across historical posts (with transparent coverage note), remove artificial 300 cap via paginated `get_creators_directory`, support `pricing_policy` (`"benchmark"` default for IITG compliance, `"estimated"` optional), record exact `model` + `fallback_used`.
  - `backend/routers/auth_router.py`: Add `POST /api/auth/change-password`, `POST /api/auth/resend-verification`, `PUT /api/auth/preferences`, `GET /api/auth/ai-status` (never exposes keys!), `DELETE /api/auth/account`.
  - `backend/routers/campaigns_router.py`: Add `PUT /api/campaigns/{id}` (edit without duplicating, preserve historical plan versions, flag `needs_recalculation`), return `plan_versions` in `GET /api/campaigns/{id}`, add server-side pagination (`page`, `page_size`, `total`) on `GET /api/creators`, expose `pricing_policy` & dynamic dataset counts.
  - `backend/routers/subscription_router.py`: Proper multi-step checkout (base + configurable GST + total), server-side-only test payment completion (`POST /api/subscription/test-complete`, gated by `PAYMENT_MODE != "razorpay_live"`), `POST /api/subscription/fail-payment`, enriched `GET /api/subscription` stats (`days_remaining`, `total_campaigns`, `total_reports`, `ai_ops_remaining`, `payments`), strict duplicate/amount/ownership verification.
- **Orchestrator Updates**:
  - `scripts/orchestrator/llm_provider.py` & `models/orchestrator/orchestrator_config.json`: Read `GEMINI_MODEL` env var from a single central place; never silently switch models; keep `MockLLMProvider`.
- **Frontend Updates (`frontend/`)**:
  - Install `react-markdown`, `remark-gfm`, `rehype-sanitize`.
  - New `frontend/src/components/MarkdownMessage.tsx` (sanitized Markdown renderer with tables, code, links, INR readability).
  - New `frontend/src/components/AccountSettings.tsx` (6 complete backend-connected sections).
  - New `frontend/src/components/SubscriptionPage.tsx` (Sections A–F).
  - New `frontend/src/components/CheckoutPage.tsx` (base price, GST, total, test-mode warning, confirm/fail/cancel states).
  - Update `CampaignWizard.tsx` (full edit-mode pre-population + Fashion category + coverage note + dynamic counts).
  - Update `SpendingPlanDashboard.tsx` (Markdown assistant + timestamps/loading/auto-scroll, individual estimated vs benchmark pricing, plan version selector, edit campaign trigger, recalculation banner).
  - Update `DashboardShell.tsx` (paginated creators, dynamic dataset counts, Fashion filter, route to AccountSettings / SubscriptionPage / CheckoutPage, remove browser-side HMAC secret!).
  - Update `LandingPage.tsx` & `index.css` (subtle professional animations + `prefers-reduced-motion`).

---

## 4. Database Migration & ML Risks
- **Migration Safety**: Backup `database/spend_it_right.db` before running startup `ALTER TABLE` migrations (`IF NOT EXISTS` / column inspection). No existing user/campaign/payment rows deleted.
- **ML Preservation Risk**: Zero changes to `.joblib` models, `frozen_topics.csv`, `master_creators.csv`, `master_videos.csv`, `processed_videos.csv`, or `unseen_creators.csv`. Challenge benchmark rate card remains the default evaluation pricing policy in `PlannerAgent`.

---

## 5. Testing Strategy
- Baseline + post-upgrade runs of: `tests/test_backend_e2e.py` (expanded to all 30 backend checks), `tests/test_pricing_estimator.py`, `scripts/orchestrator/test_orchestrator.py`, `scripts/planner/test_planner_agent.py`, `scripts/orchestrator/test_live_gemini.py`, and `frontend` `tsc && vite build`.
- Audit Dockerfiles/Compose (`docker` CLI absent on host, documented honestly).
- Write `IMPLEMENTATION_REPORT.md`, `TESTING_REPORT.md`, `CHANGELOG.md`, `FINAL_COMPLETION_CHECKLIST.md`, and update existing docs.
