import { createRequire } from "module";
import http from "http";
import fs from "fs";
import path from "path";

const require = createRequire(path.resolve("frontend/package.json"));
const { chromium } = require("@playwright/test");

const distDir = path.resolve("frontend/dist");
const MIME = {
  ".html": "text/html",
  ".js": "application/javascript",
  ".css": "text/css",
  ".svg": "image/svg+xml",
  ".png": "image/png",
  ".ico": "image/x-icon",
  ".json": "application/json",
};

const server = http.createServer((req, res) => {
  const urlPath = (req.url || "/").split("?")[0];
  let filePath = path.join(distDir, urlPath === "/" ? "index.html" : urlPath);
  if (!fs.existsSync(filePath) || fs.statSync(filePath).isDirectory()) {
    filePath = path.join(distDir, "index.html");
  }
  const ext = path.extname(filePath);
  res.writeHead(200, { "Content-Type": MIME[ext] || "application/octet-stream" });
  fs.createReadStream(filePath).pipe(res);
});

const mockUser = {
  id: 1,
  name: "Verifier User",
  email: "verifier@example.com",
  role: "evaluator",
  subscription: {
    plan: "pro",
    status: "active",
    ai_ops_limit: 50,
    ai_ops_used: 3,
    ai_ops_remaining: 47,
  },
};

const mockCampaign = {
  id: 6,
  campaign_name: "NOVA X Electric Mobility Launch 2027",
  brand_description: "Electric scooter launch",
  objective: "reach",
  domain: "Technology",
  description: "EV launch",
  target_age_group: "18-35",
  target_location: "India",
  target_audience: "Commuters",
  topics: ["electric vehicles", "electric scooters"],
  avoid: [],
  budget_inr: 1000000,
  max_creators: 20,
  max_posts_per_creator: 3,
  duration_days: 30,
  platform: "YouTube",
  status: "planned",
  created_at: "2026-12-30T10:00:00Z",
};

const mockPlan = {
  id: 99,
  campaign_id: 6,
  version: 5,
  feasible: false,
  status_reason: "Only 1 strict EV candidate available.",
  prediction_date: "2026-10-01",
  total_budget: 1000000,
  total_expenditure: 150000,
  remaining_budget: 850000,
  selected_creators: [
    {
      channel_id: "UC_STRICT_EV",
      creator_name: "EV Charge Lab",
      domain: "Technology",
      subscribers: 250000,
      rate_card_band: "Mid",
      price_per_post: 75000,
      posts_bought: 2,
      total_cost: 150000,
      usual_views: 100000,
      expected_views: 120000,
      low_80_views: 80000,
      high_80_views: 170000,
      trust_score: 88,
      trust_category: "HIGH_TRUST",
      anomalies: ["None"],
      trend_boost: 1.12,
      utility_per_post: 1.5,
      selection_reason: "Dedicated EV reviewer",
      niche_evidence: {
        matched: true,
        niche_tier: "dedicated_ev",
        primary_domain: "Technology",
        videos_checked: 10,
        relevant_video_count: 8,
        score: 0.94,
        relevant_video_titles: [
          "NOVA X vs Ather 450X Range Test",
          "Fast Charging Infrastructure in 2027",
        ],
        classification_reason: "Verified [dedicated_ev] via 8/10 recent videos matching explicit EV signals.",
      },
    },
    {
      channel_id: "UC_BROAD_TECH",
      creator_name: "Daily Tech Bytes",
      domain: "Technology",
      subscribers: 500000,
      rate_card_band: "Macro",
      price_per_post: 100000,
      posts_bought: 1,
      total_cost: 100000,
      usual_views: 200000,
      expected_views: 210000,
      low_80_views: 140000,
      high_80_views: 290000,
      trust_score: 82,
      trust_category: "HIGH_TRUST",
      anomalies: ["None"],
      trend_boost: 1.0,
      utility_per_post: 1.2,
      selection_reason: "General technology creator with occasional EV coverage.",
      niche_evidence: {
        matched: true,
        niche_tier: "tech_with_ev_coverage",
        primary_domain: "Technology",
        videos_checked: 10,
        relevant_video_count: 2,
        score: 0.202,
        relevant_video_titles: ["My First EV Scooter Commute"],
        classification_reason: "Broad Technology creator with 2/10 EV videos.",
      },
    },
  ],
  strongest_rejected_candidates: [
    {
      channel_id: "UC_SECONDARY",
      creator_name: "Stock Market INDIA",
      domain: "Finance",
      subscribers: 300000,
      rate_card_band: "Mid",
      price_per_post: 60000,
      posts_bought: 0,
      total_cost: 0,
      usual_views: 90000,
      expected_views: 90000,
      low_80_views: 60000,
      high_80_views: 120000,
      trust_score: 79,
      trust_category: "MODERATE_TRUST",
      anomalies: ["None"],
      trend_boost: 1.0,
      utility_per_post: 0.8,
      selection_reason: "Excluded from primary launch.",
      niche_evidence: {
        matched: false,
        niche_tier: "secondary_finance_news_policy",
        primary_domain: "Finance",
        videos_checked: 10,
        relevant_video_count: 3,
        score: 0.0,
        relevant_video_titles: ["EV Auto Stocks Rally 2027"],
        classification_reason: "Excluded from primary product launch: 'Finance' / finance-news-policy channel (secondary PR/policy fit only).",
      },
    },
  ],
  sample_rejected_reasons: [
    {
      channel_id: "UC_GAMING",
      creator_name: "Techno Gamerz",
      domain: "Gaming",
      reason: "Excluded: primary domain 'Gaming' is unrelated to EV/automotive product launches.",
    },
  ],
  summary_metrics: {
    selected_count: 2,
    total_posts: 3,
    total_expected_views: 330000,
    total_low_80_views: 220000,
    total_high_80_views: 460000,
    total_objective_value: 2.7,
  },
  agent_insights: {
    trend_scout: { horizon: "4w", eligible_topics_count: 21, top_growing_topics: [] },
    influencer_intel: { target: "next-28d views", total_expected_views: 330000, interval_80: [220000, 460000], v2_router_enabled: false },
    campaign_auditor: {
      pre_rejected_count: 48,
      recency_rejected_count: 10,
      history_rejected_count: 5,
      topic_rejected_count: 30,
      auditor_rejected_count: 3,
      final_eligible_count: 2,
      low_trust_threshold: 55,
    },
    disagreements_and_resolutions: ["Strict EV niche gate applied prior to MILP optimization."],
  },
  explanation: "Mock plan explanation for UI verification.",
  approval_status: "pending",
  approved_at: null,
  timings: { planner_time_ms: 120, total_plan_time_ms: 180 },
  llm_usage: { provider: "mock", model: "mock", total_tokens: 0, api_cost_usd: 0 },
  created_at: "2026-12-31T10:00:00Z",
};

const results = [];
const assert = (cond, name, detail = "") => {
  if (cond) {
    results.push(`[PASS] ${name}${detail ? ` :: ${detail}` : ""}`);
  } else {
    results.push(`[FAIL] ${name}${detail ? ` :: ${detail}` : ""}`);
  }
};

await new Promise((resolve) => server.listen(15199, "127.0.0.1", resolve));

const browser = await chromium.launch({ channel: "chrome", headless: true });
try {
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await context.newPage();

  // Mock auth + dashboard API calls so no backend/DB is modified
  await page.route("**/api/**", async (route) => {
    const url = route.request().url();
    if (url.includes("/api/auth/me")) {
      return route.fulfill({ json: mockUser });
    }
    if (url.includes("/api/dashboard")) {
      return route.fulfill({
        json: {
          dataset_overview: { total_creators: 300, total_videos: 12000, llm_default_provider: "gemini", gemini_model: "gemini-3-flash-preview" },
          campaigns_count: 1,
          subscription: mockUser.subscription,
          recent_usage: [],
        },
      });
    }
    if (url.match(/\/api\/campaigns\/\d+$/)) {
      return route.fulfill({ json: { campaign: mockCampaign, latest_plan: mockPlan, plan_versions: [mockPlan], messages: [] } });
    }
    if (url.includes("/api/campaigns")) {
      return route.fulfill({ json: { campaigns: [mockCampaign] } });
    }
    if (url.includes("/api/subscriptions/plans")) {
      return route.fulfill({ json: { plans: [] } });
    }
    if (url.includes("/api/subscriptions")) {
      return route.fulfill({ json: { subscription: mockUser.subscription } });
    }
    if (url.includes("/api/discovery/creators")) {
      return route.fulfill({ json: { creators: [], total: 0, page: 1, page_size: 20, total_pages: 1, domain_counts: {} } });
    }
    if (url.includes("/api/creators")) {
      return route.fulfill({ json: { creators: [], total: 0, total_pages: 1, domain_coverage_note: null } });
    }
    return route.fulfill({ json: {} });
  });

  await page.addInitScript(() => {
    window.localStorage.setItem("sir_token", "mock-token-ui-check");
    window.localStorage.removeItem("sir_sidebar_width");
  });

  await page.goto("http://127.0.0.1:15199/", { waitUntil: "networkidle" });

  // Wait for dashboard Overview
  await page.waitForSelector('text=Welcome, Verifier User');
  const aside = page.locator("aside");
  const separator = page.locator('[role="separator"][aria-label="Resize sidebar"]');

  // 1. Default sidebar width = 256px
  const defaultBox = await aside.boundingBox();
  assert(Math.round(defaultBox.width) === 256, "sidebar_default_width_256", `got ${defaultBox.width}`);

  // 2. Cursor is col-resize
  const cursorVal = await separator.evaluate((el) => getComputedStyle(el).cursor);
  assert(cursorVal === "col-resize", "separator_cursor_col_resize", `got ${cursorVal}`);

  // 3. Drag right beyond max (should clamp to 380px)
  const sepBox1 = await separator.boundingBox();
  await page.mouse.move(sepBox1.x + 2, sepBox1.y + 200);
  await page.mouse.down();
  await page.mouse.move(sepBox1.x + 250, sepBox1.y + 200, { steps: 5 });
  await page.mouse.up();
  const maxBox = await aside.boundingBox();
  assert(Math.round(maxBox.width) === 380, "sidebar_drag_max_clamp_380", `got ${maxBox.width}`);

  // 4. Drag left beyond min (should clamp to 180px)
  const sepBox2 = await separator.boundingBox();
  await page.mouse.move(sepBox2.x + 2, sepBox2.y + 200);
  await page.mouse.down();
  await page.mouse.move(sepBox2.x - 300, sepBox2.y + 200, { steps: 5 });
  await page.mouse.up();
  const minBox = await aside.boundingBox();
  assert(Math.round(minBox.width) === 180, "sidebar_drag_min_clamp_180", `got ${minBox.width}`);

  // 5. Keyboard resize (ArrowRight x2 -> 212)
  await separator.focus();
  await page.keyboard.press("ArrowRight");
  await page.keyboard.press("ArrowRight");
  const kbVal = await separator.getAttribute("aria-valuenow");
  assert(kbVal === "212", "sidebar_keyboard_arrow_right_212", `got ${kbVal}`);

  // 6. Refresh persistence (remove addInitScript clear by checking localStorage directly + new page)
  const stored = await page.evaluate(() => window.localStorage.getItem("sir_sidebar_width"));
  assert(stored === "212", "sidebar_localstorage_saved_212", `got ${stored}`);

  const page2 = await context.newPage();
  await page2.route("**/api/**", async (route) => {
    const url = route.request().url();
    if (url.includes("/api/auth/me")) return route.fulfill({ json: mockUser });
    if (url.includes("/api/dashboard")) {
      return route.fulfill({
        json: {
          dataset_overview: { total_creators: 300, total_videos: 12000, llm_default_provider: "gemini", gemini_model: "gemini-3-flash-preview" },
          campaigns_count: 1,
          subscription: mockUser.subscription,
          recent_usage: [],
        },
      });
    }
    if (url.match(/\/api\/campaigns\/\d+$/)) {
      return route.fulfill({ json: { campaign: mockCampaign, latest_plan: mockPlan, plan_versions: [mockPlan], messages: [] } });
    }
    if (url.includes("/api/campaigns")) return route.fulfill({ json: { campaigns: [mockCampaign] } });
    if (url.includes("/api/subscriptions/plans")) return route.fulfill({ json: { plans: [] } });
    if (url.includes("/api/subscriptions")) return route.fulfill({ json: { subscription: mockUser.subscription } });
    return route.fulfill({ json: {} });
  });
  await page2.goto("http://127.0.0.1:15199/", { waitUntil: "networkidle" });
  await page2.waitForSelector('text=Welcome, Verifier User');
  const persistedBox = await page2.locator("aside").boundingBox();
  assert(Math.round(persistedBox.width) === 212, "sidebar_width_persists_after_reload", `got ${persistedBox.width}`);
  await page2.close();

  // 7. Logo navigation from multiple pages
  const navLabels = [
    "Create Campaign",
    "My Campaigns",
    "Creator Discovery",
    "Creator Recommendations",
    "AI Insights",
    "Reports",
    "Settings",
  ];
  let allNavOk = true;
  const navFails = [];
  for (const label of navLabels) {
    await page.locator(`aside nav button:has-text("${label}")`).click();
    await page.waitForTimeout(100);
    await page.locator('aside button[aria-label="Go to Spend It Right Overview"]').click();
    const overviewVisible = await page.locator("text=Welcome, Verifier User").isVisible();
    if (!overviewVisible) {
      allNavOk = false;
      navFails.push(label);
    }
  }
  assert(allNavOk, "logo_navigates_to_overview_from_all_sections", navFails.join(","));

  // Clicking logo while already on Overview keeps user there
  await page.locator('aside button[aria-label="Go to Spend It Right Overview"]').click();
  assert(await page.locator("text=Welcome, Verifier User").isVisible(), "logo_stays_on_overview");

  // 8. Open Campaign Plan and verify all 4 relevance badges & evidence fields
  await page.locator('button:has-text("Open Plan")').click();
  await page.waitForSelector("text=Strict Creator Relevance Evidence (Plan v5)");

  const bodyText = await page.locator("body").innerText();
  assert(bodyText.includes("Strict Niche Match"), "badge_strict_niche_match");
  assert(bodyText.includes("Broad Domain Match"), "badge_broad_domain_match");
  assert(bodyText.includes("Secondary Match"), "badge_secondary_match");
  assert(bodyText.includes("Rejected"), "badge_rejected");
  assert(bodyText.includes("Dedicated EV"), "evidence_niche_tier_dedicated_ev");
  assert(bodyText.includes("0.940"), "evidence_relevance_score");
  assert(bodyText.includes("8/10"), "evidence_relevant_video_count");
  assert(bodyText.includes("NOVA X vs Ather 450X Range Test"), "evidence_supporting_video_title");
  assert(bodyText.includes("Excluded: primary domain 'Gaming'"), "evidence_rejection_reason_missing_niche_graceful");
  assert(bodyText.includes("Verified eligible in v5: 2"), "single_version_authoritative_eligible_count");

  console.log(results.join("\n"));
  const failed = results.filter((r) => r.startsWith("[FAIL]")).length;
  console.log(`\nSUMMARY: ${results.length - failed}/${results.length} UI verification checks passed.`);
  if (failed > 0) process.exitCode = 1;
} finally {
  await browser.close();
  server.close();
}
