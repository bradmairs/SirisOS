import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { clearResources } from "../api/resource";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { GoalsCard } from "./Health";
import { FitnessWidget } from "./FitnessWidget";

afterEach(() => { clearResources(); vi.restoreAllMocks(); vi.unstubAllGlobals(); localStorage.clear(); });

describe("SirisOS 12.20: removing a running goal", () => {
  it("removes a health goal after asking", async () => {
    signIn();
    let goals = [{ goal_id: 7, title: "1,000 km run by 2026-12-31", metric: "running_km", target: 1000, done: 820, percent: 82, on_pace: false, needed_per_week: 45 }];
    const calls = mockFetch({
      "/api/v1/health/goals/7": () => { goals = []; return jsonResponse({ removed: 7 }); },
      "/api/v1/health/goals": () => jsonResponse({ goals }),
    });
    vi.stubGlobal("confirm", vi.fn(() => true));
    render(<MemoryRouter><GoalsCard /></MemoryRouter>);
    await userEvent.click(await screen.findByRole("button", { name: "Remove goal: 1,000 km run by 2026-12-31" }));
    await waitFor(() => expect(calls.some((c) => c.url.endsWith("/api/v1/health/goals/7") && c.init.method === "DELETE")).toBe(true));
    expect(await screen.findByText(/No goals yet/)).toBeInTheDocument();
  });

  it("removes the weekly running goal with its own button", async () => {
    signIn();
    let goal: number | null = 25;
    const calls = mockFetch({
      "/api/v1/fitness/goal": (_u, init) => { goal = JSON.parse(String(init.body)).weekly_km; return jsonResponse({ ok: true }); },
      "/api/v1/fitness": () => jsonResponse({ available: true, km: 12, goal_km: goal, runs: 2, exercise_minutes: 90, steps_avg: 8000,
        days: [{ date: "2026-12-01", km: 6, exercise: 40, future: false }] }),
    });
    render(<MemoryRouter><FitnessWidget /></MemoryRouter>);
    expect(await screen.findByText("of 25 km this week")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Goal" }));
    await userEvent.click(screen.getByRole("button", { name: "Remove goal" }));
    await waitFor(() => expect(calls.some((c) => c.url.endsWith("/api/v1/fitness/goal"))).toBe(true));
    expect(goal).toBeNull();
    expect(await screen.findByText("km this week")).toBeInTheDocument();
  });
});
