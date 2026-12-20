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
