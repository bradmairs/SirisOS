import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { clearResources } from "../api/resource";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { HabitsView } from "./HealthMind";

afterEach(() => { clearResources(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

const habit = { id: "h1", name: "No phone in bed", created: "2026-11-20", streak: 29, best: 29, today: false, rate: 100, days: [], month: [], goal_days: 30, to_go: 1 };
const won = { id: "h1", name: "No phone in bed", on: "2026-12-18", streak: 30, goal: 30, auto: true, days_done: 30, current: true };

describe("Habits close out (12.45)", () => {
  it("shows what's left, closes out on the last tick, and keeps it in a collapsed Achieved list", async () => {
    signIn();
    const calls = mockFetch({
      "/api/v1/mind/habits/h1/check": () => jsonResponse({ habits: [], achieved: [won] }),
      "/api/v1/mind/habits/h1": () => jsonResponse({ habits: [{ ...habit, streak: 30, goal_days: null, to_go: null }], stopped: [], achieved: [{ ...won, current: false }] }),
      "/api/v1/mind/habits": () => jsonResponse({ habits: [habit], stopped: [], achieved: [] }),
    });
    const user = userEvent.setup();
    render(<MemoryRouter><HabitsView /></MemoryRouter>);
    expect(await screen.findByText(/29-day streak · 1 to go/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "No phone in bed: done today" }));
    expect(await screen.findByText(/Achieved: No phone in bed: 30 days in a row/)).toBeInTheDocument();
    expect(screen.queryByRole("list", { name: "Achieved habits" })).toBeNull();  // collapsed
    await user.click(screen.getByRole("button", { name: /Achieved \(1\)/ }));
    expect(screen.getByText(/30 days in a row \(goal 30 days in a row\)/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Keep going" }));
    const back = calls.find((c) => c.url.endsWith("/habits/h1") && c.init.method === "PATCH");
    expect(JSON.parse(String(back?.init.body))).toEqual({ archived: false });
  });
});
