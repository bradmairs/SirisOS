// Pictures for the history of how SirisOS has looked, kept in Siris (docs/releases.md, "The picture history"):
// whole phone screens of the built app, with sample data only (fixtures.mjs, never anyone's own).
//   npm run build && npm run ui-history -- <folder to save in> [/ /health /tasks …]
//   DIST=<another build's dist> npm run ui-history -- …   an older release, for the "before" (build it from its tag)
import { spawn } from "node:child_process";
import { mkdirSync } from "node:fs";
import { resolve } from "node:path";
import { FIXTURES, PICTURE } from "./fixtures.mjs";
const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || "playwright");

const [out, ...asked] = process.argv.slice(2);
if (!out) throw new Error("Say where to save them: npm run ui-history -- <folder> [screens]");
const SCREENS = asked.length ? asked : ["/", "/health", "/tasks", "/gym"];
const PORT = 4197;
const NOW = "2026-12-29T09:10:00";  // the same morning every time, so before and after differ only in the look
const server = spawn("npx", ["vite", "preview", "--port", String(PORT), "--strictPort", "--outDir", resolve(process.env.DIST || "dist")], { stdio: "ignore", detached: true });
const quiet = { "/api/v1/attention": { items: [], counts: { open: 0, urgent: 0 } },
  "/api/v1/home/context": { phase: "morning", home: true, events: [{ title: "Site meeting", start: "2026-12-29T10:30:00", all_day: false, location: null }],
    weather_today: { high_c: 27, conditions: "partly cloudy", rain_chance_percent: 10 }, top3: [], tomorrow_top3: [], wrapped_up: false } };
try {
  for (let i = 0; ; i++) {
    try { if ((await fetch(`http://localhost:${PORT}/`)).ok) break; } catch { /* not up yet */ }
    if (i > 60) throw new Error("The built app didn't come up. Run npm run build first.");
    await new Promise((r) => setTimeout(r, 250));
  }
  mkdirSync(out, { recursive: true });
  const browser = await chromium.launch(process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH } : {});
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true, deviceScaleFactor: 2, colorScheme: "dark", reducedMotion: "reduce", locale: "en-AU" });
  await ctx.addInitScript(() => { localStorage.setItem("sirisos.token", "t"); localStorage.setItem("sirisos.user", "sample"); });
  await ctx.route("**/api/**", (route) => {
    const path = new URL(route.request().url()).pathname;
    if (/\/gym\/exercises\/[^/]+\/image$/.test(path)) return route.fulfill({ contentType: "image/jpeg", body: Buffer.from(PICTURE, "base64") });
    const json = quiet[path] ?? FIXTURES.find(([p]) => p === path)?.[1];
    return json ? route.fulfill({ json }) : route.fulfill({ status: 404, json: { detail: "Not in the sample data" } });
  });
  for (const at of SCREENS) {
    const page = await ctx.newPage();
    await page.clock.setFixedTime(new Date(NOW));
    await page.goto(`http://localhost:${PORT}${at}`);
    await page.waitForTimeout(1800);
    await page.addStyleTag({ content: ".inapp { display: none !important }" });
    const name = at === "/" ? "home" : at.replace(/^\//, "").replace(/[^a-z0-9]+/gi, "-");
    await page.screenshot({ path: `${out}/${name}.jpg`, type: "jpeg", quality: 72 });  // small: they stay in Siris's history
    console.log(`${name}.jpg`);
    await page.close();
  }
  await browser.close();
} finally {
  try { process.kill(-server.pid); } catch { /* already gone */ }
}
