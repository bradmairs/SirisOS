import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { clearResources } from "../api/resource";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { HotDayCard } from "./Routines";

const PLAN = { date: "2026-12-26", tomorrow: true, high_c: 39, low_c: 18, close_by: "08:00", open_from: "21:00", plants: ["Lemon tree", "Rose"], text: [], run: { start: "05:00", end: "07:00", temp_c: 19, skip: false } };
const show = (plan: object | null) => { const calls = mockFetch({ "/api/v1/hot-day": () => jsonResponse({ settings: { on: true, hot_c: 35 }, plan }) }); render(<MemoryRouter><HotDayCard /></MemoryRouter>); return calls; };

describe("Hot day plan", () => {
  beforeEach(() => { signIn(); vi.useFakeTimers({ toFake: ["Date"], now: new Date("2026-12-25T18:00:00") }); });
  afterEach(() => { vi.useRealTimers(); clearResources(); localStorage.clear(); });

  it("says what to do the evening before", async () => {
    show(PLAN);
    expect(await screen.findByText("39° tomorrow")).toBeTruthy();
    expect(screen.getByText(/blinds by 8am. Open up again from 9pm/)).toBeTruthy();
    expect(screen.getByText("Lemon tree, Rose")).toBeTruthy();
    expect(screen.getByText(/5am to 7am, up to 19°/)).toBeTruthy();
  });

  it("isn't there on any other day, or once the day has gone", async () => {
    const calls = show(null);
    await waitFor(() => expect(calls.length).toBe(1));
    expect(screen.queryByLabelText("Hot day plan")).toBeNull();
    clearResources();
    const again = show({ ...PLAN, date: "2026-12-24" });
    await waitFor(() => expect(again.length).toBe(1));
    expect(screen.queryByLabelText("Hot day plan")).toBeNull();
  });
});
