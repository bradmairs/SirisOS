import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { clearResources } from "../api/resource";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { GoalsCard } from "./Goals";

afterEach(() => { clearResources(); vi.restoreAllMocks(); });

describe("SirisOS 12.39: lift goals from My SETSTRA", () => {
  it("shows that a goal came from SETSTRA, and its day", async () => {
    signIn();
    mockFetch({
      "/api/v1/goals?year=2027": () => jsonResponse({ year: 2027, today: "2027-02-01", through_year: 9, set_them: false,
        goals: [{ id: "b", title: "Bench Press 110 kg × 5", kind: "lift", target: 110, unit: "kg", progress: 0, done: false, notes: "",
          value: 100, percent: 91, state: "on_track", source: "SETSTRA", category: "fitness", from_app: "setstra", by: "2027-06-30", reps: 5 }],
        categories: [{ id: "fitness", label: "Fitness", goals: 1, done: 0, behind: 0 }] }),
    });
    render(<GoalsCard thisYear={2027} />);
    expect(await screen.findByText("Bench Press 110 kg × 5")).toBeInTheDocument();
    expect(screen.getByText(/by 30 Jun/)).toBeInTheDocument();
    expect(screen.getByText("from SETSTRA")).toBeInTheDocument();
  });
});
