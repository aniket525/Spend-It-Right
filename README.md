<<<<<<< HEAD
# Spend It Right — AI-Powered Influencer Investment & Campaign Planning Platform

> **"Make Every Creator Investment Count."**  
> Built for the **IIT Guwahati EnCode 2027** *Spend It Right* problem statement.

## Introduction
Given a campaign brief and a fixed budget, **Spend It Right** helps brand managers decide **which creators to back, how much each creator should receive, how many posts to buy, and what performance range to expect**.

## AI Architecture
- **Agent 1 — Trend Scout**: Forecasts 4-week topic growth across 65 frozen topics (`models/trend_scout/frozen_topics.csv`).
- **Agent 2 — Influencer Intel**: Predicts creator-level view performance relative to usual baselines (`log((views+1)/(usual+1))`) with calibrated 80% prediction intervals, supporting unseen creators.
- **Agent 3 — Campaign Auditor**: Detects engagement anomalies (5x spikes, posting gaps, domain drift) and evaluates brief suitability.
- **Intelligent Planner**: Coordinates all three agents, resolves disagreements, normalizes risk-adjusted reach (`log1p`), and solves an exact MILP (`scipy.optimize.milp`) enforcing all 5 IITG constraints and the 5-tier challenge rate card (`₹5k` to `₹3L/post`).
- **LLM Orchestrator**: Extracts structured briefs, explains recommendations, handles conversational follow-ups, and enforces numerical integrity (`gemini-3-flash-preview` + deterministic `MockLLMProvider`).

## Dataset
- **300 verified Indian YouTube creators** across **12 domains** (`data/master_creators.csv`).
- **12,000 videos** (40 latest per creator, `data/processed/processed_videos.csv`), 10% unseen creators held out (`unseen_creators.csv`), and strict temporal train/tuning/test splits.

## Quick Start
- **Local Development**: See [RUN_PROJECT.md](RUN_PROJECT.md) and [ENVIRONMENT_SETUP.md](ENVIRONMENT_SETUP.md).
- **Docker**: See [DOCKER_SETUP.md](DOCKER_SETUP.md) (`docker compose up --build`).
- **API & Architecture**: See [API_DOCUMENTATION.md](API_DOCUMENTATION.md) and [ARCHITECTURE.md](ARCHITECTURE.md).

## Known Limitations
- Current verified dataset covers YouTube creators only.
- `gemini-3.8-flash` experienced upstream `HTTP 503` high demand during testing, so `gemini-3-flash-preview` is configured as the primary live Gemini model (with automatic fallback to grounded deterministic explanations if an API error occurs).
- Live Razorpay keys are optional; development mode uses HMAC-SHA256 backend signature verification.
- Docker daemon execution was not run on the authoring host because `docker` CLI is not installed on that machine.
=======
# Spend-It-Right
An AI-powered influencer discovery and campaign planning platform that helps businesses identify the right content creators for their advertising campaigns by analysing creator performance, audience metrics, and engagement data.
>>>>>>> e183dd90ec5bf7160dff123d0a1c676b15e64dd2
