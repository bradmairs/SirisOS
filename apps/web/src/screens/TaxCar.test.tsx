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
};

afterEach(() => clearResources());

describe("SirisOS 12.33.0: the car logbook", () => {
  it("shows the work use and likely deduction, logs a trip, and keeps each year", async () => {
    signIn();
    const calls = mockFetch({ "/api/v1/tax/car/trips": () => jsonResponse({ id: "trip_2" }), "/api/v1/tax/car": () => jsonResponse(YEAR) });
    const user = userEvent.setup();
    render(<MemoryRouter initialEntries={["/tax/car"]}><TaxCarScreen /></MemoryRouter>);
    expect(await screen.findByLabelText("Work use")).toHaveTextContent("40%");
    expect(screen.getByLabelText("Likely deduction")).toHaveTextContent("$200.96");
    expect(screen.getByText(/no amount yet/)).toBeInTheDocument();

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
