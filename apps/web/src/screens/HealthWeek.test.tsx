import { beforeEach, describe, expect, it } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { clearResources } from "../api/resource";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { WeekTogetherCard } from "./HealthWeek";

const WEEK = {
  available: true, compared: true, ask: false, today: "2026-12-23", from: "2026-12-17",
  recovery: { value: 78, before: 77, change: 1, direction: "steady", points: [70, 74, null, 77, 78, 76, 77, 78] },
  training: { sessions: 4, value: 62, before: 60, change_pct: 3, direction: "steady", points: [50, 55, 60, 60, 61, 59, 60, 62],
    lifts: { change_pct: 3.2, exercises: 6, direction: "up", best: { name: "Bench press", change_pct: 5 } } },
  sleep: { value: 7.25, before: 7.75, change: -0.5, direction: "down", target: 7.5, points: [7.5, 7.7, 7.7, 7.8, 7.7, 7.8, 7.7, 7.25] },
  body: [{ part: "waist", label: "Waist", unit: "cm", date: "2026-12-21", value: 82.5, before: 84, since: "2026-11-23", change: -1.5, direction: "down" },
    { part: "left_arm", label: "Left arm", unit: "cm", date: "2026-12-21", value: 36, before: 35.8, since: "2026-11-23", change: 0.2, direction: "steady" }],
  notes: [{ key: "waist-lifts", text: "Your waist is down 1.5 cm while your lifts are up about 3.2%.", good: true }],
};
const show = (week: unknown) => {
  const calls = mockFetch({ "/api/v1/health/week": () => jsonResponse(week) });
  return { calls, ...render(<MemoryRouter><WeekTogetherCard /></MemoryRouter>) };
};

describe("Your week, together", () => {
  beforeEach(() => { signIn(); clearResources(); });

  it("shows the four side by side, and what stands out", async () => {
    show(WEEK);
    const card = await screen.findByRole("region", { name: "Your week, together" });
    expect(within(card).getByText(/waist is down 1.5 cm while your lifts are up/)).toBeInTheDocument();
    expect(within(card).getByRole("group", { name: "Recovery" })).toHaveTextContent("78steady, usually 77");
    expect(within(card).getByRole("group", { name: "Training" })).toHaveTextContent("4 workouts, 62 setssteady, usually 60 sets · lifts up 3.2% this month");
    expect(within(card).getByRole("group", { name: "Sleep" })).toHaveTextContent("7h 15m▼ usually 7h 45m · target 7h 30m");
    expect(within(card).getByRole("group", { name: "Waist" })).toHaveTextContent("82.5 cm▼ 1.5 cm since 23 Nov");
    expect(within(card).queryByRole("group", { name: "Left arm" })).toBeNull();  // steady, so left out
    expect(within(card).queryByRole("link", { name: /Ask SirisAI/ })).toBeNull();
  });

  it("offers SirisAI once it can answer, without putting the figures in the question", async () => {
    show({ ...WEEK, ask: true });
    const to = (await screen.findByRole("link", { name: /Ask SirisAI/ })).getAttribute("href")!;
    expect(to).toMatch(/^\/assistant\?q=/);
    expect(to).not.toMatch(/82|78/);
  });

  it("says when nothing stands out, and when it can't tell yet", async () => {
    show({ ...WEEK, notes: [] });
    expect(await screen.findByText("Nothing stands out this week.")).toBeInTheDocument();
    clearResources();
    show({ ...WEEK, notes: [], compared: false });
    expect(await screen.findByText(/once it has a few weeks to compare/)).toBeInTheDocument();
  });

  it("isn't there in guest mode or without enough data", async () => {
    const { container, calls } = show({ available: false, guest_mode: true });
    await waitFor(() => expect(calls.length).toBe(1));
    expect(container).toBeEmptyDOMElement();
  });
});
