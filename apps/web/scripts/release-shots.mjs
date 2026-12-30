// Pictures for What's new: the real screens, with sample data (fixtures.mjs, never anyone's own), saved in
// docs/releases/images. Add a shot below, then: npm run build && npm run shots -- <name> (every one without a name).
// Point a release note at it with a line of its own: ![What it shows](images/<name>.jpg)
import { spawn } from "node:child_process";
import { mkdirSync, readFileSync } from "node:fs";
import { FIXTURES, PICTURE, reminderTasks } from "./fixtures.mjs";
const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || "playwright");

const PORT = 4198;
const OUT = "../../docs/releases/images";
const nights = { id: "brush", title: "Use my electric toothbrush at least 80% of nights", kind: "measure", target: 80, unit: "%", progress: 0, done: false, notes: "",
  value: 81.8, percent: 100, state: "on_track", source: "Nights as a share of the year, from Apple Health", measure: "day-share-brushing", total: 9, days_gone: 11,
  entry: "day", per: "share", each: "night", today_logged: 0, category: "health" };
const week = { available: true, compared: true, ask: true, today: "2026-12-23", from: "2026-12-17",
  recovery: { value: 78, before: 77, change: 1, direction: "steady", points: [70, 74, 72, 77, 78, 76, 77, 78] },
  training: { sessions: 4, value: 62, before: 60, change_pct: 3, direction: "steady", points: [50, 55, 60, 60, 61, 59, 60, 62],
    lifts: { change_pct: 3.2, exercises: 6, direction: "up", best: { name: "Bench press", change_pct: 5 } } },
  sleep: { value: 7.25, before: 7.75, change: -0.5, direction: "down", target: 7.5, points: [7.5, 7.7, 7.7, 7.8, 7.7, 7.8, 7.7, 7.25] },
  body: [{ part: "waist", label: "Waist", unit: "cm", date: "2026-12-21", value: 82.5, before: 84, since: "2026-11-23", change: -1.5, direction: "down" }],
  notes: [{ key: "waist-lifts", text: "Your waist is down 1.5 cm while your lifts are up about 3.2%.", good: true }] };

/** A drawn plant goes through the camera button, as a photo would. */
async function scanPlant(page) {
  const leaves = [[-50, 0], [-20, -60], [10, -90], [40, -40], [65, 10]].map(([turn, y]) => `<g transform="rotate(${turn} 300 520)"><rect x="297" y="${300 + y / 2}" width="6" height="220" fill="#3d7a3a"/><ellipse cx="300" cy="${220 + y / 2}" rx="72" ry="110" fill="#2f8f46"/></g>`).join("");
  const drawing = await page.context().newPage();
  await drawing.setViewportSize({ width: 600, height: 700 });
  await drawing.setContent(`<meta name="viewport" content="width=600"><body style="margin:0;background:#d8d2c4"><svg width="600" height="700"><rect x="205" y="515" width="190" height="150" rx="16" fill="#b5653a"/>${leaves}</svg>`);
  const buffer = await drawing.screenshot({ type: "jpeg" });
  await drawing.close();
  await page.getByRole("button", { name: "Add a plant" }).click();
  await page.getByLabel("Photograph the plant").setInputFiles({ name: "plant.jpg", mimeType: "image/jpeg", buffer });
  await page.getByText(/Looks like/).waitFor();
  await page.getByRole("radio", { name: "Inside" }).click();
}

const kinds = (group, labels) => labels.map((label) => ({ kind: label.toLowerCase().replace(/[^a-z]+/g, "-"), label, group, pushed: 0, opened: 0, ignored: 0, spared: 0,
  mode: label === "Today's tasks" ? "off" : label === "Last night's sleep" ? "normal" : "auto", effective: "normal", demoted: false, explicit: false }));
const everyKind = { on: true, cap: 6, week: { pushed: 0, opened: 0, ignored: 0, spared: 0 }, using_now: false, devices: 1, waiting: 0,
  groups: ["SirisAI and your day", "Health and habits", "Training and walks", "Work", "Money", "Home and travel", "SirisOS and security"], kinds: [
    ...kinds("SirisAI and your day", ["Daily brief", "Goals reached", "How decisions turned out", "One year ago", "SirisAI's answers", "Today's tasks"]),
    ...kinds("Health and habits", ["Habit runs and goals", "Habits left today", "How rested do you feel?", "Last night's sleep", "Lights out and go-to-bed nudges", "Sleep owed"]),
    ...kinds("Training and walks", ["A lighter week", "A missed workout", "New bests", "New walks"]), ...kinds("Work", ["A site visit left open", "Odometer on work trips", "Still on this job?", "Time for a break"]),
    ...kinds("Money", ["Budget lines gone over", "Return windows closing", "Spends to sort"]), ...kinds("Home and travel", ["Bin night", "Plants to water", "Tonight's dinner", "Trips"]),
    ...kinds("SirisOS and security", ["An app is back", "Sign-ins, passkeys and devices", "SirisOS updated"])] };
async function openNotifications(page) {
  await page.getByText("Health and habits").click();
}

/** The Tasks page once Apple Reminders is the list (`by` its groups, or none for how the move went). */
const remindersApi = (move) => ({ "/api/v1/tasks": reminderTasks, "/api/v1/siris-projects": { available: true, projects: [{ title: "Kitchen Renovation", status: "active" }] },
  "/api/v1/tasks/reminders": { state: "on", last_sync: "2026-11-24T08:58:00+11:00", phone: "iPhone", problem: null, waiting: 0, default_list: "Reminders", checked: !move, errors: [], held: [],
    move: { at: "2026-11-24T08:50:00+11:00", total: 3, arrived: 3, tasks: [{ title: "Pay the rego", due: "2026-11-24", how: "moved" }, { title: "Order the kitchen tiles", due: "2026-11-24", how: "moved" }, { title: "Milk and bread", due: null, how: "there" }] } } });

/** Health on a morning the Watch wasn't worn: no sleep in the score, and the label that says so. */
const usual = FIXTURES.find(([p]) => p === "/api/v1/health")[1];
const noSleep = { ...usual, getting_sick: null, readiness: { ...usual.readiness, score: 53, band: "Steady", advice: "Train as planned, but keep the hard efforts measured.", locked: true,
  contributors: usual.readiness.contributors.filter((c) => !/sleep/.test(c.key)),
  without_sleep: { label: "Without last night's sleep", waiting: false, text: "No sleep was recorded last night, so readiness is worked out without it. HRV and resting heart rate are from the day before." } } };

/** Tax with receipts to sort: a long shop name, one with no total, and one for something sent back. */
const taxYear = { fy: 2027, label: "2026-27", start: "2026-07-01", end: "2027-06-30", work_total: 0, total: 0, missing_receipts: [], checks: [], by_category: [], years: [2027],
  wfh: { hours: 0, rate: 0.7, claimable: 0 }, car: { km: 0, rate: 0.88, cap: 5000, claimable: 0 }, email_problem: null, categories: [{ id: "equipment", label: "Tools and equipment", hint: "" }],
  claims: [{ id: "c1", date: "2026-11-02", vendor: "The Very Long Named Tool Company", description: "Laser measure", category: "equipment", amount: 249, work_pct: 80, reimbursed: false, has_receipt: true,
    doc_id: 9, source: "email", claimable: 199.2, treatment: "deduct", treatment_note: "", work: true }],
  to_sort: [{ doc_id: 1, date: "2026-12-17", vendor: "Corner Street Petroleum and Convenience", description: "Fuel", amount: 65.2, category: "equipment" },
    { doc_id: 2, date: "2026-12-16", vendor: "Harbour Hardware", description: "Drill bits", amount: 27.47, category: "equipment" },
    { doc_id: 3, date: "2026-12-14", vendor: "Parcel Shop", description: "Return request received", amount: null, no_amount: "returned", category: "equipment" },
    { doc_id: 4, date: "2026-12-10", vendor: "Paper and Pens", description: "Order confirmed", amount: null, no_amount: "not_found", category: "equipment" }] };
const taxReceipt = { id: 1, added_at: "2026-12-17T00:00:00", filename: "Fuel", title: "Fuel", kind: "receipt", sender: "Corner Street Petroleum and Convenience", due: [], note_title: null, files: [],
  summary: "Corner Street Petroleum and Convenience, 17 Dec 2026, $65.20", total: 65.2, total_from: "summary", no_total: null,
  text: "CORNER STREET PETROLEUM\nTAX INVOICE  17/12/2026\n\nUnleaded 91   36.24 L @ 179.9\n\nTotal (inc GST)   $65.20\nGST               $5.93" };

/** `card` is the accessible name of the part to picture (or `menu`, or `screen` for the whole phone screen); `now` a date to pretend it is; `api` answers instead of the usual sample data. */
const twicePair = { same_receipt: false, counted: { id: "car_1", where: "car", date: "2026-12-16", vendor: "Harbour Fuel", description: "36.2 L", amount: 65.2, doc_id: 1 },
  held: { id: "tx_1", where: "claims", date: "2026-12-17", vendor: "Harbour Fuel", description: "Petrol", amount: 65.2, doc_id: null } };
const carLogYear = { fy: 2027, label: "2026-27", total_km: 1000, work_km: 400, private_km: 600, work_pct: 40, trips: 2, spent: 136.6, deduction: 54.64, years: [2027], twice: [twicePair],
  kinds: [{ id: "fuel", label: "Fuel and oil", hint: "" }, { id: "service", label: "Servicing and repairs", hint: "" }], expenses: [
    { id: "car_1", date: "2026-12-16", vendor: "Harbour Fuel", description: "36.2 L", kind: "fuel", amount: 65.2, doc_id: 1, has_receipt: true, source: "photo", check: true },
    { id: "car_2", date: "2026-12-03", vendor: "Corner Street Petroleum and Convenience", description: "Fuel", kind: "fuel", amount: 71.4, doc_id: 2, has_receipt: true, source: "auto" }] };
const SHOTS = [
  // the whole phone screen, as it's a new look for all of it
  { name: "home-core-glass", at: "/", screen: true, now: "2026-12-29T09:10:00", api: { "/api/v1/attention": { items: [], counts: { open: 0, urgent: 0 } }, "/api/v1/inapp": { items: [] } } },
  { name: "darker-look-back", at: "/", screen: true, now: "2026-12-29T14:10:00", api: { "/api/v1/attention": { items: [], counts: { open: 0, urgent: 0 } }, "/api/v1/inapp": { items: [] } } },
  { name: "house-address", at: "/house", part: ".page-head", now: "2026-12-29T09:10:00", api: { "/api/v1/house/placements": { placements: {}, address: "1 Sample Street" } } },
  { name: "siris-brain", at: "/", part: ".app-grid--strip", now: "2026-12-29T09:10:00", api: { "/api/v1/attention": { items: [], counts: { open: 0, urgent: 0 } }, "/api/v1/inapp": { items: [] } } },
  { name: "car-log-receipt-buttons", at: "/tax/car", card: "Car receipts", api: { "/api/v1/tax/car": carLogYear } },
  { name: "counted-once", at: "/tax/car", card: "Might be in twice", api: { "/api/v1/tax/car": carLogYear } },
  { name: "fuel-receipt-and-km", at: "/car", card: "Fuel", api: { "/api/v1/car": { today: "2026-12-21", settings: { name: "", service_km: 15000, service_months: 12, rotate_km: 10000, tyre_km: 45000 },
    odometer: { km: 34500, date: "2026-12-20" }, km_a_year: 14000, due: [], rego: null, work: [], kinds: [], costs: { last_12: { total: 900, km: 12000, cents_km: 7.5, by_kind: [] }, years: [] },
    fuel: { per_100: 7.4, recent_per_100: 7.2, tanks: 6, price: 1.8, fills: [
      { id: "f1", date: "2026-12-17", amount: 65.2, where: "Corner Street Petroleum and Convenience", litres: null, km: null, full: true, per_100: null, price: null, doc_id: 1 },
      { id: "f2", date: "2026-12-03", amount: 71.4, where: "Harbour Fuel", litres: 40.1, km: 33890, full: true, per_100: 7.3, price: 1.78 }] } } },
    before: async (page) => { await page.getByRole("button", { name: /^Add km to/ }).first().click(); await page.waitForTimeout(400); } },
  { name: "car-fuel-receipts", at: "/car", card: "Fuel", api: { "/api/v1/car": { today: "2026-12-21", settings: { name: "", service_km: 15000, service_months: 12, rotate_km: 10000, tyre_km: 45000 },
    odometer: { km: 34500, date: "2026-12-20" }, km_a_year: 14000, due: [], rego: null, work: [], kinds: [], costs: { last_12: { total: 900, km: 12000, cents_km: 7.5, by_kind: [] }, years: [] },
    fuel: { per_100: 7.4, recent_per_100: 7.2, tanks: 6, price: 1.8, fills: [
      { id: "f1", date: "2026-12-17", amount: 65.2, where: "Corner Street Petroleum and Convenience", litres: 36.24, km: 34400, full: true, per_100: 7.1, price: 1.8, doc_id: 1 },
      { id: "f2", date: "2026-12-03", amount: 71.4, where: "Harbour Fuel", litres: 40.1, km: 33890, full: true, per_100: 7.3, price: 1.78 }] } } } },
  { name: "receipts-with-prices", at: "/tax", card: "Receipts to sort", api: { "/api/v1/tax": taxYear } },
  { name: "receipt-opened", at: "/tax", card: /^Receipt:/, api: { "/api/v1/tax": taxYear, "/api/v1/life/documents/1": taxReceipt },
    before: async (page) => { await page.getByRole("button", { name: /Corner Street Petroleum.*65/ }).first().click(); await page.waitForTimeout(700); } },
  { name: "readiness-without-sleep", at: "/health", card: "Readiness today", api: { "/api/v1/health": noSleep } },
  { name: "habits-unticked", at: "/health?view=habits", card: "Habits", api: { "/api/v1/mind/habits": { habits: [["h1", "Meditate", 6, 12, 73, 4], ["h2", "Read 20 pages", 2, 9, 63, 3]].map(([id, name, streak, best, rate, gap]) => ({
    id, name, created: "2026-10-01", streak, best, rate, today: false, month: Array.from({ length: 30 }, (_, i) => ({ date: new Date(Date.UTC(2026, 9, 14 + i)).toISOString().slice(0, 10), done: i < 29 && (i > 28 - streak || i % gap !== 1) && i !== 28 - streak })) })) } } },
  { name: "week-power", at: "/", card: "Your week's power" },
  { name: "mood-goal", at: "/year", card: /goals/i, now: "2027-02-20T20:30:00", api: { "/api/v1/goals": { year: 2027, today: "2027-02-20", through_year: 14, set_them: false, measures: [], goals: [
    { id: "mood", title: "Average mood of Slightly Pleasant", kind: "mood_avg", target: 0.143, unit: "", progress: 0, done: false, notes: "", value: 0.262, percent: 100, state: "on_track",
      source: "Mood, average", category: "health", value_word: "Slightly pleasant", target_word: "Slightly pleasant", days_logged: 38 },
    { id: "rested", title: "Feel 70% well rested on average", kind: "rested_avg", target: 70, unit: "%", progress: 0, done: false, notes: "", value: 66.8, percent: 95, state: "behind",
      source: "Well rested, average", category: "health", days_logged: 45 }],
    categories: [{ id: "health", label: "Health", goals: 2, done: 0, behind: 1 }] } } },
  { name: "rested-year", at: "/health?view=sleep", card: "How rested you feel", now: "2027-02-20T08:30:00", api: { "/api/v1/health/rested/year": { year: 2027, available: true, average_pct: 66.8, mornings: 45, goal_pct: 70 },
    "/api/v1/health": { ...usual, sleep_plan: { on: true, target_h: 8, wake: "06:15", wake_set: false, goal_bed: "22:00", bed: "22:30", at_goal: false, step_min: 15, made_needed: 5,
      week: { start: "2027-02-15", made: 3, nights: 4, average_h: 7.4 }, history: [], month: { average_h: 7.1, nights: 28, at_target: 6 }, caffeine_by: "14:30", caffeine_text: "Last coffee by 2:30 pm.",
      rested: { average_pct: 71, ratings: 27, today: 4 }, factors: { text: "", clearest: [], factors: [] }, gp: null, text: "" } } } },
  { name: "toothbrush-goal", at: "/year", card: /goals/i, now: "2027-01-12T20:30:00", api: { "/api/v1/goals": { year: 2027, today: "2027-01-12", through_year: 3, set_them: false, goals: [nights], measures: [],
    categories: [{ id: "health", label: "Health", goals: 1, done: 0, behind: 0 }] } } },
  { name: "your-week-together", at: "/health", card: "Your week, together", api: { "/api/v1/health/week": week } },
  { name: "body-measurements", at: "/gym?view=progress", card: /^body/i },
  { name: "keyboard-shortcuts", at: "/", card: "Keyboard shortcuts", wide: true, before: (page) => page.keyboard.press("?") },
  { name: "plants-scan", at: "/plants", card: "Add a plant", before: scanPlant, api: { "/api/v1/plants/scan": { name: "Swiss cheese plant", species: "Monstera deliciosa", sure: "medium",
    others: ["Split-leaf philodendron", "Pothos"], thirst: "medium", light: "Bright, out of direct sun", tip: "Wipe the leaves now and then." } } },
  { name: "plants-water-today", at: "/plants", card: "Water today" },
  { name: "menu-settings", at: "/", menu: true, before: async (page) => {
    await page.getByRole("button", { name: "Open menu" }).click();
    await page.getByRole("button", { name: "Settings", exact: true }).scrollIntoViewIfNeeded();
  } },
  { name: "whats-new-pictures", at: "/", card: "What's new", api: { "/api/v1/updates/new": { version: "12.79.0", since: "12.77.0", items: [
    { version: "12.78.0", headline: "Your week, together: recovery, training, sleep and body side by side", points: ["Your week, together", "It points out what you'd miss"],
      pictures: [{ name: "your-week-together.jpg", alt: "Your week, together" }] }] } } },
  { name: "server-power", at: "/status", card: "Server buttons", api: { "/api/v1/server-power": { available: true, set_up: true, two_factor: true, servers: [
    { name: "server", host: "192.0.2.10", up: true, last_ok: null, actions: ["reboot", "shutdown"] }, { name: "pi", host: "192.0.2.11", up: false, last_ok: null, actions: ["wake"] }] } } },
  { name: "server-buttons", at: "/status", card: "Server buttons", api: { "/api/v1/server-power/server/controls": { available: true, services: [], pending: { action: "reboot", at: "2026-12-24T10:30:00+00:00" } }, "/api/v1/server-power": { available: true, set_up: true, two_factor: true, servers: [
    { name: "server", host: "192.0.2.10", up: true, last_ok: null, actions: ["reboot", "shutdown", "updates", "service"] }, { name: "nas", host: "192.0.2.11", up: false, last_ok: null, actions: ["wake"] }] } } },
  { name: "server-password", at: "/status", card: "Server password", before: async (page) => {
    await page.getByRole("button", { name: "Restart server", exact: true }).click();
    await page.getByLabel(/Code from your authenticator/).fill("123456");
    await page.getByRole("button", { name: "Restart", exact: true }).click();
  }, api: { "/api/v1/cron/unlock": { key: "k", expires_in: 600 }, "/api/v1/server-power": { available: true, set_up: true, two_factor: true, servers: [
    { name: "server", host: "192.0.2.10", up: true, last_ok: null, actions: ["reboot"] }] } },
    refuse: { "/api/v1/server-power": "sudo_required: server needs sam's password to restart it.\nTo not be asked, add a rule." } },
  { name: "last-night-tags", at: "/", card: "How rested do you feel?", now: "2027-01-05T07:10:00",
    api: { "/api/v1/health/rested": { date: "2027-01-05", available: true, today: null } } },
  { name: "ups", at: "/status", card: "UPS", api: { "/api/v1/ups": { set_up: true, host: "192.0.2.20", answering: true, error: null, at: "2026-12-24T08:00:00+00:00", cut: null, listening: ["192.0.2.20", "192.0.2.10"],
    now: { state: "mains", low: false, charging: false, replace_battery: false, overloaded: false, model: "Sample UPS 900", charge: 100, minutes_left: 46, load: 11, watts: 50, volts: 235 },
    cuts: [{ start: "2026-12-12T09:14:00+00:00", minutes: 12, charge: 71 }, { start: "2026-11-03T16:40:00+00:00", minutes: 1, charge: 98 }] } } },
  { name: "readiness-by-what-you-log", at: "/health", card: "Readiness today", api: { "/api/v1/health": (() => {
    const sample = FIXTURES.find(([p]) => p === "/api/v1/health")[1];
    const part = (key, label, score, text) => ({ key, label, unit: "", value: null, baseline: null, score, text });
    return { ...sample, readiness: { ...sample.readiness, score: 63, band: "Steady", early: false, locked: true, advice: "Train as planned, but keep the hard efforts measured.", contributors: [
      part("rested", "How rested you feel", 30, "You felt 2 out of 5 rested"), part("alcohol", "Alcohol", 50, "3 drinks the evening before: 10 points off"),
      part("heart_rate_variability", "Overnight HRV", 60, "Overnight HRV 61 ms, around your usual 61"), part("hrv_trend", "HRV this week", 66, "7-day HRV 62 ms, around your usual 61"),
      part("sleep_quality", "Restful sleep", 79, "Awake for 32 min, woke 2 times, 1.1 h of deep sleep, usually 1.2"), part("sleep_hours", "Sleep", 93, "Slept 7.3 h of your 7.5 h target"),
      part("load", "Recent training", 100, "The last three days' training was about your usual")] } };
  })() } },
  { name: "earlier-sleep-tags", at: "/health?view=sleep", card: "Earlier sleep tags", now: "2027-01-05T09:00:00", api: { "/api/v1/health/tags": { date: "2027-01-02", yours: true, night: "Woke 3 times for 5 minutes or more, the longest 25 min.", tags: [
    ...["Awake over an hour", "Woke 3+ times", "Late to bed"].map((label, i) => ({ key: `n${i}`, label, on: i === 1, source: "apple_health", front: true, auto: true, night: true })),
    ...["Alcohol", "Late meal", "Late caffeine", "Stressed", "Busy mind", "No sleepbuds"].map((label, i) => ({ key: `t${i}`, label, on: i < 2, source: i < 2 ? "you" : null, front: true, auto: false }))] } },
    before: async (page) => { await page.getByRole("button", { name: "Earlier sleep tags" }).click(); await page.getByRole("button", { name: /Sat,? 2 Jan/ }).click(); } },
  { name: "earlier-sleep-tags-folded", at: "/health?view=sleep", card: "Earlier sleep tags", now: "2027-01-05T09:00:00" },
  { name: "what-woke-you", at: "/health?view=sleep", card: "What woke you", now: "2026-11-20T09:00:00" },
  { name: "plant-check-up", at: "/plants", card: "Check-up", before: (page) => page.getByRole("button", { name: "Edit Lemon tree" }).click(), api: { "/api/v1/plants": (() => {
    const sample = FIXTURES.find(([p]) => p === "/api/v1/plants")[1];
    return { ...sample, plants: sample.plants.map((p) => (p.id === "b" ? { ...p, check: { on: "2026-11-21", looks: "unwell", seen: "Yellow lower leaves, and the soil looks wet.", water: "less", every_days: 7, again_on: "2026-12-05",
      problems: [{ what: "Too much water", why: "The soil is still wet and the oldest leaves went first", do: "Let the top few centimetres dry out before you water it again.", sure: "medium" }] } } : p)) };
  })() } },
  { name: "work-register", at: "/register", screen: true, now: "2026-11-21T09:00:00", api: { "/api/v1/register/drafts": { ask: true, drafts: [] }, "/api/v1/register": { ...FIXTURES.find(([p]) => p === "/api/v1/register")[1], tray: { pictures: [], rows: [] } } } },
  { name: "register-from-notes", at: "/", card: "For your register", now: "2026-11-20T15:00:00", api: { "/api/v1/register/drafts": { ...FIXTURES.find(([p]) => p === "/api/v1/register/drafts")[1], ask: true } } },
  { name: "work-register-home", at: "/", card: "For your register", now: "2026-11-20T15:00:00", api: { "/api/v1/register/drafts": { ...FIXTURES.find(([p]) => p === "/api/v1/register/drafts")[1], ask: true } } },
  { name: "shoes", at: "/shoes", card: "Your shoes", now: "2026-11-21T09:00:00" },
  { name: "hot-day-plan", at: "/", card: "Hot day plan", now: "2026-11-21T18:00:00", api: { "/api/v1/hot-day": { settings: { on: true, hot_c: 35 }, plan: { date: "2026-11-22", tomorrow: true, high_c: 38, low_c: 17, close_by: "08:00", open_from: "21:00",
    plants: ["Lemon tree", "Rose"], text: [], run: { start: "05:00", end: "07:00", temp_c: 18, skip: false } } } } },
  { name: "full-menu", at: "/", menu: true, before: (page) => page.getByRole("button", { name: "Open menu" }).click(), api: { "/api/v1/home/usage": { on: true, phases: {}, menu_hidden: [], counting_since: "2026-01-01",
    sections: { "/tasks": 26, "/gym": 18, "/health": 27, "/budget": 9, "/week": 7, "/work": 20 } } } },
  { name: "power-cut-shutdown", at: "/status", card: "UPS", api: { "/api/v1/ups": { set_up: true, host: "192.0.2.20", answering: true, error: null, at: "2026-12-24T08:00:00+00:00", cut: null, listening: ["192.0.2.20", "192.0.2.10"], cuts: [],
    now: { state: "mains", low: false, charging: false, replace_battery: false, overloaded: false, model: "Sample UPS 900", charge: 100, minutes_left: 46, load: 11, watts: 50, volts: 235 } },
    "/api/v1/ups/shutdown": { available: true, two_factor: true, servers: [{ name: "nas", has_ups: true, set_up: false, listening: true, practised_at: null, practice: null },
      { name: "server", has_ups: false, set_up: true, listening: true, practised_at: new Date(Date.now() - 3600_000).toISOString(), practice: "worked" }, { name: "pi", has_ups: false, set_up: false, listening: false, practised_at: null, practice: null }] } } },
  { name: "cron-add-server", at: "/cron", card: "Add a server", before: (page) => page.getByRole("button", { name: "Add a server" }).click(), api: { "/api/v1/cron": { available: true, at: null, cached: false, two_factor: true,
    hosts: [{ host: "me@server.test", hostname: "server", reachable: true, jobs: [] }] } } },
  { name: "every-notification", at: "/inbox", card: "Every notification", before: openNotifications, api: { "/api/v1/push/smart": everyKind } },
  { name: "sirisai-planned", at: "/house", card: "What SirisAI will do", api: { "/api/v1/assistant/planned": { guest_mode: false, planned: [
    { id: "once:3", kind: "once", what: "Turn the Hallway Heater off", when: "at 10:30 pm", at: "2026-12-27T11:30:00Z", on: true, broken: false },
    { id: "when:4", kind: "when", what: "Turn the Kitchen Light on", when: "when Sam gets home", until: "2027-01-03T08:00:00Z", on: true, broken: false },
    { id: "when:5", kind: "when", what: "Tell you: The washing machine has finished", when: "when the washing machine finishes", until: "2027-01-03T08:00:00Z", on: true, broken: false },
    { id: "every:1", kind: "every", what: "Turn the Lounge Lamp off every day at 11:00 pm", on: true, broken: false, last_ran: null },
    { id: "every:2", kind: "every", what: "Turn the Porch Light on every day at sunset", on: false, broken: false, last_ran: null }] } } },
  { name: "sirisai-skipping", at: "/house", card: "What SirisAI will do", api: { "/api/v1/assistant/planned": { guest_mode: false, planned: [
    { id: "every:1", kind: "every", what: "Turn the Hallway Heater on every weekday at 6:30 am", when: "skipping tomorrow", on: true, broken: false, last_ran: null },
    { id: "every:2", kind: "every", what: "Turn the Porch Light on every day half an hour before sunset", on: false, broken: false, last_ran: null }] } } },
  { name: "inbox-links", at: "/inbox", card: "Inbox", api: { "/api/v1/attention": { counts: { open: 1, urgent: 0 }, items: [
    { id: "ai:1", origin: "sirisai", source: "errands", app: "SirisAI", kind: "suggestion", severity: "info", title: "I looked into: a quiet pump for a small pond", url: null, link: null,
      body: "The Alpha 600 is the quietest of the three, at 28 dB, and costs about $80.\nhttps://www.example.com/pond-pumps/quietest\nhttps://example.org/reviews/alpha-600", actions: [{ id: "acknowledge", label: "Got it", style: "primary" }],
      created_at: "2026-12-27T05:00:00Z", updated_at: "2026-12-27T05:00:00Z" }] } } },
  { name: "shoulders-forearms", at: "/gym?view=progress", card: "Body", now: "2026-11-21T09:00:00", api: { "/api/v1/gym/body": { photos: [], weight: [], goals: {}, measurements: [
    { id: "a", date: "2026-08-01", waist: 88, chest: 104, shoulders: 121, left_arm: 37, right_arm: 37.5, left_forearm: 30.5, right_forearm: 31 },
    { id: "b", date: "2026-11-01", waist: 84.5, chest: 106, shoulders: 124, left_arm: 38, right_arm: 38.5, left_forearm: 31.5, right_forearm: 32 }] } } },
  { name: "one-figure-both-sides", at: "/gym?view=progress", card: "Body", now: "2026-11-21T09:00:00", api: { "/api/v1/gym/body": { photos: [], weight: [], goals: {}, measurements: [
    { id: "a", date: "2026-08-01", waist: 88, arm: 37, forearm: 31 }, { id: "b", date: "2026-11-01", waist: 84.5, arm: 38, forearm: 32 }] } } },
  { name: "time-off", at: "/", card: "Time off", now: "2026-12-28T10:30:00", api: { "/api/v1/home/schedule": { time_off: [{ start: "2026-12-25", end: "2027-01-05" }] } },
    before: async (page) => { await page.getByRole("button", { name: /Times of day/ }).first().click(); await page.waitForTimeout(600); } },
  { name: "name-new-devices", at: "/inbox", card: "Inbox", api: { "/api/v1/attention": { counts: { open: 1, urgent: 0 }, items: [
    { id: "ai:1", origin: "sirisai", source: "devices", app: "SirisAI", kind: "alert", severity: "attention", title: "New device: Espressif on IoT", url: null, link: null,
      body: "Maker: Espressif\nWi-Fi: IoT\nIP: 192.0.2.9\nMAC: aa:bb:cc:dd:ee:ff\nIf you don't recognise it, block it.",
      actions: [{ id: "name", label: "Name it", style: "primary" }, { id: "block", label: "Block", style: "danger", confirm: "Block it?" }],
      created_at: "2026-12-28T05:00:00Z", updated_at: "2026-12-28T05:00:00Z" }] } },
    before: async (page) => { await page.getByRole("button", { name: "Name it" }).click(); await page.getByRole("textbox", { name: "Name" }).fill("Porch light"); } },
  { name: "photo-receipts", at: "/life", card: "From your photos", now: "2026-12-28T08:00:00", api: { "/api/v1/photo-receipts": { on: true, waiting: 0, phone: { at: "2026-12-28T07:40:00+11:00", album: false }, items: [
    { id: "a", state: "filed", taken: "2026-12-27T14:10:00+11:00", shop: "Sample Fuel", bought: "2026-12-27", total: 71.4, where: "Car logbook", doc_id: 1 },
    { id: "b", state: "filed", taken: "2026-12-27T11:00:00+11:00", shop: "Sample Hardware", bought: "2026-12-27", total: 189, where: "Receipts and Things", things: ["Cordless drill"], doc_id: 2 },
    { id: "c", state: "unsure", taken: "2026-12-26T18:20:00+11:00", why: "Looks like a receipt, but the total couldn't be read for sure." },
    { id: "d", state: "deleted", taken: "2026-12-24T09:00:00+11:00", shop: "Sample Tyres", bought: "2026-12-24", total: 44, where: "Already in Car logbook", doc_id: 4 }] } } },
  { name: "shopping-by-section", at: "/tasks", card: "Shopping list" },
  { name: "own-lists", at: "/tasks", card: "Your lists", before: (page) => page.getByRole("button", { name: /Camping checklist/ }).click() },
  { name: "reminders-tasks", at: "/tasks", card: "Today", now: "2026-11-24T09:00:00", api: remindersApi(false) },
  { name: "reminders-move", at: "/tasks", card: "Moved to Apple Reminders", now: "2026-11-24T09:00:00", api: remindersApi(true), before: (page) => page.getByRole("button", { name: "Check each one" }).click() },
];

const only = process.argv.slice(2);
const shots = SHOTS.filter((s) => !only.length || only.includes(s.name));
if (!shots.length) throw new Error(`No shot called ${only.join(", ")}. There's ${SHOTS.map((s) => s.name).join(", ")}.`);
const server = spawn("npx", ["vite", "preview", "--port", String(PORT), "--strictPort"], { stdio: "ignore", detached: true });
try {
  for (let i = 0; ; i++) {
    try { if ((await fetch(`http://localhost:${PORT}/`)).ok) break; } catch { /* not up yet */ }
    if (i > 60) throw new Error("The built app didn't come up. Run npm run build first.");
    await new Promise((r) => setTimeout(r, 250));
  }
  mkdirSync(OUT, { recursive: true });
  const browser = await chromium.launch(process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH } : {});
  for (const shot of shots) {  // one at a time: the last can show one of the others
    const ctx = await browser.newContext({ viewport: shot.wide ? { width: 1100, height: 900 } : { width: 390, height: 844 }, isMobile: !shot.wide, hasTouch: !shot.wide,
      deviceScaleFactor: 2, colorScheme: "dark", reducedMotion: "reduce", locale: "en-AU" });
    await ctx.addInitScript(() => { localStorage.setItem("sirisos.token", "t"); localStorage.setItem("sirisos.user", "sample"); });
    await ctx.route("**/api/**", (route) => {
      const path = new URL(route.request().url()).pathname;
      const picture = path.match(/\/updates\/new\/pictures\/([a-z0-9-]+\.jpg)$/);
      if (picture) return route.fulfill({ contentType: "image/jpeg", body: readFileSync(`${OUT}/${picture[1]}`) });
      if (/\/gym\/exercises\/[^/]+\/image$/.test(path)) return route.fulfill({ contentType: "image/jpeg", body: Buffer.from(PICTURE, "base64") });
      if (shot.refuse?.[path] && route.request().method() === "POST") return route.fulfill({ status: 403, json: { detail: shot.refuse[path] } });
      const json = shot.api?.[path] ?? FIXTURES.find(([p]) => p === path)?.[1];
      return json ? route.fulfill({ json }) : route.fulfill({ status: 404, json: { detail: "Not in the sample data" } });
    });
    const page = await ctx.newPage();
    if (shot.now) await page.clock.setFixedTime(new Date(shot.now));
    await page.goto(`http://localhost:${PORT}${shot.at}`);
    await page.waitForTimeout(1500);
    await shot.before?.(page);
    if (shot.screen) {
      await page.addStyleTag({ content: ".inapp { display: none !important }" });
      await page.screenshot({ path: `${OUT}/${shot.name}.jpg`, type: "jpeg", quality: 82 });
      console.log(`${shot.name}.jpg`);
      await ctx.close();
      continue;
    }
    const card = shot.menu ? page.locator(".sidebar") : shot.part ? page.locator(shot.part) : page.getByRole("region", { name: shot.card }).or(page.getByRole("dialog", { name: shot.card })).first();
    await card.scrollIntoViewIfNeeded({ timeout: 8000 });
    await page.waitForTimeout(800);
    // These float over a tall card.
    if (!shot.menu) await page.addStyleTag({ content: ".dock, .inapp, .sidebar, .sidebar-scrim, .topbar { visibility: hidden !important }" });
    await card.screenshot({ path: `${OUT}/${shot.name}.jpg`, type: "jpeg", quality: 82 });
    console.log(`${shot.name}.jpg`);
    await ctx.close();
  }
  await browser.close();
} finally {
  try { process.kill(-server.pid); } catch { /* already gone */ }
}
