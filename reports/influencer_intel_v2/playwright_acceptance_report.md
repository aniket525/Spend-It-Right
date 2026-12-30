# Playwright Visual & Functional Acceptance Report — Spend It Right

**Date:** 2026-12-29  
**Browser:** Installed Google Chrome (`channel: "chrome"`, headless via `@playwright/test ^1.66.1`, Node `v24.15.0`)  
**Configurations tested:**
- **V1 (`v1-off`):** Frontend `http://127.0.0.1:15173` → Backend `127.0.0.1:18201` (`INFLUENCER_INTEL_V2_ENABLED=false`, isolated SQLite `pw_v1.db`, `LLM_PROVIDER=mock`)
- **V2 (`v2-on`):** Frontend `http://127.0.0.1:15174` → Backend `127.0.0.1:18202` (`INFLUENCER_INTEL_V2_ENABLED=true`, isolated SQLite `pw_v2.db`, `LLM_PROVIDER=mock`)

**Safety verification:** Production `dependencies` untouched (`@playwright/test` added strictly to `devDependencies`), frozen v2 SHA-256 unchanged (`7bb86f3bc146dd4e9c7438b2635ed387c8d3f4484004461b00dc0e798dc29625`), default `INFLUENCER_INTEL_V2_ENABLED == False`, no backend/model/agent/UI redesign edits made. All 4 temporary servers stopped cleanly after testing.

## 1. Final Acceptance Verdict
**`ACCEPTED (WITH MINOR NON-BLOCKING POLISH ITEMS)`**

All **3 active Playwright specs passed** (`3 passed, 1 skipped, 0 failed` in `23.3s`), zero application JS/page errors occurred, zero API HTTP failures occurred, zero horizontal overflow occurred across all 3 viewports (`1440×900`, `768×1024`, `390×844`), and every captured screenshot was visually inspected.

## 2. Installation & Test Files Created
- Installed: `npm --prefix frontend install --save-dev @playwright/test` (`^1.66.1`, `3 packages added, 0 vulnerabilities`, reused existing `C:\Program Files (x86)\Google\Chrome\Application\chrome.exe` — zero extra browser download).
- Added script `"test:e2e": "playwright test"` in [`frontend/package.json`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/frontend/package.json).
- Created:
  - [`frontend/playwright.config.ts`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/frontend/playwright.config.ts)
  - [`frontend/tests/e2e/acceptance.spec.ts`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/frontend/tests/e2e/acceptance.spec.ts)
  - [`frontend/tests/e2e/null-safety.spec.ts`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/frontend/tests/e2e/null-safety.spec.ts)

## 3. Automated Test Results

| Project | Test Spec | Duration | Result | Key Verified Metrics |
|---|---|---:|---|---|
| `v1-off` | `acceptance.spec.ts` | `9.6s` | **PASS** | `selected=8`, `spent=₹9,84,000`, `expected_views=26,618,225.2`, `routeCounts={"influencer_intel_v1": 8}`, badge `"v1 Legacy Active"`, `"Creator historical median"` (0 `"Campaign requested"`), `Approve Plan` → `"Human Approved"`, downloaded `spend-it-right-campaign-3-v1.md`. |
| `v1-off` | `null-safety.spec.ts` | — | **SKIPPED** | Intentionally runs once on `v2-on` project. |
| `v2-on` | `acceptance.spec.ts` | `9.4s` | **PASS** | `selected=8`, `spent=₹9,84,000`, `expected_views=23,030,527.64`, `routeCounts={"frozen_v2_full_history": 8}`, badge `"v2 Router Active"`, all 8 `Full History` pills, bracketed `[low_80, high_80]`, verbatim `history_disclosure`, tooltips (`title`), disclaimer, `"Creator historical median"` (0 `"Campaign requested"`), `Approve Plan` → `"Human Approved"`, downloaded `spend-it-right-campaign-3-v1.md`. |
| `v2-on` | `null-safety.spec.ts` | `2.0s` | **PASS** | Missing V2 fields render `"Unavailable"` cleanly (panel omitted, zero `NaN`/`undefined`); `k=3` renders rose `Limited History` + `F3` + `3 videos` (amber) + `Duration source: Unavailable`; `k=7` renders amber `Moderate History` + `F2` + `7 videos` (amber) + `[low_80, high_80]`; route-count chips match `F3: 1`, `F2: 1`. |

## 4. Browser Console, Network & Overflow Diagnostics

| Metric | V1 (`15173`) | V2 (`15174`) |
|---|---|---|
| JavaScript `pageerror` | `[]` (**0**) | `[]` (**0**) |
| Failed API requests (`HTTP >= 400`) | `[]` (**0**) | `[]` (**0**) |
| Horizontal overflow (`1440×900`, `768×1024`, `390×844`) | `[]` (**0**) | `[]` (**0**) |
| Non-favicon console errors | `[]` (**0**) | `[]` (**0**) |
| Minor asset 404 (documented) | `/favicon.ico` (`404`) | `/favicon.ico` (`404`) |

## 5. Screenshots Captured & Visually Inspected
All stored under `frontend/tests/e2e/artifacts/`:
- `v1_desktop_top.png`, [`v1_desktop_full.png`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/frontend/tests/e2e/artifacts/v1_desktop_full.png), `v1_tablet.png`, `v1_mobile.png`
- [`v2_desktop_top.png`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/frontend/tests/e2e/artifacts/v2_desktop_top.png), [`v2_desktop_full.png`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/frontend/tests/e2e/artifacts/v2_desktop_full.png), [`v2_tablet.png`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/frontend/tests/e2e/artifacts/v2_tablet.png), [`v2_mobile.png`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/frontend/tests/e2e/artifacts/v2_mobile.png)
- [`v2_null_safety_and_cold_start.png`](file:///c:/Users/Nitro%20V/.gemini/antigravity/scratch/spend-it-right/frontend/tests/e2e/artifacts/v2_null_safety_and_cold_start.png)

*(Visual comparison confirms V2 visibly narrows the aggregate 80% view range from `89,29,928 – 15,03,94,119` down to `83,00,233 – 6,52,51,720` — a 2.3× tighter upper bound!)*

## 6. Minor Non-Blocking Visual & Asset Issues Documented (Not Fixed Unasked)
1. **Missing `/favicon.ico` (404 console notice):** Both `15173` and `15174` log one `404` for `/favicon.ico`. Adding a tiny `frontend/public/favicon.svg` + `<link rel="icon">` removes it cleanly.
2. **Tablet (`768×1024`) metric-grid crowding (pre-existing):** Inside the 2-column creator grid at `768px`, the inner `sm:grid-cols-4` metrics row squeezes `"Total Alloc"`, `"Posts × Bench"`, `"Est. Commercial"`, and `"Trend Boost"` tightly (no horizontal page overflow). Changing `sm:grid-cols-4` → `xl:grid-cols-4` would give comfortable breathing room.
3. **Desktop sidebar label alignment (pre-existing):** `"Creator Recommendations"` wraps onto 2 centered lines in the left sidebar (`DashboardShell.tsx`); adding `text-left` aligns it cleanly with other nav items.
4. **Mobile (`390×844`) Trust badge wrap (pre-existing):** `"Trust 97/100"` wraps onto 2 lines; adding `shrink-0 whitespace-nowrap` keeps it on one crisp pill.
5. **V1 reliability badge wording note:** Because the live V1 backend emits `reliability_tier = "full_history"` for creators with `>=10` posts, V1 cards display `"Full History"` alongside `"Model: Influencer Intel v1 (Legacy)"` — factually accurate regarding post count, while the card model line and section badge (`"v1 Legacy Active"`) clearly distinguish V1 from V2.

## 7. Remaining Project-Wide Limitations (Unchanged)
- Keep `INFLUENCER_INTEL_V2_ENABLED=false` as default until any desired polish items above and the remaining statistical/evaluation items are signed off (`final_test` 95% creator-cluster bootstrap CIs include zero; Gemini 200-post LLM baseline remains at `23 / 200` due to Free Tier daily quota `HTTP 429`).
- Note: Minor `~13k` difference in `total_expected_views` (`26,618,225` vs earlier `26,631,590` and `23,030,528` vs `23,047,571`) reflects `CampaignWizard`'s default `objective: "Brand Awareness"` vs the earlier API script's `"Brand awareness and product launch reach"` description text.
