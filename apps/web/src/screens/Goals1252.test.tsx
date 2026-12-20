import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { clearResources } from "../api/resource";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { GoalsCard } from "./Goals";

afterEach(() => { clearResources(); vi.restoreAllMocks(); localStorage.clear(); });

const goal = (over: object) => ({ id: "g", title: "x", kind: "done", target: null, unit: "", progress: 0, done: false, notes: "", value: 0, percent: 0, state: "open", source: null, ...over });

describe("SirisOS 12.52: editing a year's goal", () => {
  it("edits your own goal's words, target and unit", async () => {
    signIn();
    const calls = mockFetch({
      "/api/v1/goals/books": () => jsonResponse({}),
      "/api/v1/goals?year=2027": () => jsonResponse({ year: 2027, today: "2027-07-02", through_year: 50, set_them: false,
        goals: [goal({ id: "books", title: "Read 12 books", kind: "count", target: 12, unit: "books", value: 9, percent: 75, state: "on_track", category: "personal" })] }),
    });
    const user = userEvent.setup();
    render(<GoalsCard thisYear={2027} />);
    await user.click(await screen.findByRole("button", { name: 'Edit "Read 12 books"' }));
    const title = screen.getByRole("textbox", { name: "Goal" });
    await user.clear(title);
    await user.type(title, "Read 20 books");
    const target = screen.getByRole("spinbutton", { name: "Target" });
    await user.clear(target);
    await user.type(target, "20");
    await user.click(screen.getByRole("button", { name: "Save" }));
    const patch = calls.find((c) => c.init.method === "PATCH")!;
    expect(patch.url).toBe("/api/v1/goals/books?year=2027");
    expect(JSON.parse(String(patch.init.body))).toEqual({ title: "Read 20 books", target: 20 });
  });

  it("a goal from SETSTRA is changed there: only its notes and category here", async () => {
    signIn();
    mockFetch({
      "/api/v1/goals?year=2027": () => jsonResponse({ year: 2027, today: "2027-07-02", through_year: 50, set_them: false,
        goals: [goal({ id: "b", title: "Back Squat 100 kg × 8", kind: "lift", target: 100, unit: "kg", from_app: "setstra", state: "on_track", category: "fitness" })] }),
    });
    const user = userEvent.setup();
    render(<GoalsCard thisYear={2027} />);
    await user.click(await screen.findByRole("button", { name: 'Edit "Back Squat 100 kg × 8"' }));
    expect(screen.getByText(/Set in My SETSTRA: change its weight or day there/)).toBeInTheDocument();
    expect(screen.queryByRole("textbox", { name: "Goal" })).toBeNull();
    expect(screen.queryByRole("spinbutton", { name: "Target" })).toBeNull();
    expect(screen.getByRole("textbox", { name: "Notes" })).toBeInTheDocument();
  });
});

describe("SirisOS 12.53: next year's goals record nothing until 1 January", () => {
  it("shows when each starts and its target, with no ticks, counts or bar", async () => {
    signIn();
    mockFetch({
      "/api/v1/goals?year=2027": () => jsonResponse({ year: 2027, today: "2026-12-20", through_year: 0, set_them: false, starts: "2027-01-01",
        goals: [
          goal({ id: "run", title: "Run 500 km total", kind: "running_km", target: 500, unit: "km", value: null, percent: null, state: "open", starts: "2027-01-01" }),
          goal({ id: "books", title: "Read 12 books", kind: "count", target: 12, unit: "books", value: null, percent: null, state: "open", starts: "2027-01-01" }),
          goal({ id: "cp", title: "Get chartered", value: null, percent: null, state: "open", starts: "2027-01-01" }),
        ] }),
    });
    render(<GoalsCard thisYear={2026} />);
    // ?goals=2027 isn't set, so step to next year
    await userEvent.setup().click(await screen.findByRole("button", { name: "Next year" }));
    expect(await screen.findByText(/target 500 km/)).toBeInTheDocument();
    expect(screen.getAllByText("Starts 1 Jan")).toHaveLength(3);
    expect(screen.queryByText("On track")).toBeNull();
    expect(screen.queryByRole("button", { name: 'One more for "Read 12 books"' })).toBeNull();
    expect(screen.queryByRole("button", { name: 'Mark "Get chartered" done' })).toBeNull();
    expect(screen.queryByRole("img", { name: /% there/ })).toBeNull();
    expect(screen.getByRole("button", { name: 'Edit "Read 12 books"' })).toBeInTheDocument();
  });
});
