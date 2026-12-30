import { expect, test } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";

const ARTIFACT_DIR = path.resolve(process.cwd(), "tests/e2e/artifacts");
fs.mkdirSync(ARTIFACT_DIR, { recursive: true });

test("null, missing, non-finite fields and cold-start tiers render safely without crashing", async ({ page }, testInfo) => {
  const mode = (testInfo.project.metadata as any).mode as "v1" | "v2";
  // Run mocked null-safety suite once on v2 project to avoid duplicate work
  test.skip(mode !== "v2", "Null-safety mock test only needs to run once on v2-on project.");

  const consoleErrors: string[] = [];
  const pageErrors: string[] = [];
  page.on("console", (msg) => {
    if (msg.type() === "error") consoleErrors.push(msg.text());
  });
  page.on("pageerror", (err) => pageErrors.push(String(err)));

  const mockCampaign = {
    id: 99,
    campaign_name: "Null Safety Edge Case Campaign",
    brand_description: "Mock test",
    objective: "Brand Awareness",
    domain: "Gaming",
    description: "Tests missing/null fields and cold-start badges.",
    target_age_group: "18-34",
    target_location: "India",
    target_audience: "Gamers",
    topics: ["gaming"],
    avoid: [],
    budget_inr: 500000,
    max_creators: null,
    max_posts_per_creator: 3,
    duration_days: 28,
    platform: "YouTube",
    status: "planned",
    needs_recalculation: false,
    created_at: "2026-10-01T00:00:00Z",
  };

  const mockPlan = {
    id: 99,
    campaign_id: 99,
    version: 1,
    feasible: true,
    status_reason: "Optimal mock",
    prediction_date: "2026-10-01T00:00:00Z",
    total_budget: 500000,
    total_expenditure: 160000,
    remaining_budget: 340000,
    selected_creators: [
      {
        channel_id: "UC_MISSING",
        creator_name: "Creator With Missing V2 Fields",
        domain: "Gaming",
        subscribers: 50000,
        rate_card_band: "50K-249K",
        price_per_post: 40000,
        posts_bought: 1,
        total_cost: 40000,
        usual_views: 10000,
        expected_views: null,
        low_80_views: null,
        high_80_views: null,
        trust_score: 80,
        trust_category: "High Trust",
        anomalies: [],
        trend_boost: 1.0,
        utility_per_post: 5.0,
        selection_reason: "Missing fields check",
      },
      {
        channel_id: "UC_K3",
        creator_name: "Cold Start K3 Creator",
        domain: "Gaming",
        subscribers: 25000,
        rate_card_band: "10K-49K",
        price_per_post: 12000,
        posts_bought: 1,
        total_cost: 12000,
        usual_views: 5000,
        expected_views: 4200,
        low_80_views: 1100,
        high_80_views: 14500,
        trust_score: 75,
        trust_category: "High Trust",
        anomalies: [],
        trend_boost: 1.0,
        utility_per_post: 4.5,
        selection_reason: "Cold start k=3 check",
        model_used: "F3_compact_ridge_EB_PI",
        eligible_previous_post_count: 3,
        reliability_tier: "high_uncertainty_cold_start",
        history_disclosure: "Only 3 eligible earlier post(s) (>=7 days prior); using compact tail-free cold-start fallback (F3).",
        predicted_result: -0.174,
        low_80: -1.35,
        high_80: 0.99,
        duration_source: "unavailable",
      },
      {
        channel_id: "UC_K7",
        creator_name: "Moderate History K7 Creator",
        domain: "Gaming",
        subscribers: 80000,
        rate_card_band: "50K-249K",
        price_per_post: 40000,
        posts_bought: 1,
        total_cost: 40000,
        usual_views: 12000,
        expected_views: 13500,
        low_80_views: 4800,
        high_80_views: 36000,
        trust_score: 88,
        trust_category: "High Trust",
        anomalies: [],
        trend_boost: 1.05,
        utility_per_post: 7.2,
        selection_reason: "Cold start k=7 check",
        model_used: "F2_v2_shrunk_0p5_EB_PI",
        eligible_previous_post_count: 7,
        reliability_tier: "moderate_cold_start",
        history_disclosure: "7 eligible earlier posts (>=7 days prior, below the 10-post threshold); using shrunk v2 fallback (F2).",
        predicted_result: 0.118,
        low_80: -0.92,
        high_80: 1.11,
        duration_source: "creator_historical_median",
      },
    ],
    strongest_rejected_candidates: [],
    sample_rejected_reasons: [],
    summary_metrics: {
      selected_count: 3,
      total_posts: 3,
      total_expected_views: 17700,
      total_low_80_views: 5900,
      total_high_80_views: 50500,
      total_objective_value: 16.7,
      route_counts: { F3_compact_ridge_EB_PI: 1, F2_v2_shrunk_0p5_EB_PI: 1 },
    },
    agent_insights: {
      trend_scout: { horizon: "4 weeks", eligible_topics_count: 65, top_growing_topics: [] },
      influencer_intel: {
        target: "log((views+1)/(usual_views+1))",
        v2_router_enabled: true,
        route_counts: { F3_compact_ridge_EB_PI: 1, F2_v2_shrunk_0p5_EB_PI: 1 },
        total_expected_views: 17700,
        interval_80: [5900, 50500],
      },
      campaign_auditor: { pre_rejected_count: 0, low_trust_threshold: 35 },
    },
    explanation: "Mock plan explanation. Human approval required.",
    approval_status: "pending_approval",
    approved_at: null,
    timings: { planner_time_ms: 100, total_plan_time_ms: 120 },
    llm_usage: { provider: "mock", model: "mock-deterministic-v1", total_tokens: 0, api_cost_usd: 0 },
    created_at: "2026-10-01T00:00:00Z",
  };

  await page.route("**/api/campaigns", async (route) => {
    if (route.request().method() === "GET") {
      await route.fulfill({ json: { campaigns: [mockCampaign] } });
    } else {
      await route.continue();
    }
  });
  await page.route("**/api/campaigns/99", async (route) => {
    await route.fulfill({
      json: {
        campaign: mockCampaign,
        latest_plan: mockPlan,
        plan_versions: [{ version: 1, total_budget: 500000, total_expenditure: 160000, approval_status: "pending_approval", created_at: "2026-10-01T00:00:00Z" }],
        messages: [{ id: 1, role: "assistant", content: mockPlan.explanation }],
      },
    });
  });

  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/", { waitUntil: "networkidle" });
  await page.getByRole("button", { name: "Start Free Trial" }).first().click();
  await page.getByPlaceholder("Priya Sharma").fill("Null Safety Tester");
  await page.getByPlaceholder("you@brand.com").fill(`null_${Date.now()}@example.com`);
  await page.locator('input[type="password"]').fill("TestPassword123!");
  await page.locator("form button[type='submit']").click();

  await expect(page.getByRole("button", { name: "My Campaigns" })).toBeVisible({ timeout: 20_000 });
  await page.getByRole("button", { name: "My Campaigns" }).click();
  await expect(page.getByText("Null Safety Edge Case Campaign")).toBeVisible();
  await page.getByRole("button", { name: "View Plan" }).first().click();

  // Verify safe rendering of null/missing expected_views AND cold-start badges
  await expect(page.getByText("Creator With Missing V2 Fields")).toBeVisible();
  await expect(page.getByText("Unavailable", { exact: true }).first()).toBeVisible();
  await expect(page.getByText("Limited History", { exact: true })).toBeVisible();
  await expect(page.getByText("Moderate History", { exact: true })).toBeVisible();
  await expect(page.getByText("3 videos", { exact: true })).toBeVisible();
  await expect(page.getByText("7 videos", { exact: true })).toBeVisible();
  await expect(page.getByText("Cold-Start Fallback F3 (Compact Ridge): 1", { exact: true })).toBeVisible();
  await expect(page.getByText("Cold-Start Fallback F2 (Shrunk v2): 1", { exact: true })).toBeVisible();

  // Ensure no crash tokens appear
  const text = await page.locator("body").innerText();
  expect(text).not.toContain("NaN");
  expect(text).not.toContain("undefined");

  await page.screenshot({ path: path.join(ARTIFACT_DIR, "v2_null_safety_and_cold_start.png"), fullPage: true });
  expect(pageErrors).toEqual([]);
  const nonFavicon = consoleErrors.filter((e) => !e.includes("404 (Not Found)"));
  expect(nonFavicon).toEqual([]);
});
