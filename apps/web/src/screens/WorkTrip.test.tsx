import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { clearResources } from "../api/resource";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { TripDays, WorkTripCard } from "./WorkTrip";

const DAYS = [{ day: 2, name: "Wednesday", start: "06:00", end: "20:00" }, { day: 3, name: "Thursday", start: "08:00", end: "19:00" }];
const O = "/api/v1/tax/car/odometer";

afterEach(() => { vi.unstubAllGlobals(); localStorage.clear(); });

describe("12.41.0 work trip odometer", () => {
  it("asks for the start reading, then for the end, and logs the trip", async () => {
    signIn();
    let state: Record<string, unknown> = { ask: { kind: "start", date: "2026-12-23", time: "06:00", last_km: 80900, destination: "Shepparton" }, open: null, days: DAYS, today: "2026-12-23" };
    const calls = mockFetch({
      [`${O}/start`]: () => { state = { ...state, ask: null, open: { date: "2026-12-23", start_km: 81000, destination: "Shepparton", purpose: "" } }; return jsonResponse(state); },
      [`${O}/end`]: () => jsonResponse({ ...state, ask: null, open: null, trip: { id: "t", date: "2026-12-23", start_km: 81000, end_km: 81384, km: 384, destination: "Shepparton" } }),
      [O]: () => jsonResponse(state),
    });
    const user = userEvent.setup();
    const { unmount } = render(<MemoryRouter><WorkTripCard /></MemoryRouter>);
    expect(await screen.findByText("Start of your work trip")).toBeInTheDocument();
    expect(screen.getByText(/to Shepparton/)).toBeInTheDocument();
    await user.type(screen.getByLabelText("Start km"), "81,000");
    await user.click(screen.getByRole("button", { name: "Start trip" }));
    await waitFor(() => expect(calls.some((c) => c.url.endsWith("/odometer/start") && String(c.init.body).includes("81000"))).toBe(true));
    unmount();
    state = { ...state, ask: { kind: "end", date: "2026-12-23", time: "20:00", start_km: 81000 } };
    clearResources();
    render(<MemoryRouter><WorkTripCard /></MemoryRouter>);
    expect(await screen.findByText("End of your work trip")).toBeInTheDocument();
    expect(screen.getByText(/Started at 81,000 km/)).toBeInTheDocument();
    await user.type(screen.getByLabelText("End km"), "81384");
    await user.click(screen.getByRole("button", { name: "Finish trip" }));
    expect(await screen.findByText(/Logged: 384 km to Shepparton/)).toBeInTheDocument();
  });

  it("stays off Home when nothing's due, and lists the days on the Car page", async () => {
    signIn();
    mockFetch({ [O]: () => jsonResponse({ ask: null, open: null, days: DAYS, today: "2026-12-22" }) });
    const { container } = render(<MemoryRouter><WorkTripCard /><TripDays /></MemoryRouter>);
    expect(await screen.findByText(/Wednesday: 6 am and 8 pm · Thursday: 8 am and 7 pm/)).toBeInTheDocument();
    expect(container.querySelector('[aria-label="Work trip odometer"]')).toBeNull();
  });
});

describe("12.42.0 changing the start reading", () => {
  it("fixes the start km of a trip under way", async () => {
    signIn();
    const state = { ask: null, open: { date: "2026-12-23", start_km: 81000, destination: "Shepparton", purpose: "" }, days: DAYS, today: "2026-12-23" };
    const calls = mockFetch({ [O]: (_u, init) => jsonResponse(init.method === "PUT" ? { ...state, open: { ...state.open, start_km: 81050 } } : state) });
    const user = userEvent.setup();
    render(<MemoryRouter><WorkTripCard always /></MemoryRouter>);
    await user.click(await screen.findByRole("button", { name: "Change the start reading" }));
    const field = screen.getByLabelText("Start reading km");
    await user.clear(field);
    await user.type(field, "81050");
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(calls.some((c) => c.init.method === "PUT" && String(c.init.body).includes("81050"))).toBe(true));
  });
});
