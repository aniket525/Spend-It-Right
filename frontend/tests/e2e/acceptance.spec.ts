import { expect, test } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";

const ARTIFACT_DIR = path.resolve(process.cwd(), "tests/e2e/artifacts");
fs.mkdirSync(ARTIFACT_DIR, { recursive: true });

const VIEWPORTS = [
  { name: "desktop", width: 1440, height: 900 },
  { name: "tablet", width: 768, height: 1024 },
  { name: "mobile", width: 390, height: 844 },
];

test("complete campaign journey, UI details, responsive checks, approve & download", async ({ page }, testInfo) => {
  const mode = (testInfo.project.metadata as any).mode as "v1" | "v2";
  const isV2 = mode === "v2";

  const consoleErrors: string[] = [];
  const pageErrors: string[] = [];
  const failedRequests: { url: string; status: number }[] = [];
  const ignored404s: string[] = [];

  page.on("console", (msg) => {
    if (msg.type() === "error") {
      const locUrl = msg.location()?.url || "";
      consoleErrors.push(locUrl ? `${msg.text()} [${locUrl}]` : msg.text());
    }
  });
  page.on("pageerror", (err) => {
    pageErrors.push(String(err));
  });
  page.on("response", (resp) => {
    if (resp.status() >= 400) {
      if (resp.url().includes("favicon")) {
        ignored404s.push(`${resp.status()} ${resp.url()}`);
      } else {
        failedRequests.push({ url: resp.url(), status: resp.status() });
      }
    }
  });

  // 1. Load landing page at Desktop 1440x900
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/", { waitUntil: "networkidle" });
  await expect(page.getByText("SPEND IT RIGHT").first()).toBeVisible();

  // 2. Register fresh isolated user
  await page.getByRole("button", { name: "Start Free Trial" }).first().click();
  const uniqueEmail = `pw_${mode}_${Date.now()}@example.com`;
  await page.getByPlaceholder("Priya Sharma").fill(`PW ${mode.toUpperCase()} Tester`);
  await page.getByPlaceholder("VoltTech India").fill("Acceptance Lab");
  await page.getByPlaceholder("you@brand.com").fill(uniqueEmail);
  await page.locator('input[type="password"]').fill("TestPassword123!");
  await page.locator("form button[type='submit']").click();

  // 3. Dashboard loaded -> open Campaign Wizard
  await expect(page.getByRole("button", { name: "Create Campaign" })).toBeVisible({ timeout: 20_000 });
  await page.getByRole("button", { name: "Create Campaign" }).click();

  // Step 1 -> Step 5 (uses exact default Gaming Headset ₹10,00,000 brief)
  await expect(page.getByText("Step 1: Campaign Details")).toBeVisible();
  for (let i = 0; i < 4; i++) {
    await page.getByRole("button", { name: "Next" }).click();
  }
  await expect(page.getByRole("button", { name: "Generate AI Spending Plan" })).toBeVisible();

  // Intercept live generate-plan response for exact API consistency checks
  const genPromise = page.waitForResponse(
    (r) => r.url().includes("/generate-plan") && r.request().method() === "POST",
    { timeout: 90_000 }
  );
  await page.getByRole("button", { name: "Generate AI Spending Plan" }).click();
  const genResp = await genPromise;
  expect(genResp.status()).toBe(200);
  const genJson = await genResp.json();
  const selectedCreators = genJson.plan.selected_creators as any[];
  expect(selectedCreators.length).toBeGreaterThanOrEqual(4);

  // Wait for Spending Plan Dashboard to finish rendering
  await expect(page.getByText("Selected Creator Recommendations")).toBeVisible({ timeout: 30_000 });
  await expect(page.getByText("Budget Gaming Headset Launch").first()).toBeVisible();

  // 4. Verify KPI cards & budget allocation
  await expect(page.getByText("Allocated / Total Budget")).toBeVisible();
  await expect(page.getByText("Expected Performance (Not Guaranteed)")).toBeVisible();
  await expect(page.getByText("80% Prediction Range (Low–High)")).toBeVisible();
  await expect(page.getByText("Creator-Wise Budget Allocation (INR)")).toBeVisible();

  // 5. Verify V1 vs V2 badge & route-count chip match backend response
  const expectedBadge = isV2 ? "v2 Router Active" : "v1 Legacy Active";
  await expect(page.getByText(expectedBadge, { exact: true })).toBeVisible();

  const expectedChip = isV2
    ? `Influencer Intel v2 (Full History): ${selectedCreators.length}`
    : `Influencer Intel v1 (Legacy): ${selectedCreators.length}`;
  await expect(page.getByText(expectedChip, { exact: true })).toBeVisible();

  // 6. Verify Prediction Details panel, disclaimer & duration_source
  const predictionHeaders = page.getByText("Prediction Details", { exact: true });
  await expect(predictionHeaders).toHaveCount(selectedCreators.length);

  const disclaimers = page.getByText("Estimate only — actual views may differ and are not guaranteed.", { exact: true });
  await expect(disclaimers).toHaveCount(selectedCreators.length);

  // Confirm duration_source label accuracy (NOT falsely "Campaign requested"!)
  const durLabels = page.getByText("Creator historical median", { exact: true });
  await expect(durLabels).toHaveCount(selectedCreators.length);
  await expect(page.getByText("Campaign requested", { exact: true })).toHaveCount(0);

  if (isV2) {
    await expect(page.getByText("Full History", { exact: true })).toHaveCount(selectedCreators.length);
    // Verify bracketed [low_80, high_80] range appears on v2 cards
    const first = selectedCreators[0];
    const lo = Number(first.low_80).toFixed(2);
    const hi = Number(first.high_80).toFixed(2);
    await expect(page.getByText(`[${lo}, ${hi}]`).first()).toBeVisible();
    // Verify verbatim history disclosure
    await expect(page.getByText(first.history_disclosure).first()).toBeVisible();
  } else {
    // Live V1 backend sets reliability_tier = "full_history" when >=10 eligible posts exist
    await expect(page.getByText("Full History", { exact: true })).toHaveCount(selectedCreators.length);
    await expect(page.getByText("Influencer Intel v1 (Legacy)", { exact: true })).toHaveCount(selectedCreators.length);
    // V1 omits low_80 / high_80 log scores; confirm no "NaN" or "undefined" leaked into UI
    const bodyText = await page.locator("body").innerText();
    expect(bodyText).not.toContain("NaN");
    expect(bodyText).not.toContain("undefined");
  }

  // 7. Verify tooltip title attributes exist and are descriptive
  const firstTierBadge = page.getByText("Full History", { exact: true }).first();
  const tierTitle = await firstTierBadge.getAttribute("title");
  expect(tierTitle && tierTitle.length > 15).toBeTruthy();
  const firstModelEl = page.locator(`[title^="Backend model ID:"]`).first();
  expect(await firstModelEl.getAttribute("title")).toContain(isV2 ? "frozen_v2_full_history" : "influencer_intel_v1");

  // 8. Capture screenshots + overflow checks across Desktop, Tablet, Mobile
  const overflowIssues: { viewport: string; scrollWidth: number; innerWidth: number }[] = [];
  for (const vp of VIEWPORTS) {
    await page.setViewportSize({ width: vp.width, height: vp.height });
    await page.waitForTimeout(300);
    // Scroll to top for overview screenshot on desktop
    if (vp.name === "desktop") {
      await page.evaluate(() => window.scrollTo(0, 0));
      await page.waitForTimeout(150);
      await page.screenshot({ path: path.join(ARTIFACT_DIR, `${mode}_desktop_top.png`), fullPage: false });
      // Also capture full scrolled page showing Prediction Details & Agent Contributions
      await page.screenshot({ path: path.join(ARTIFACT_DIR, `${mode}_desktop_full.png`), fullPage: true });
    } else {
      await page.evaluate(() => window.scrollTo(0, 0));
      await page.waitForTimeout(150);
      await page.screenshot({ path: path.join(ARTIFACT_DIR, `${mode}_${vp.name}.png`), fullPage: true });
    }

    const metrics = await page.evaluate(() => ({
      scrollWidth: document.documentElement.scrollWidth,
      innerWidth: window.innerWidth,
    }));
    if (metrics.scrollWidth > metrics.innerWidth + 1) {
      overflowIssues.push({ viewport: vp.name, ...metrics });
    }

    if (vp.name === "desktop") {
      // Verify Creator Recommendations sidebar button is left-aligned
      const sideBtnAlign = await page.getByRole("button", { name: "Creator Recommendations" }).first().evaluate(
        (el) => window.getComputedStyle(el).textAlign
      );
      expect(sideBtnAlign).toBe("left");
    }

    if (vp.name === "mobile") {
      // Verify Trust badge stays on a single line at 390x844
      const trustHeight = await page.getByText(/^Trust \d+\/100$/).first().evaluate(
        (el) => el.getBoundingClientRect().height
      );
      expect(trustHeight, `Trust badge wrapped at mobile width: height=${trustHeight}px`).toBeLessThan(32);
    }
  }

  // Verify /favicon.ico returns HTTP 200 directly
  const favResp = await page.request.get("/favicon.ico");
  expect(favResp.status(), "/favicon.ico must return HTTP 200").toBe(200);

  // 9. Return to desktop & test Approve Plan + Download Report
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.getByRole("button", { name: "Approve Plan" }).click();
  await expect(page.getByText("Human Approved", { exact: true })).toBeVisible({ timeout: 15_000 });

  const downloadPromise = page.waitForEvent("download", { timeout: 15_000 });
  await page.getByRole("button", { name: "Download Report" }).click();
  const dl = await downloadPromise;
  expect(dl.suggestedFilename()).toMatch(/spend-it-right-campaign-\d+-v1\.md/);

  // Attach diagnostic telemetry to test report
  await testInfo.attach("diagnostics", {
    body: JSON.stringify(
      {
        mode,
        selectedCount: selectedCreators.length,
        totalExpenditure: genJson.plan.total_expenditure,
        totalExpectedViews: genJson.plan.summary_metrics.total_expected_views,
        routeCounts: genJson.plan.agent_insights.influencer_intel.route_counts,
        overflowIssues,
        consoleErrors,
        ignored404s,
        pageErrors,
        failedRequests,
        downloadedFile: dl.suggestedFilename(),
      },
      null,
      2
    ),
    contentType: "application/json",
  });

  // Strict zero-error assertions (including zero favicon 404s!)
  expect(pageErrors, `Page errors: ${pageErrors.join("; ")}`).toEqual([]);
  expect(consoleErrors, `Console errors: ${consoleErrors.join("; ")}`).toEqual([]);
  expect(failedRequests, `Failed HTTP requests: ${JSON.stringify(failedRequests)}`).toEqual([]);
  expect(overflowIssues, `Horizontal overflow detected: ${JSON.stringify(overflowIssues)}`).toEqual([]);
});
