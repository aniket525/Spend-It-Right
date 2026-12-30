# Spend It Right — API Documentation

Interactive OpenAPI/Swagger documentation is available at `/docs` when the FastAPI backend is running.

## Authentication & Trial
- `POST /api/auth/register` — Register user and activate 7-day free trial (`15` AI operations).
- `POST /api/auth/login` — Authenticate and receive JWT bearer token.
- `POST /api/auth/demo-evaluator` — Instant IITG Judge / Evaluator demo token (`EVALUATOR_DEMO_MODE=true`).
- `POST /api/auth/reset-password` — Update account password.
- `GET /api/auth/me` / `PUT /api/auth/profile` — Read/update current user profile.

## Campaigns, AI Agents & Planner
- `GET /api/dashboard` — Dataset overview (300 creators, 12,000 videos), recent campaigns, subscription & AI usage logs.
- `GET /api/creators` — Filterable directory of verified YouTube creators and challenge rate-card pricing.
- `POST /api/campaigns` / `GET /api/campaigns` / `GET /api/campaigns/{id}` — Create and inspect campaigns.
- `POST /api/campaigns/{id}/generate-plan` — Execute Trend Scout, Influencer Intel, Campaign Auditor, MILP Planner, and grounded LLM explanation.
- `GET /api/campaigns/{id}/plan` — Fetch latest spending plan.
- `POST /api/campaigns/{id}/follow-up` — Conversational follow-up (budget changes, exclusions, comparisons, creator evidence).
- `POST /api/campaigns/{id}/approve` — Human approval marker (does not initiate real-world payouts).
- `GET /api/reports/{id}?format=json|markdown` — Exportable campaign report (remains accessible after trial expiry).

## Subscriptions & Payments
- `GET /api/subscription` / `GET /api/subscription/plans` — Current subscription, payment history, and plan catalog.
- `POST /api/subscription/checkout` — Create payment transaction record.
- `POST /api/subscription/verify-payment` — Backend HMAC-SHA256 signature verification & duplicate-payment protection.
- `POST /api/subscription/webhook` — Razorpay webhook signature verification.
- `POST /api/subscription/cancel` — Cancel active subscription.
