# Playwright Browser Automation Setup Assessment — Spend It Right

**Date:** 2026-12-29  
**Mode:** Strictly read-only inspection (no packages installed, no code/config/model edits, default feature flag unchanged at `INFLUENCER_INTEL_V2_ENABLED=false`).

## 1. Environment Inspection Findings

| Component | Status / Version | Path / Notes |
|---|---|---|
| Node.js | `v24.15.0` | Ready for modern `@playwright/test` |
| npm | `11.14.1` | Ready |
| Python | `3.13.3` | Existing backend/pytest stack |
| `frontend/package.json` | React `18.3.1`, Vite `6.0.5`, TS `5.6.3` | Only `dev`, `build`, `preview` scripts; **no** test framework installed |
| `frontend/node_modules/@playwright/test` | **Not installed** (`False`) | — |
| `frontend/node_modules/playwright` | **Not installed** (`False`) | — |
| Python `playwright` / `selenium` | **Not installed** (`False` / `False`) | — |
| Google Chrome | **Installed** | `C:\Program Files (x86)\Google\Chrome\Application\chrome.exe` |
| Microsoft Edge | **Installed** | `C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe` |
| Playwright managed browsers (`%LOCALAPPDATA%\ms-playwright`) | **Not installed** (`False`) | Not required if using `channel: "chrome"` / `"msedge"`, recommended for pinned Chromium reproducibility |
| Existing app startup scripts | `frontend/vite.config.ts` (`VITE_API_PROXY`), `backend.main:app` (`uvicorn`), `docker-compose.yml` | No Playwright config exists yet |

## 2. Recommended Installation Method

**Recommendation:** Install **`@playwright/test`** as a **`devDependency`** inside `frontend/` (kept isolated from production runtime dependencies and `dist/`).

### Why `@playwright/test` in `frontend/` vs. Python `playwright`
- **Zero production bundle impact:** `devDependencies` are never bundled into `frontend/dist/`.
- **Stack alignment:** Frontend is already TypeScript + Vite (`frontend/package.json`), giving native TS typing for API payload mocks and response assertions.
- **Built-in QA tooling:** Native HTML report, screenshot capture, trace viewer on failure, viewport presets, `page.on("console")`, `page.on("pageerror")`, and `page.on("response")` checks.
- **Browser reuse option:** Existing Chrome/Edge binaries can run immediately via `channel: "chrome"` or `channel: "msedge"` without downloading a ~150 MB Chromium archive; installing Playwright's pinned Chromium later ensures CI consistency.
- **Zero Python `requirements.txt` impact:** Backend ML environment stays untouched.

### Required Commands (Not Executed Yet — Awaiting Approval)
```powershell
# 1. Install @playwright/test as a devDependency only (does NOT touch dependencies/dist)
npm --prefix frontend install --save-dev @playwright/test

# 2. Option A — Install pinned headless Chromium (recommended for reproducibility)
npx --prefix frontend playwright install chromium

# Option B — Zero extra browser download: set channel: "chrome" or "msedge" in playwright.config.ts

# 3. Run acceptance tests (once specs are added)
npm --prefix frontend run test:e2e
```

*(Alternative if Python-only tooling is preferred: `pip install pytest-playwright` + `playwright install chromium`, placing tests under `tests/e2e_browser/`. Not recommended as primary because UI tests belong beside `frontend/`.)*

## 3. Dependency & Safety Impact
- `frontend/package.json`: Adds 1 `devDependency` (`@playwright/test`) + 1 script (`"test:e2e": "playwright test"`). Zero changes to `dependencies`.
- `frontend/package-lock.json`: Updated strictly with Playwright test packages.
- `frontend/dist/`: **Unchanged** (zero bytes added to production bundle).
- Backend code, `requirements.txt`, frozen v1/v2 model artifacts, `.env`, Trend Scout, Campaign Auditor, and default `INFLUENCER_INTEL_V2_ENABLED=false`: **100% untouched**.
- Test databases: Use isolated temporary SQLite DBs (`accept_off.db`, `accept_on.db`) + `LLM_PROVIDER=mock` + `GEMINI_API_KEY=""` so zero user data or Gemini API quota is touched.
- Note for Windows/sandbox runs: `npm install` and browser launch to loopback servers must run outside the sandbox if network or Chromium IPC is blocked.

## 4. Proposed Test Structure
```text
frontend/
  playwright.config.ts          # Two projects: v1 (15173) & v2 (15174), screenshots & trace on fail
  tests/e2e/
    acceptance.spec.ts          # Full journey + UI assertions across both configs
    null-safety.spec.ts         # Mocked API route interception for missing/null/NaN & k<10 tiers
    artifacts/                  # Gitignored screenshots (desktop/tablet/mobile for v1 & v2)
```

## 5. Planned Coverage Matrix

| Config / Viewport | Ports | Checks Covered |
|---|---|---|
| **V1 (`INFLUENCER_INTEL_V2_ENABLED=false`)** | Frontend `127.0.0.1:15173` → Backend `127.0.0.1:18201` | Dashboard loads; register/login; create Gaming Headset campaign (`₹10,00,000`, `gaming, technology, review`, avoid `gambling`, `3` posts, `28` days); generate plan; verify KPIs & budget chart; verify `v1 Legacy Active` badge & `Influencer Intel v1 (Legacy): 8` chip; verify `low_80`/`high_80` bracketed scores safely omitted; approve plan (`Human Approved`); trigger `Download Report`; assert 0 console errors & 0 failed HTTP (`>=400`) requests. |
| **V2 (`INFLUENCER_INTEL_V2_ENABLED=true`)** | Frontend `127.0.0.1:15174` → Backend `127.0.0.1:18202` | Same full journey; verify `v2 Router Active` badge & `Influencer Intel v2 (Full History): 8` chip; verify all 8 selected creator cards render `Full History` badge, `Influencer Intel v2 (Full History)`, eligible video count, `Creator historical median` (NOT `Campaign requested`), relative log score with `[low_80, high_80]`, verbatim `history_disclosure`, and disclaimer `"Estimate only — actual views may differ and are not guaranteed."`; hover/inspect `title` tooltips; approve plan; trigger `Download Report`; assert 0 console/network errors. |
| **Mocked edge-case spec (`null-safety.spec.ts`)** | `page.route('/api/campaigns/*/generate-plan')` | Missing/null/non-finite `expected_views`, `low_80`, `high_80`, `duration_source="unavailable"`, and cold-start tiers (`k=0`, `k=3` amber warning, `k=7` moderate cold start) render safely without crashes or fabricated numbers. |
| **Desktop** | `1440 × 900` | Full screenshots of creator cards + Agent Contributions for V1 & V2; check text overflow, clipped labels, overlapping badges, and card spacing. |
| **Tablet** | `768 × 1024` | Screenshot + assert `document.documentElement.scrollWidth <= window.innerWidth` (no horizontal overflow). |
| **Mobile** | `390 × 844` | Screenshot + assert single-column card stacking and no horizontal overflow or cut-off buttons/badges. |

## 6. Next Step (Awaiting Approval)
Stop here as requested. Once approved, we will install `@playwright/test`, add `playwright.config.ts` and the two spec files (without touching any app logic, backend code, or models), run both `15173` (V1) and `15174` (V2) configurations, inspect every captured screenshot, and update `frontend_acceptance_report.md` with real browser evidence.
