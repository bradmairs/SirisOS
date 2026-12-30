import { describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { clearResources } from "../api/resource";
import { CarScreen } from "./CarPage";
import { CostsScreen } from "./Costs";
import { GpReportCard } from "./GpReportCard";
import { YearReviewScreen } from "./YearReview";

const zero = { power: 0, gas: 0, water: 0, internet: 0 };
const months = Array.from({ length: 12 }, (_, i) => ({ month: `2026-${String(i + 1).padStart(2, "0")}`, future: false, kinds: { ...zero, power: i === 11 ? 200 : 0, water: i === 11 ? 50 : 0 }, total: i === 11 ? 250 : 0, last: { ...zero, power: 100 }, last_total: 100, kwh: null, last_kwh: null }));
const line = (kind: string, label: string, total: number, last: number) => ({ kind, label, total, last_so_far: last, last_total: last, change: last ? total - last : null });
const costsBody = { year: 2026, today: "2026-12-21", so_far: true, months, kinds: [line("power", "Power", 200, 1200), line("gas", "Gas", 0, 0), line("water", "Water", 50, 0), line("internet", "Internet", 0, 0)],
  total: 250, last_so_far: 1200, last_total: 1200, change: -950, bills: [{ id: "bill_abcdef", date: "2026-12-01", amount: 200, name: "Red Energy", kind: "power", from: "hand", company: "", sure: true }],
  ask: [{ company: "agl energy", name: "AGL ENERGY", guess: "power", count: 2, total: 400, latest: "2026-11-01" }], years: [2026, 2025], companies: [] };
const span = { total: 900, km: 12000, cents_km: 7.5, by_kind: [{ kind: "fuel", label: "Fuel and oil", amount: 900 }] };
const carBody = { today: "2026-12-21", settings: { name: "", service_km: 15000, service_months: 12, rotate_km: 10000, tyre_km: 45000 }, odometer: { km: 34500, date: "2026-12-20" }, km_a_year: 14000,
  due: [{ kind: "service", label: "Service", last: "2026-06-24", last_km: 20000, on: "2027-01-03", at_km: 35000, km_left: 500, days_left: 13, state: "soon" }], rego: null,
  fuel: { fills: [], per_100: null, recent_per_100: null, tanks: 0, price: null }, costs: { last_12: span, years: [{ year: 2026, ...span }] }, work: [], kinds: [{ id: "service", label: "Service" }] };

const show = (el: JSX.Element) => { signIn(); clearResources(); render(<MemoryRouter>{el}</MemoryRouter>); return userEvent.setup(); };

describe("the pages added in 12.66", () => {
  it("shows running costs by kind against last year, asks what a company is for, and adds a bill", async () => {
    const calls = mockFetch({ "/api/v1/costs/company": () => jsonResponse({ ok: true }), "/api/v1/costs/bills": () => jsonResponse({ id: "bill_1" }), "/api/v1/costs": () => jsonResponse(costsBody) });
    const user = show(<CostsScreen />);
    expect(await screen.findByText("$950 less than by this day last year")).toBeInTheDocument();
    await user.click(within(screen.getByRole("group", { name: "What to show" })).getByRole("button", { name: "Power" }));
    expect(screen.getByRole("button", { name: "Dec: $200, $100 last year" })).toBeInTheDocument();
    await user.click(within(screen.getByRole("group", { name: "AGL ENERGY is for" })).getByRole("button", { name: "Gas" }));
    expect(JSON.parse(String(calls.find((c) => c.url.endsWith("/company"))!.init.body))).toEqual({ company: "agl energy", kind: "gas" });
    await user.click(screen.getByRole("button", { name: "Add a bill" }));
    const form = screen.getByRole("form", { name: "Add a bill" });
    expect(within(form).getByRole("button", { name: "Save" })).toBeDisabled();
    await user.type(within(form).getByLabelText("Amount ($)"), "99.5");
    await user.click(within(form).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(screen.queryByRole("form")).toBeNull());
    expect(JSON.parse(String(calls.find((c) => c.url.endsWith("/bills"))!.init.body))).toMatchObject({ kind: "power", amount: 99.5, start: null, end: null });
  });

  it("shows what's due on the car, and keeps a fill-up that's refused", async () => {
    mockFetch({ "/api/v1/car/fills": () => jsonResponse({ detail: "The odometer was already at 34,500 km before then." }, 422), "/api/v1/car": () => jsonResponse(carBody) });
    const user = show(<CarScreen />);
    expect(await screen.findByText(/Next about .* or at 35,000 km/)).toBeInTheDocument();
    expect(screen.getByLabelText("Rego expires")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Add a fill-up" }));
    const form = screen.getByRole("form", { name: "Add a fill-up" });
    await user.type(within(form).getByLabelText("Litres"), "40.5");
    await user.type(within(form).getByLabelText("Cost ($)"), "80");
    await user.click(within(form).getByRole("button", { name: "Save" }));
    expect(await within(form).findByRole("alert")).toHaveTextContent("already at 34,500 km");
    expect(within(form).getByLabelText("Litres")).toHaveValue("40.5");
  });

  it("opens the receipt behind a fill-up or a service, and leaves one without a receipt as text", async () => {
    const fill = { id: "f1", date: "2026-12-17", amount: 65.2, where: "Corner Petrol", litres: 36.2, km: null, full: true, per_100: null, price: 1.8, doc_id: 7 };
    const work = { id: "w1", date: "2026-11-02", km: null, kind: "service", label: "Service", what: "", where: "Sample Garage", amount: 300, doc_id: 8 };
    mockFetch({ "/api/v1/life/documents/": (url: string) => jsonResponse({ id: 7, added_at: "2026-12-17", filename: "", title: "Receipt", kind: "receipt", sender: "", summary: url.endsWith("7") ? "The fuel docket" : "The service invoice",
        due: [], note_title: null, files: [], text: "" }),
      "/api/v1/car": () => jsonResponse({ ...carBody, fuel: { ...carBody.fuel, fills: [fill, { ...fill, id: "f2", where: "Typed Petrol", doc_id: undefined }] }, work: [work] }) });
    const user = show(<CarScreen />);
    await user.click(await screen.findByRole("button", { name: /^Receipt for Corner Petrol/ }));
    const sheet = await screen.findByRole("dialog", { name: "Receipt: Corner Petrol" });
    expect(await within(sheet).findByText("The fuel docket")).toBeInTheDocument();
    await user.click(within(sheet).getByRole("button", { name: "Close" }));
    await user.click(screen.getByRole("button", { name: /^Receipt for Sample Garage/ }));
    expect(await within(await screen.findByRole("dialog", { name: "Receipt: Sample Garage" })).findByText("The service invoice")).toBeInTheDocument();
    expect(screen.getByText(/Typed Petrol/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Receipt for Typed Petrol/ })).toBeNull();
  });

  it("adds km to a fuel receipt from email, and a receipt to a fill-up that was typed", async () => {
    const emailed = { id: "f1", date: "2026-12-17", amount: 65.2, where: "Corner Petrol", litres: null, km: null, full: true, per_100: null, price: null, doc_id: 7 };
    const typed = { id: "f2", date: "2026-12-10", amount: 70, where: "Harbour Fuel", litres: 40, km: 34000, full: true, per_100: null, price: 1.75, maybe: { id: "f3", date: "2026-12-11", vendor: "Harbour Fuel Pty", doc_id: 9 } };
    const calls = mockFetch({ "/api/v1/tax/car/from-email": () => jsonResponse({ added: 0 }), "/api/v1/tax/twice": () => jsonResponse({ ok: true }),
      "/api/v1/car/fills/": () => jsonResponse({ id: "x" }), "/api/v1/car": () => jsonResponse({ ...carBody, fuel: { ...carBody.fuel, fills: [emailed, typed] } }) });
    const sent = (part: string) => calls.filter((c) => c.url.includes(part) && c.init.body).map((c) => JSON.parse(String(c.init.body)));
    const user = show(<CarScreen />);
    await user.click(await screen.findByRole("button", { name: /^Add km to the fill-up on .*17/ }));
    const form = screen.getByRole("form", { name: "Change the fill-up" });
    expect(within(form).getByText("Receipt attached")).toBeInTheDocument();
    await user.type(within(form).getByLabelText("Odometer (km)"), "34500");
    await user.click(within(form).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(sent("/car/fills/f1")).toEqual([{ date: "2026-12-17", litres: null, amount: 65.2, km: 34500, full: true, where: "Corner Petrol", doc_id: 7 }]));

    await user.click(screen.getByRole("button", { name: /^Add its receipt: Harbour Fuel Pty/ }));
    await waitFor(() => expect(sent("/tax/twice")).toEqual([{ keep: "f2", other: "f3", same: true }]));
    await user.click(await screen.findByRole("button", { name: /^Change the fill-up on .*10/ }));
    await user.selectOptions(screen.getByLabelText("Or a receipt already here"), "7");
    await user.click(within(screen.getByRole("form", { name: "Change the fill-up" })).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(sent("/car/fills/f2")[0]).toMatchObject({ date: "2026-12-10", amount: 70, litres: 40, km: 34000, doc_id: 7 }));
  });

  it("fills in a new fill-up from a receipt already here", async () => {
    const emailed = { id: "f1", date: "2026-12-17", amount: 65.2, where: "Corner Petrol", litres: null, km: null, full: true, per_100: null, price: null, doc_id: 7 };
    mockFetch({ "/api/v1/tax/car/from-email": () => jsonResponse({ added: 0 }), "/api/v1/car": () => jsonResponse({ ...carBody, fuel: { ...carBody.fuel, fills: [emailed] } }) });
    const user = show(<CarScreen />);
    await user.click(await screen.findByRole("button", { name: "Add a fill-up" }));
    const form = within(screen.getByRole("form", { name: "Add a fill-up" }));
    expect(form.getByRole("button", { name: "Save" })).toBeDisabled();
    await user.selectOptions(screen.getByLabelText("Or a receipt already here"), "7");
    expect(form.getByLabelText("Date")).toHaveValue("2026-12-17");
    expect(form.getByLabelText("Cost ($)")).toHaveValue("65.2");
    expect(form.getByRole("button", { name: "Save" })).toBeEnabled();
  });

  it("shows the year with only what there is, and saves it to Siris", async () => {
    const blank = { health: null, training: null, money: null, walks: null, goals: null, work: null, habits: null, trips: null, home: null };
    const calls = mockFetch({ "/api/v1/year-review/2026/save": () => jsonResponse({ saved_as: "2026 in Review", saved_at: "2026-12-21T10:00" }),
      "/api/v1/year-review": () => jsonResponse({ year: 2026, today: "2026-12-21", so_far: true, years: [2026], saved_at: null, saved_as: null, ...blank, goals: [{ title: "Run a half", percent: 100, state: "done" }, { title: "Read", percent: null, state: "unknown" }] }) });
    const user = show(<YearReviewScreen />);
    expect(await screen.findByText("1 of 2")).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Money" })).toBeNull();
    await user.click(screen.getByRole("button", { name: "Save it now" }));
    expect(await screen.findByText('Saved in Siris as "2026 in Review".')).toBeInTheDocument();
    expect(calls.some((c) => c.url.endsWith("/2026/save") && c.init.method === "POST")).toBe(true);
  });

  it("puts only the ticked symptoms in the GP's report", async () => {
    URL.createObjectURL = vi.fn(() => "blob:pdf");
    const note = (id: number, kind: string, text: string, ticked: boolean) => ({ id, day: "2026-12-01", kind, text, ticked });
    const calls = mockFetch({ "/api/v1/health/gp-report?": () => jsonResponse({ start: "2026-09-23", end: "2026-12-21", days: 90, rows: [], workouts: 0, notes_from: "2026-09-23", notes: [note(1, "symptom", "Headache", true), note(2, "feeling", "Flat", false), note(3, "medication", "Ibuprofen", true)] }),
      "/api/v1/health/gp-report": () => new Response("%PDF", { headers: { "content-type": "application/pdf" } }) });
    const user = show(<GpReportCard />);
    await user.click(screen.getByRole("button", { name: "Make one" }));
    await user.click(await screen.findByRole("checkbox", { name: /Ibuprofen/ }));
    await user.click(screen.getByRole("button", { name: "Get the PDF" }));
    expect(await screen.findByText(/Read it before you send it/)).toBeInTheDocument();
    expect(JSON.parse(String(calls.find((c) => c.init.method === "POST")!.init.body)).notes).toEqual([1]);
  });
});
