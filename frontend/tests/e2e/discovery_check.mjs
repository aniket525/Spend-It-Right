import { chromium } from "@playwright/test";

const BASE_URL = "http://127.0.0.1:15175";
const OUT_ALL = "tests/e2e/artifacts/discovery-all.png";
const OUT_UNSEEN = "tests/e2e/artifacts/discovery-unseen.png";

(async () => {
  const browser = await chromium.launch({ channel: "chrome", headless: true });
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  const consoleErrors = [];
  const failedRequests = [];

  page.on("console", (msg) => {
    if (msg.type() === "error") consoleErrors.push(msg.text());
  });
  page.on("response", (res) => {
    if (res.status() >= 400 && !res.url().includes("favicon")) {
      failedRequests.push(`${res.status()} ${res.url()}`);
    }
  });

  await page.goto(BASE_URL, { waitUntil: "networkidle" });
  const demoBtn = page.getByRole("button", { name: /demo|evaluator/i }).first();
  if (await demoBtn.isVisible().catch(() => false)) {
    await demoBtn.click();
    await page.waitForTimeout(1500);
  }

  await page.getByRole("button", { name: "Creator Discovery" }).click();
  await page.waitForTimeout(500);

  // Trigger live discovery
  await page.getByRole("button", { name: /Discover More Creators/i }).click();
  await page.getByText("Existing Discovered").waitFor({ timeout: 45_000 });
  await page.waitForTimeout(800);

  await page.screenshot({ path: OUT_ALL, fullPage: true });
  const kpiText = await page.locator("div.grid.gap-3.sm\\:grid-cols-2.lg\\:grid-cols-5").innerText();
  console.log("KPI_CARDS:\n" + kpiText.replace(/\n+/g, " | "));

  // Toggle "Show Existing" OFF to inspect unseen-only cards
  await page.getByLabel("Show Existing").uncheck();
  await page.waitForTimeout(500);
  await page.screenshot({ path: OUT_UNSEEN, fullPage: true });

  const unseenBadges = await page.getByText("unseen", { exact: true }).count();
  console.log("UNSEEN_BADGES_VISIBLE:", unseenBadges);
  console.log("CONSOLE_ERRORS:", JSON.stringify(consoleErrors));
  console.log("FAILED_REQUESTS:", JSON.stringify(failedRequests));

  await browser.close();
})();
