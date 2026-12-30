import { beforeEach, describe, expect, it } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import type { Health } from "../api/health";
import { moodFigure } from "../api/goals";
import { GoalsCard } from "./Goals";
import { RestedCard } from "./SleepPlan";

const mood = { id: "m", title: "Average mood of Slightly Pleasant", kind: "mood_avg", target: 0.143, unit: "", progress: 0, done: false, notes: "", value: 0.08, percent: 94,
  state: "behind", source: "Mood, average", category: "health", value_word: "Neutral", target_word: "Slightly pleasant", days_logged: 12 };
const year = { year: 2027, today: "2027-01-20", through_year: 5, set_them: false, goals: [mood], measures: [], categories: [{ id: "health", label: "Health", goals: 1, done: 0, behind: 1 }] };

describe("A mood goal, and the year's rested average", () => {
  beforeEach(() => { localStorage.clear(); signIn(); });

  it("says the mood in Apple's words", () => {
    expect(moodFigure({ ...mood })).toBe("Neutral (+0.08), goal Slightly pleasant or better");
    expect(moodFigure({ ...mood, value: null, value_word: null })).toBe("No mood logged yet, goal Slightly pleasant or better");
    expect(moodFigure({ kind: "rested_avg", value: 70 })).toBeNull();
  });

  it("shows on Your year, and its target is changed by picking a mood", async () => {
    const calls = mockFetch({ "/api/v1/goals": () => jsonResponse(year) });
    render(<MemoryRouter><GoalsCard thisYear={2027} /></MemoryRouter>);
    expect(await screen.findByText("Neutral (+0.08), goal Slightly pleasant or better")).toBeTruthy();
    expect(screen.getByText(/12 days/)).toBeTruthy();
    expect(screen.queryByTitle("Where you'd be at an even pace")).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: /^Edit/ }));
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Target" }), "Pleasant or better");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(calls.some((c) => c.init.method === "PATCH" && JSON.parse(String(c.init.body)).target === 0.43)).toBe(true));
  });

  it("puts the year's average on How rested you feel, beside the 30-day one", async () => {
    mockFetch({ "/api/v1/health/rested/year": () => jsonResponse({ year: 2027, available: true, average_pct: 72.4, mornings: 18, goal_pct: 70 }) });
    render(<MemoryRouter><RestedCard h={{ sleep_plan: { rested: { average_pct: 64, ratings: 12, today: null } } } as unknown as Health} /></MemoryRouter>);
    expect(await screen.findByText("72.4%")).toBeTruthy();
    expect(screen.getByText("2027 average (18 mornings)")).toBeTruthy();
    expect(screen.getByText("64%")).toBeTruthy();
    expect(screen.getByText("70%")).toBeTruthy();
    expect(screen.getByText("30-day average (12 mornings)")).toBeTruthy();
  });
});
