import { beforeEach, describe, expect, it } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import type { Health, SleepPlan } from "../api/health";
import { SleepFactorsCard, SleepHomeCard, SleepPlanCard, restedDue, time12 } from "./SleepPlan";
import { leadFirst } from "./SmartCards";

const plan: SleepPlan = {
  on: true, target_h: 8, wake: "06:15", wake_set: false, goal_bed: "22:00", bed: "22:30", at_goal: false, step_min: 15, made_needed: 5,
  week: { start: "2027-01-04", made: 3, nights: 4, average_h: 7.4 }, history: [],
  month: { average_h: 7.1, nights: 28, at_target: 6 }, caffeine_by: "14:30", caffeine_text: "Last coffee by 14:30, 8 hours before lights out.",
  rested: { average_pct: 64, ratings: 12, today: null },
  factors: { text: "", clearest: [], factors: [
    { factor: "a drink", evenings: 6, others: 20, sleep_diff_h: -0.5, readiness_diff: -6, rested_diff: -15, weight: 2.1, text: "After a drink you slept 30 minutes less", costs: true },
    { factor: "a mindful session", evenings: 5, others: 21, sleep_diff_h: 0.3, readiness_diff: null, rested_diff: null, weight: 1.2, text: "After a mindful session you slept 18 minutes more", costs: false },
  ] },
  gp: null, text: "Lights out 22:30 this week, on the way to 22:00.",
};
const h = { sleep_plan: plan } as unknown as Health;

describe("The 8-hour sleep plan (12.44)", () => {
  beforeEach(() => { localStorage.clear(); signIn(); });

  it("reads times as a clock", () => {
    expect(time12("22:15")).toBe("10:15 pm");
    expect(time12("06:05")).toBe("6:05 am");
  });

  it("shows tonight's lights out and the next step", () => {
    render(<MemoryRouter><SleepPlanCard h={h} /></MemoryRouter>);
    expect(screen.getByText("10:30 pm")).toBeTruthy();
    expect(screen.getByText("2:30 pm")).toBeTruthy();
    expect(screen.getByText(/2 more nights in bed by 10:30 pm this week moves it to 10:15 pm next week\. 2 steps to 10:00 pm\./)).toBeTruthy();
  });

  it("lists what's costing sleep apart from what helps, as patterns", () => {
    render(<SleepFactorsCard h={h} />);
    expect(screen.getByText(/After a drink you slept 30 minutes less/)).toBeTruthy();
    expect(screen.getByText(/What helps/)).toBeTruthy();
    expect(screen.getByText(/not proof of cause/)).toBeTruthy();
  });

  it("asks how rested you feel on Home in the morning and sends the tap", async () => {
    const calls = mockFetch({
      "/api/v1/health/rested": () => jsonResponse({ date: "2027-01-05", rating: 4, pct: 80 }),
      "/api/v1/health": () => jsonResponse({ ...h, available: true }),
    });
    render(<MemoryRouter><SleepHomeCard now={new Date(2027, 0, 5, 7, 30)} /></MemoryRouter>);
    await userEvent.click(await screen.findByRole("button", { name: /4 · Rested/ }));
    await waitFor(() => expect(screen.getByText(/80% today/)).toBeTruthy());
    const sent = calls.find((c) => c.url.includes("/api/v1/health/rested"));
    expect(JSON.parse(String(sent?.init.body))).toEqual({ rating: 4 });
  });

  it("shows the caffeine cut-off on Home in the afternoon, and nothing after it", async () => {
    mockFetch({ "/api/v1/health": () => jsonResponse({ ...h, available: true }) });
    const { unmount } = render(<MemoryRouter><SleepHomeCard now={new Date(2027, 0, 5, 13, 0)} /></MemoryRouter>);
    expect(await screen.findByText("Last coffee by 2:30 pm")).toBeTruthy();
    unmount();
    localStorage.clear(); signIn();
    const { container } = render(<MemoryRouter><SleepHomeCard now={new Date(2027, 0, 5, 15, 0)} /></MemoryRouter>);
    await new Promise((r) => setTimeout(r, 50));
    expect(container.textContent).toBe("");
  });

  it("puts the morning's \"how rested?\" first on Home until it's answered (12.46.1)", () => {
    const morning = new Date(2027, 0, 5, 7, 30);
    expect(restedDue(h, morning)).toBe(true);
    expect(restedDue(h, new Date(2027, 0, 5, 12, 30))).toBe(false);                                   // the afternoon
    expect(restedDue({ sleep_plan: { ...plan, rested: { ...plan.rested, today: 4 } } } as unknown as Health, morning)).toBe(false);  // answered
    expect(restedDue({ sleep_plan: null } as unknown as Health, morning)).toBe(false);                 // the plan is off
    const today = [{ id: "plan" }, { id: "pay-day" }, { id: "sleep-plan" }];
    expect(leadFirst(today, restedDue(h, morning) ? ["sleep-plan"] : []).map((s) => s.id)).toEqual(["sleep-plan", "plan", "pay-day"]);
  });
});
