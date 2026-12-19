import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { clearResources } from "../api/resource";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { GoalsCard } from "./Goals";

afterEach(() => { clearResources(); vi.restoreAllMocks(); localStorage.clear(); });

const goal = (over: object) => ({ id: "g", title: "x", kind: "done", target: null, unit: "", progress: 0, done: false, notes: "", value: 0, percent: 0, state: "open", source: null, ...over });

describe("SirisOS 12.50: the year's goals as rings or a pace chart", () => {
  it("switches from the list to rings and to pace, and remembers it", async () => {
    signIn();
    mockFetch({
      "/api/v1/goals?year=2027": () => jsonResponse({ year: 2027, today: "2027-07-02", through_year: 50, set_them: false,
        goals: [
          goal({ id: "med", title: "Meditate 5 days a week", kind: "measure", target: 5, unit: "days a week", value: 4.6, percent: 92, state: "behind", per: "week", category: "health" }),
          goal({ id: "books", title: "Read 12 books", kind: "count", target: 12, unit: "books", value: 9, percent: 75, state: "on_track", category: "personal" }),
          goal({ id: "cp", title: "Get chartered", state: "done", done: true, value: 1, percent: 100, category: "career" }),
        ] }),
    });
    const user = userEvent.setup();
    const { unmount } = render(<GoalsCard thisYear={2027} />);
    expect(await screen.findByRole("button", { name: 'Remove "Read 12 books"' })).toBeInTheDocument();  // the list first
    const views = screen.getByRole("radiogroup", { name: "Show goals as" });
    await user.click(within(views).getByRole("radio", { name: "Rings" }));
    expect(screen.queryByRole("button", { name: 'Remove "Read 12 books"' })).toBeNull();
    expect(screen.getByRole("img", { name: "1 done, 1 on track, 1 behind, 0 not yet" })).toBeInTheDocument();
    expect(screen.getByText("4.6 of 5 days a week")).toBeInTheDocument();
    expect(screen.getByText("75%")).toBeInTheDocument();

    await user.click(within(views).getByRole("radio", { name: "Pace" }));
    // A weekly average is measured against its target, not the half of the year gone: 92% is 8 short.
    expect(screen.getByRole("img", { name: "92% there, 8 points behind the year" })).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "75% there, 25 points ahead of the year" })).toBeInTheDocument();
    expect(screen.getByText("Today · 50%")).toBeInTheDocument();
    unmount();
    clearResources();
    render(<GoalsCard thisYear={2027} />);
    expect(await screen.findByRole("radio", { name: "Pace" })).toHaveAttribute("aria-checked", "true");
  });
});
