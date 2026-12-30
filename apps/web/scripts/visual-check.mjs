// Visual checks (6.0): open the main screens of the built app at phone and
// desktop widths, with the API answered from fixtures, and fail when a page
// scrolls sideways, a widget pokes out of the screen or anything out of its card (12.52), a picture or canvas is
// drawn out of shape (12.59.1), the dock isn't at the
// bottom, or a screen throws. Screenshots land in visual-check/ (CI keeps
// them as an artifact). Run after `npm run build`: `npm run visual`.
import { spawn } from "node:child_process";
import { mkdirSync, readFileSync } from "node:fs";
import { FIXTURES, PICTURE } from "./fixtures.mjs";
// PLAYWRIGHT_MODULE points at an installed copy (e.g. a global one) when it isn't in node_modules.
const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || "playwright");

const PORT = 4199;
const OUT = "visual-check";
const SCREENS = ["/", "/brief", "/health", "/health?view=mind", "/health?view=habits", "/inbox", "/tasks", "/career", "/fitness", "/shoes", "/fitness?view=activity", "/gym", "/gym?view=routines", "/gym?view=history", "/gym?view=progress", "/gym?view=settings", "/gym/workout", "/gym/workout#one", "/status", "/assistant", "/wrapup", "/year", "/work", "/register", "/register?entry=d1", "/work?wrapup=1", "/budget", "/meals", "/travel", "/things", "/life", "/life/photo-receipts", "/homelab", "/week", "/plants", "/ask", "/done-for-you", "/site-visit", "/gifts", "/places", "/security", "/sections",
  "/act", "/wall", "/brain", "/capture", "/talk", "/car", "/changes", "/costs", "/cron", "/engineering", "/handbook", "/house", "/jobs", "/links", "/projects", "/projects/Kitchen", "/review", "/speed", "/tax", "/tax/car",
  "/terminal", "/timeline", "/trails", "/training", "/year/review"];
// 7.5: an iPad too (the Work page is meant to stay open on one at work).
const SIZES = [{ name: "phone", width: 390, height: 844, mobile: true }, { name: "tablet", width: 820, height: 1180, mobile: true },
  { name: "desktop", width: 1280, height: 900, mobile: false },
  // 12.67.2: the narrowest iPhone, and any iPhone SE or mini with Display Zoom on, in a wider font (as larger text would
  // be), the same one here and in CI.
  { name: "narrow", width: 320, height: 640, mobile: true, font: '"DejaVu Sans", Verdana, sans-serif' }];

const server = spawn("npx", ["vite", "preview", "--port", String(PORT), "--strictPort"], { stdio: "ignore" });
const failures = [];
// 12.67.2: every page in App.tsx is checked, so a new one can't be left out.
const visited = new Set(SCREENS.map((s) => s.split(/[?#]/)[0]));
for (const [, route] of readFileSync("src/App.tsx", "utf8").matchAll(/<Route path="([^"]+)"/g)) {
  if (route === "*") continue;
  const like = new RegExp(`^${route.replace(/\/\*$/, "(/.*)?").replace(/:[^/]+/g, "[^/]+")}$`);
  if (![...visited].some((v) => like.test(v))) failures.push(`${route}: not in SCREENS, so nothing checks how it looks`);
}
try {
  await waitFor(`http://localhost:${PORT}/`);
  mkdirSync(OUT, { recursive: true });
  const browser = await chromium.launch(process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH } : {});
  // 12.67.2: the widths side by side, so more pages don't mean a longer wait.
  await Promise.all(SIZES.map(async (size) => {
    const ctx = await browser.newContext({ viewport: { width: size.width, height: size.height }, isMobile: size.mobile, hasTouch: size.mobile, colorScheme: "dark" });
    if (size.font) await ctx.addInitScript((font) => addEventListener("DOMContentLoaded", () => {
      const style = document.createElement("style");
      style.textContent = `:root { --font: ${font} !important }`;
      document.head.append(style);
    }), size.font);
    await ctx.addInitScript(() => {
      localStorage.setItem("sirisos.token", "t"); localStorage.setItem("sirisos.user", "brad");
      // 11.7: the workout one exercise at a time.
      if (location.hash === "#one") localStorage.setItem("sirisos.gym.view", "focus"); else localStorage.removeItem("sirisos.gym.view");
      localStorage.setItem("sirisos.gym.active", JSON.stringify({ id: "w1", title: "Push, pull, legs: Push", started_at: new Date(Date.now() - 1500000).toISOString(), entries: [
        { exercise: "bench-press", group: "A", note: "Elbows in", sets: [{ weight: 20, reps: 10, done: true, type: "warmup" }, { weight: 82.5, reps: 8, done: true, type: "normal", rpe: 8 }, { weight: 82.5, reps: null, done: false, type: "normal" }, { weight: null, reps: null, hint: { weight: 82.5, reps: 7 }, done: false, type: "normal" }] },
        { exercise: "plank", group: "A", sets: [{ seconds: 60, done: false, type: "normal" }] }] }));
    });
    await ctx.route("**/api/**", (route) => {
      const path = new URL(route.request().url()).pathname;  // query strings aside
      // 9.71: an exercise's picture, so the workout's thumbnails are in the check (they once covered the name).
      if (/\/api\/v1\/gym\/exercises\/[^/]+\/image$/.test(path)) return route.fulfill({ status: 200, contentType: "image/jpeg", body: Buffer.from(PICTURE, "base64") });
      const hit = FIXTURES.find(([p]) => path === p);
      return hit ? route.fulfill({ json: hit[1] }) : route.fulfill({ status: 404, json: { detail: "Not in the visual-check fixtures" } });
    });
    for (const screen of SCREENS) {
      const page = await ctx.newPage();
      const errors = [];
      page.on("pageerror", (e) => errors.push(e.message));
      // 12.67.2: a card that fails is left out quietly (WidgetBoundary), so the page looks fine without it.
      page.on("console", (m) => { if (/^A card \(.*\) failed and was left out/.test(m.text())) errors.push(m.text().split("\n")[0]); });
      await page.goto(`http://localhost:${PORT}${screen}`);
      await page.waitForTimeout(1200);
      const more = page.getByText(/^Show everything/);
      if (await more.count() && !(await page.locator(".scrim").count())) { await more.first().click(); await page.waitForTimeout(600); }  // Home hides some widgets by time of day
      const where = `${screen} (${size.name})`;
      const layout = await page.evaluate(() => {
        const width = document.documentElement.clientWidth;
        // Anything on the page past the screen's edge, unless it sits in its
        // own sideways-scrolling strip (chips, tables) or is the page itself.
        const shell = document.querySelector(".shell");
        const scrolls = (el) => {
          for (let p = el.parentElement; p && p !== shell; p = p.parentElement) {
            if (["auto", "scroll"].includes(getComputedStyle(p).overflowX)) return true;
            if (p.classList.contains("leaflet-container")) return true;  // 12.18: a map's tiles run past its clipped edge by design
          }
          return false;
        };
        // 12.67.2: part of a line cut short with "…" on purpose; the line itself is still checked.
        const cutShort = (el) => {
          for (let p = el.parentElement; p && p !== shell; p = p.parentElement) {
            if (getComputedStyle(p).textOverflow === "ellipsis" && getComputedStyle(p).overflowX === "hidden") return true;
          }
          return false;
        };
        const wide = [...document.querySelectorAll(".shell *, .dock")]
          .map((el) => ({ el, r: el.getBoundingClientRect() }))
          .filter(({ el, r }) => r.width > 0 && r.height > 0 && (r.right > width + 1 || r.left < -1) && !scrolls(el) && !cutShort(el))
          .map(({ el, r }) => `${(typeof el.className === "string" && el.className) || el.tagName.toLowerCase()} (${Math.round(r.left)}–${Math.round(r.right)})`);
        // 12.52: anything sticking out past the side of its own card (a goal's line once ran past the card and off the
        // screen, with its buttons out of reach), unless something between clips it or scrolls it sideways.
        const clips = (el, card) => {
          for (let p = el.parentElement; p && p !== card; p = p.parentElement) {
            const o = getComputedStyle(p).overflowX;
            if (o !== "visible") return true;
          }
          return false;
        };
        const spill = [...document.querySelectorAll(".shell .glass *")]
          .map((el) => ({ el, card: el.parentElement.closest(".glass"), r: el.getBoundingClientRect() }))
          .filter(({ el, card, r }) => {
            if (!card || r.width === 0 || r.height === 0 || getComputedStyle(el).position === "fixed") return false;
            const c = card.getBoundingClientRect();
            return (r.right > c.right + 1 || r.left < c.left - 1) && !clips(el, card);
          })
          .filter(({ el }, _, all) => !all.some((o) => o.el !== el && o.el.contains(el)))  // the outermost one says enough
          .map(({ el, card, r }) => { const c = card.getBoundingClientRect();
            return `${(typeof el.className === "string" && el.className) || el.tagName.toLowerCase()} "${(el.textContent || "").trim().slice(0, 40)}" (${Math.round(r.left)}–${Math.round(r.right)} in a card ${Math.round(c.left)}–${Math.round(c.right)})`; });
        // 12.59.1: a picture or canvas drawn out of shape (squashed one way by a size cap, as the SirisAI orb was).
        const ratio = (w, h) => (w > 0 && h > 0 ? w / h : null);
        const squashed = [...document.querySelectorAll(".shell canvas, .shell img")].flatMap((el) => {
          const r = el.getBoundingClientRect();
          if (r.width < 8 || r.height < 8) return [];
          const shown = ratio(r.width, r.height);
          const own = el.tagName === "CANVAS" ? ratio(el.width, el.height)
            : getComputedStyle(el).objectFit === "fill" ? ratio(el.naturalWidth, el.naturalHeight) : null;
          if (!own || !shown || Math.abs(shown / own - 1) < 0.04) return [];
          return [`${(typeof el.className === "string" && el.className) || el.tagName.toLowerCase()} (${Math.round(r.width)}×${Math.round(r.height)}, drawn ${own.toFixed(2)}:1)`];
        });
        const dock = document.querySelector(".dock");
        const d = dock && getComputedStyle(dock).display !== "none" ? dock.getBoundingClientRect() : null;
        return { scroll: document.documentElement.scrollWidth, width, wide: wide.slice(0, 5), spill: spill.slice(0, 5), squashed: squashed.slice(0, 5), dockBottom: d ? Math.round(innerHeight - d.bottom) : null };
      });
      if (layout.scroll > layout.width + 1) failures.push(`${where}: the page scrolls sideways (${layout.scroll}px wide on a ${layout.width}px screen)`);
      for (const w of layout.wide) failures.push(`${where}: pokes out of the screen: ${w}`);
      for (const w of layout.spill) failures.push(`${where}: pokes out of its card: ${w}`);
      for (const w of layout.squashed) failures.push(`${where}: drawn out of shape: ${w}`);
      if (layout.dockBottom != null && (layout.dockBottom < 0 || layout.dockBottom > 60)) failures.push(`${where}: the dock is ${layout.dockBottom}px off the bottom`);
      // 12.67.2: a screen that broke shows its own message (StaleCodeBoundary) and throws nothing here.
      const broke = page.getByRole("alert").filter({ hasText: "This screen didn't load." });
      if (await broke.count()) failures.push(`${where}: broke: ${(await broke.first().innerText()).replace(/\s+/g, " ").slice(0, 160)}`);
      for (const e of errors) failures.push(`${where}: threw ${e}`);
      await page.screenshot({ path: `${OUT}/${size.name}${screen === "/" ? "-home" : screen.replace(/[/?=]/g, "-")}.png`, fullPage: true });
      await page.close();
    }
    await ctx.close();
  }));
  await browser.close();
} finally {
  server.kill();
}
if (failures.length) {
  console.error(`Visual check failed:\n- ${failures.join("\n- ")}`);
  process.exit(1);
}
console.log(`Visual check passed: ${SCREENS.length} screens at ${SIZES.map((s) => s.width).join(" and ")}px.`);

async function waitFor(url) {
  for (let i = 0; i < 60; i++) {
    try { if ((await fetch(url)).ok) return; } catch { /* not up yet */ }
    await new Promise((r) => setTimeout(r, 250));
  }
  throw new Error(`${url} didn't come up`);
}
