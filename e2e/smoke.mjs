// End-to-end smoke test against a running stack.
//   docker run --rm --network host -v "$PWD/e2e:/e2e" -v "$SHOTS:/shots" mcr.microsoft.com/playwright:v1.49.1-noble \
//     sh -c "cd /tmp && npm i -s playwright@1.49.1 && node /e2e/smoke.mjs"
import { chromium } from "/tmp/node_modules/playwright/index.mjs";

const BASE = process.env.BASE_URL || "http://127.0.0.1:18100";
const SHOTS = process.env.SHOTS || "/shots";
const HOME = process.env.EXPECT_HOME || "https://ravicorrie.com/projects/nba-injuries";
let failures = 0;
const shown = async (loc) => { try { await loc.waitFor({ state: "visible", timeout: 3000 }); return true; } catch { return false; } };
const check = (ok, msg) => { console.log(`${ok ? "PASS" : "FAIL"}  ${msg}`); if (!ok) failures++; };

const browser = await chromium.launch();

async function open(opts, path = "/") {
  // bypassCSP only lets Playwright's own waitForFunction run; the app's CSP forbids eval.
  const ctx = await browser.newContext({ deviceScaleFactor: 2, bypassCSP: true, ...opts });
  const page = await ctx.newPage();
  const errors = [];
  page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
  page.on("pageerror", (e) => errors.push(String(e)));
  await page.goto(BASE + path, { waitUntil: "networkidle" });
  await page.waitForSelector("path.curve");
  await page.waitForSelector(".verdict");
  return { ctx, page, errors };
}

// 1. desktop, light, default view
{
  const { ctx, page, errors } = await open({ viewport: { width: 1280, height: 900 }, colorScheme: "light" });
  check(await page.locator("path.curve").count() === 4, "default view draws 4 curves");
  check(await page.locator("path.band").count() === 4, "with 4 confidence bands");
  check(await page.locator("table.stats tbody tr").count() === 4, "stats table has 4 rows");
  check(/data as of/i.test(await page.locator(".scoreline").innerText()), "shows Data as of");
  const back = page.getByRole("link", { name: "← Ravi Corrie" });
  check(await back.getAttribute("href") === HOME && (await back.getAttribute("target")) === null, "back link to portfolio, same tab");
  const credit = page.getByRole("link", { name: /Inspired by Ayush Batra's 2023 analysis/ });
  check(await credit.getAttribute("href") === "https://github.com/AyushBatra01/Survival-Analysis", "credit links the original");
  check((await page.locator("footer").innerText()).includes("official NBA injury reports"), "data source credit");
  await page.screenshot({ path: `${SHOTS}/01-desktop-light.png`, fullPage: true });
  // hover the chart -> tooltip
  await page.locator(".km svg").scrollIntoViewIfNeeded();
  const box = await page.locator(".km svg rect[tabindex]").boundingBox();
  await page.mouse.move(box.x + box.width * 0.3, box.y + box.height / 2);
  check(await shown(page.locator(".tip")), "hover shows the tooltip");
  check(/Day \d+/i.test(await page.locator(".tip-head").innerText()), "tooltip names the day");
  await page.locator(".chart-panel").screenshot({ path: `${SHOTS}/02-chart-hover.png` });
  // add a body part, change horizon and season
  await page.getByRole("button", { name: /^Knee/ }).click();
  await page.waitForFunction(() => document.querySelectorAll("path.curve").length === 5);
  check(page.url().includes("g=body%3AKnee"), "selection is kept in the URL");
  // The comparison is a separate request that can land after the new curve is drawn.
  check(await shown(page.locator(".verdict", { hasText: "not tested" }).first()), "body part vs diagnosis overlap is not tested");
  await page.getByRole("button", { name: "180 days" }).click();
  const nBefore = await page.locator("table.stats tbody tr").first().locator("td").first().innerText();
  await page.getByRole("button", { name: "2024-25" }).click();
  await page.waitForFunction((n) => document.querySelector("table.stats tbody tr td")?.textContent !== n, nBefore);
  check(true, "season filter changes the numbers");
  check(errors.length === 0, `no console errors (${errors.join(" | ")})`);
  await ctx.close();
}

// 2. Knee vs ankle sentence, keyboard reading
{
  const { ctx, page, errors } = await open({ viewport: { width: 1280, height: 900 } }, "/?g=body:Knee&g=body:Ankle");
  const text = await page.locator(".verdicts").innerText();
  check(/Knee vs Ankle: no significant difference, p = [\d.]+/.test(text), `plain-language verdict: "${text.trim()}"`);
  await page.locator(".km svg rect[tabindex]").focus();
  await page.keyboard.press("ArrowRight");
  check(await shown(page.locator(".tip")), "keyboard focus + arrows show values");
  check(errors.length === 0, "no console errors on the comparison view");
  await page.screenshot({ path: `${SHOTS}/03-knee-vs-ankle.png`, fullPage: true });
  await ctx.close();
}

// 3. dark mode
{
  const { ctx, page, errors } = await open({ viewport: { width: 1280, height: 900 }, colorScheme: "dark" },
    "/?g=sev:Tear/Rupture&g=sev:Fracture&g=sev:Strain&g=sev:Sprain&x=180");
  const bg = await page.evaluate(() => getComputedStyle(document.body).backgroundColor);
  check(bg === "rgb(19, 22, 27)", `dark background (${bg})`);
  check(errors.length === 0, "no console errors in dark mode");
  await page.screenshot({ path: `${SHOTS}/04-desktop-dark.png`, fullPage: true });
  await ctx.close();
}

// 4. phone, 400px, reduced motion
{
  const { ctx, page, errors } = await open({ viewport: { width: 400, height: 860 }, isMobile: true, hasTouch: true,
    reducedMotion: "reduce", colorScheme: "light" });
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  check(overflow <= 0, `no horizontal page scroll at 400px (overflow ${overflow}px)`);
  const svgW = await page.locator(".km svg").evaluate((el) => el.getBoundingClientRect().width);
  check(svgW <= 400 - 32 + 1, `chart fits the column (${svgW}px)`);
  const transition = await page.locator(".chart-box").evaluate((el) => getComputedStyle(el).transitionDuration);
  check(transition === "0s", `reduced motion disables transitions (${transition})`);
  await page.locator(".km svg rect[tabindex]").tap();
  check(await shown(page.locator(".tip")), "tap shows values on touch");
  check(errors.length === 0, "no console errors on phone");
  await page.screenshot({ path: `${SHOTS}/05-phone-400.png`, fullPage: true });
  const dark = await browser.newContext({ deviceScaleFactor: 2, viewport: { width: 400, height: 860 }, colorScheme: "dark", isMobile: true });
  const p2 = await dark.newPage();
  await p2.goto(BASE + "/", { waitUntil: "networkidle" });
  await p2.waitForSelector("path.curve");
  await p2.screenshot({ path: `${SHOTS}/06-phone-400-dark.png`, fullPage: false });
  await dark.close();
  await ctx.close();
}

// 5. API sanity through the same origin
{
  const ctx = await browser.newContext();
  const r = await ctx.request.get(BASE + "/api/curves?group=body:Nope");
  check(r.status() === 422, "bad group is rejected with 422");
  const h = await (await ctx.request.get(BASE + "/api/health")).json();
  check(h.data_ready === true, `health ok, data as of ${h.data_as_of}`);
  await ctx.close();
}

await browser.close();
console.log(failures ? `\n${failures} check(s) failed` : "\nall checks passed");
process.exit(failures ? 1 : 0);
