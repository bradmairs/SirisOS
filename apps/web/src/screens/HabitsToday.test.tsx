import { afterEach, describe, expect, it, vi } from "vitest";
import { act, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { forToday } from "../api/habitsToday";
import type { Habit } from "../api/mind";
import { keepRequest } from "../api/outbox";
import { clearResources } from "../api/resource";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { HabitsHomeWidget } from "./HabitsWidget";

afterEach(() => { clearResources(); vi.useRealTimers(); vi.restoreAllMocks(); localStorage.clear(); });

const habit = (id: string, name: string, today: boolean, days: number[] = []): Habit => ({ id, name, created: "2026-11-01", streak: 3, best: 3, today, rate: 90, days, due_today: true, month: [] });
const saved = (at: string, habits: Habit[]) => localStorage.setItem("sirisos.cache.mind:habits", JSON.stringify({ data: { habits }, updatedAt: new Date(at).getTime() }));
const box = (name: string) => screen.getByRole("button", { name: `${name}: done today` });

describe("habits start the day unticked", () => {
  it("doesn't carry yesterday's ticks, or yesterday's days, into today", () => {
    const now = new Date("2026-12-28T07:00:00");  // a Monday
    const list = { habits: [habit("a", "Read", true), habit("b", "Yoga", true, [6]), habit("c", "Gym", false, [0])] };
    expect(forToday(list, new Date("2026-12-28T06:00:00").getTime(), now)).toBe(list);
    expect(forToday(list, new Date("2026-12-27T21:00:00").getTime(), now).habits.map((h) => [h.today, h.due_today])).toEqual([[false, true], [false, false], [false, true]]);
  });

  it("shows them unticked from a copy saved yesterday, and one ticked offline as the only one", async () => {
    vi.useFakeTimers({ now: new Date("2026-12-28T07:00:00"), toFake: ["Date"] });
    signIn();
    saved("2026-12-27T21:00:00", [habit("a", "Read", true), habit("b", "Stretch", true)]);
    mockFetch({ "/api": () => { throw new TypeError("Load failed"); } });
    render(<MemoryRouter><HabitsHomeWidget /></MemoryRouter>);
    await waitFor(() => expect(box("Read")).toHaveAttribute("aria-pressed", "false"));
    act(() => { keepRequest("POST", "/api/v1/mind/habits/b/check", JSON.stringify({ done: true, date: null }), "A habit"); });
    expect(box("Stretch")).toHaveAttribute("aria-pressed", "true");
    expect(box("Read")).toHaveAttribute("aria-pressed", "false");
  });

  it("clears them and catches up when SirisOS was left open overnight", async () => {
    vi.useFakeTimers({ now: new Date("2026-12-27T21:00:00"), toFake: ["Date"] });
    signIn();
    const calls = mockFetch({ "/api/v1/mind/habits": () => jsonResponse({ habits: [habit("a", "Read", new Date().getDate() === 27)] }) });
    render(<MemoryRouter><HabitsHomeWidget /></MemoryRouter>);
    await waitFor(() => expect(box("Read")).toHaveAttribute("aria-pressed", "true"));
    vi.setSystemTime(new Date("2026-12-28T07:00:00"));
    act(() => { document.dispatchEvent(new Event("visibilitychange")); });
    expect(box("Read")).toHaveAttribute("aria-pressed", "false");
    await waitFor(() => expect(calls.length).toBe(2));
  });
});
