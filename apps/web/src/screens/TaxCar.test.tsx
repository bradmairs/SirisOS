import { afterEach, describe, expect, it } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { clearResources } from "../api/resource";
import type { CarYear } from "../api/tax";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { TaxCarScreen } from "./TaxCar";

const YEAR: CarYear = {
  fy: 2027, label: "2026-27", total_km: 1000, work_km: 400, private_km: 600, work_pct: 40, trips: 2, spent: 502.4, deduction: 200.96,
  opening_km: 50000, opening_from: "set", opening_set: 50000, latest_km: 51000, work_days: 2, first_trip: "2026-08-04", last_trip: "2026-08-11",
  by_kind: [{ kind: "fuel", label: "Fuel and oil", count: 1, spent: 92.4, deduction: 36.96 }, { kind: "service", label: "Servicing and repairs", count: 1, spent: 410, deduction: 164 }],
  expenses: [
    { id: "car_1", date: "2026-08-04", vendor: "Ampol", description: "Tax invoice", kind: "fuel", amount: 92.4, doc_id: 21, has_receipt: true, source: "auto" },
    { id: "car_2", date: "2026-10-01", vendor: "Supercheap Auto", description: "Order 551", kind: "parts", amount: null, doc_id: 23, has_receipt: true, source: "auto" },
  ],
  trip_list: [{ id: "trip_1", date: "2026-08-11", start_km: 50500, end_km: 50700, km: 200, destination: "Shepparton", purpose: "GVW secondment" }],
  readings: [], no_amount: ["car_2"], checks: [{ level: "warn", text: "1 receipt from email with no amount found" }],
  years: [2027, 2026], defaults: { destination: "Shepparton", purpose: "Work trip to Shepparton (GVW secondment)" },
  history: [
    { fy: 2027, label: "2026-27", total_km: 1000, work_km: 400, private_km: 600, work_pct: 40, trips: 2, spent: 502.4, deduction: 200.96 },
    { fy: 2026, label: "2025-26", total_km: 12000, work_km: 4200, private_km: 7800, work_pct: 35, trips: 30, spent: 4100, deduction: 1435 },
  ],
  kinds: [{ id: "fuel", label: "Fuel and oil", hint: "Petrol" }, { id: "service", label: "Servicing and repairs", hint: "A service" }, { id: "parts", label: "Parts and tyres", hint: "Parts" }],
  email_problem: null, from_email_now: 0,
  regular: [], all_regular: [], regular_to_come: 0, year_estimate: 502.4, deduction_by_june: 200.96, tax_rate: 32, tax_back: 64.31, tax_back_by_june: 64.31, to_check: [],
  every: [{ id: "month", label: "Every month" }, { id: "year", label: "Every year" }],
};

afterEach(() => clearResources());

describe("SirisOS 12.33.0: the car logbook", () => {
  it("shows the work use and likely deduction, logs a trip, and keeps each year", async () => {
    signIn();
    const calls = mockFetch({ "/api/v1/tax/car/trips": () => jsonResponse({ id: "trip_2" }), "/api/v1/tax/car": () => jsonResponse(YEAR) });
    const user = userEvent.setup();
    render(<MemoryRouter initialEntries={["/tax/car"]}><TaxCarScreen /></MemoryRouter>);
    expect(await screen.findByLabelText("Work use")).toHaveTextContent("40%");
    expect(screen.getByLabelText("Deduction")).toHaveTextContent("$200.96");
    expect(screen.getByLabelText("Likely tax back")).toHaveTextContent("$64.31");  // 12.34.1: the deduction at 32%
    expect(screen.getByRole("button", { name: /Marginal tax rate 32%/ })).toBeInTheDocument();
    expect(screen.getByText("No price")).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: /^Receipt for / })).toHaveLength(2);   // a button on every row with one
    await user.click(screen.getByRole("button", { name: /^Receipt for Ampol/ }));
    await user.click(within(await screen.findByRole("dialog", { name: "Receipt: Ampol" })).getByRole("button", { name: "Close" }));
    await user.click(screen.getByRole("button", { name: /^Add litres and km: Ampol/ }));   // km on an emailed fuel receipt
    expect(within(screen.getByRole("form", { name: "Change the fill-up" })).getByText("Receipt attached")).toBeInTheDocument();
    await user.click(within(screen.getByRole("form", { name: "Change the fill-up" })).getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("button", { name: /litres and km: Supercheap/ })).toBeNull();
    await user.click(screen.getByText("Supercheap Auto"));   // tap a receipt to see it, then its details
    await user.click(within(await screen.findByRole("dialog", { name: "Receipt: Supercheap Auto" })).getByRole("button", { name: "Edit details" }));
    expect(screen.getByRole("form", { name: "Change the car receipt" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Supercheap Auto/, expanded: true }));

    const log = screen.getByRole("region", { name: "Log a work trip" });
    expect(within(log).getByRole("textbox", { name: "Where" })).toHaveValue("Shepparton");
    await user.type(within(log).getByRole("textbox", { name: "Start km" }), "51000");
    await user.type(within(log).getByRole("textbox", { name: "End km" }), "51195.5");
    expect(within(log).getByLabelText("Trip distance")).toHaveTextContent("195.5 km");
    await user.click(within(log).getByRole("button", { name: "Log the trip" }));
    await waitFor(() => expect(calls.some((c) => c.url === "/api/v1/tax/car/trips")).toBe(true));
    const body = JSON.parse(String(calls.find((c) => c.url === "/api/v1/tax/car/trips")!.init.body));
    expect(body).toMatchObject({ start_km: 51000, end_km: 51195.5, destination: "Shepparton", purpose: "Work trip to Shepparton (GVW secondment)" });

    const years = screen.getByRole("region", { name: "Each year" });
    expect(within(years).getByText("2025-26")).toBeInTheDocument();
    expect(within(years).getByText("35%")).toBeInTheDocument();
    expect(within(years).getByText("$1,435.00")).toBeInTheDocument();
  });
});

describe("SirisOS 12.33.1: importing a logbook", () => {
  it("sends the CSV and says what it added", async () => {
    signIn();
    const calls = mockFetch({
      "/api/v1/tax/car/trips/import": () => jsonResponse({ added: 37, skipped: 0, problems: ["Row 9: A date SirisOS can't read: 'x'."], too_many: false }),
      "/api/v1/tax/car": () => jsonResponse({ ...YEAR, trip_list: [] }),
    });
    const user = userEvent.setup();
    render(<MemoryRouter><TaxCarScreen /></MemoryRouter>);
    const trips = await screen.findByRole("region", { name: "Work trips" });
    expect(within(trips).getByText(/myDeductions/)).toBeInTheDocument();
    const file = new File(["Date,km,purpose\n2026-07-01,199,GVW\n"], "logbook.csv", { type: "text/csv" });
    await user.upload(within(trips).getByLabelText("Logbook CSV"), file);
    expect(await within(trips).findByRole("status")).toHaveTextContent("Added 37 trips, 1 couldn't be read.");
    expect(within(trips).getByText(/Row 9/)).toBeInTheDocument();
    const body = JSON.parse(String(calls.find((c) => c.url === "/api/v1/tax/car/trips/import")!.init.body));
    expect(body.csv).toContain("2026-07-01,199,GVW");
  });
});

describe("SirisOS 12.34.0: receipts read by SirisAI, and regular costs", () => {
  it("uploads several receipts one after another and says what each was", async () => {
    signIn();
    let n = 0;
    const calls = mockFetch({
      "/api/v1/tax/car/expenses/read": () => {
        n += 1;
        return n === 1
          ? jsonResponse({ expense: { ...YEAR.expenses[0], id: "car_9", source: "upload", check: true, amount: 99.4, date: "2026-09-03" }, read: { missing: [] }, same_as: null })
          : jsonResponse({ detail: "SirisAI: The file is empty." }, 422);
      },
      "/api/v1/tax/car": () => jsonResponse({ ...YEAR, expenses: [{ ...YEAR.expenses[0], source: "upload", check: true, note: "52.31 L" }] }),
    });
    const user = userEvent.setup();
    render(<MemoryRouter><TaxCarScreen /></MemoryRouter>);
    const card = await screen.findByRole("region", { name: "Car receipts" });
    expect(within(card).getByText("Check")).toBeInTheDocument();
    expect(within(card).getByText(/read by SirisAI · 52.31 L/)).toBeInTheDocument();
    await user.upload(within(card).getByLabelText("Receipt photos or PDFs"), [
      new File(["x"], "fuel.jpg", { type: "image/jpeg" }), new File([""], "blank.jpg", { type: "image/jpeg" }),
    ]);
    expect(await within(card).findByText("Read 1 of 2. Check each one below.")).toBeInTheDocument();
    const read = within(card).getByRole("list", { name: "What was read" });
    expect(read).toHaveTextContent("fuel.jpg: Ampol, $99.40, 2026-09-03");
    expect(read).toHaveTextContent("blank.jpg: SirisAI: The file is empty.");
    expect(calls.filter((c) => c.url === "/api/v1/tax/car/expenses/read")).toHaveLength(2);
    await user.click(within(card).getByRole("button", { name: "Ampol looks right" }));
    await waitFor(() => expect(calls.some((c) => c.url === "/api/v1/tax/car/expenses/car_1" && c.init.method === "PUT")).toBe(true));
  });

  it("adds a regular cost and shows this year's share and the estimate to 30 June", async () => {
    signIn();
    const reg = { id: "reg_1", name: "RACV car insurance", kind: "insurance" as const, amount: 80, every: "month" as const, start: "2026-01-15", end: null };
    const calls = mockFetch({
      "/api/v1/tax/car/regular": () => jsonResponse(reg),
      "/api/v1/tax/car": () => jsonResponse({ ...YEAR, all_regular: [reg], regular: [{ ...reg, times: 5, so_far: 400, to_come: 7, year_total: 960 }],
        year_estimate: 1462.4, deduction_by_june: 584.96, tax_back_by_june: 187.19 }),
    });
    const user = userEvent.setup();
    render(<MemoryRouter><TaxCarScreen /></MemoryRouter>);
    const card = await screen.findByRole("region", { name: "Regular costs" });
    expect(within(card).getByText("$80.00 every month")).toBeInTheDocument();
    expect(within(card).getByText(/\$400.00 so far \(5×\), \$960.00 by 30 June/)).toBeInTheDocument();
    expect(screen.getByLabelText("Tax back by 30 June")).toHaveTextContent("$187.19");
    await user.click(within(card).getByRole("button", { name: "Add" }));
    await user.type(within(card).getByRole("textbox", { name: "Name" }), "VicRoads rego");
    await user.selectOptions(within(card).getByRole("combobox", { name: "Kind" }), "fuel");
    await user.type(within(card).getByRole("textbox", { name: "Each time" }), "880");
    await user.selectOptions(within(card).getByRole("combobox", { name: "How often" }), "year");
    await user.click(within(card).getByRole("button", { name: "Add it" }));
    await waitFor(() => expect(calls.some((c) => c.url === "/api/v1/tax/car/regular")).toBe(true));
    const body = JSON.parse(String(calls.find((c) => c.url === "/api/v1/tax/car/regular")!.init.body));
    expect(body).toMatchObject({ name: "VicRoads rego", amount: 880, every: "year" });
  });
});

describe("SirisOS 12.42.0: changing the logbook", () => {
  it("changes a trip's date and end reading, and a reading's km", async () => {
    signIn();
    const calls = mockFetch({
      "/api/v1/tax/car/trips/trip_1": () => jsonResponse({ id: "trip_1" }),
      "/api/v1/tax/car/readings/odo_1": () => jsonResponse({ id: "odo_1" }),
      "/api/v1/tax/car": () => jsonResponse({ ...YEAR, readings: [{ id: "odo_1", date: "2026-09-01", km: 51000 }] }),
    });
    const user = userEvent.setup();
    render(<MemoryRouter><TaxCarScreen /></MemoryRouter>);
    await user.click(await screen.findByRole("button", { name: "Change the trip on 2026-08-11" }));
    const form = screen.getByRole("form", { name: "Change the trip on 2026-08-11" });
    const date = within(form).getByLabelText("Trip date");
    await user.clear(date);
    await user.type(date, "2026-08-12");
    const end = within(form).getByLabelText("End km");
    await user.clear(end);
    await user.type(end, "50750");
    await user.click(within(form).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(calls.some((c) => c.url === "/api/v1/tax/car/trips/trip_1" && c.init.method === "PUT")).toBe(true));
    const body = JSON.parse(String(calls.find((c) => c.url === "/api/v1/tax/car/trips/trip_1")!.init.body));
    expect(body).toMatchObject({ date: "2026-08-12", start_km: 50500, end_km: 50750 });

    await user.click(screen.getByRole("button", { name: "Change the reading of 51000 km" }));
    const km = screen.getByLabelText("Reading km");
    await user.clear(km);
    await user.type(km, "51100");
    await user.click(within(screen.getByRole("form", { name: "Change the reading" })).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(calls.some((c) => c.url === "/api/v1/tax/car/readings/odo_1" && String(c.init.body).includes("51100"))).toBe(true));
  });

  it("shows parking in full, apart from the deduction", async () => {
    signIn();
    mockFetch({ "/api/v1/tax/car": () => jsonResponse({ ...YEAR, parking: { count: 1, spent: 9, to_come: 0 }, kinds: [...YEAR.kinds, { id: "parking", label: "Parking and tolls", hint: "" }],
      expenses: [{ id: "car_9", date: "2026-12-09", vendor: "Care Park", description: "Parking", kind: "parking", amount: 9, doc_id: 40, has_receipt: true, source: "photo" }] }) });
    render(<MemoryRouter initialEntries={["/tax/car"]}><TaxCarScreen /></MemoryRouter>);
    expect(within(await screen.findByRole("list", { name: "Parking and tolls" })).getByText("$9.00")).toBeInTheDocument();
    const row = screen.getByRole("button", { name: /^Care Park/ });
    expect(row).toHaveTextContent("$9.00");
    expect(row).not.toHaveTextContent("→");
    expect(row).toHaveTextContent("Parking and tolls · from your photos");
    expect(screen.getByLabelText("Deduction")).toHaveTextContent("$200.96");
  });
});
