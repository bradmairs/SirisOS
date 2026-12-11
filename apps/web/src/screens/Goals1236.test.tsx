import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { clearResources } from "../api/resource";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { GoalsCard } from "./Goals";
import { GoalsPromptCard } from "./GoalsPrompt";

afterEach(() => { clearResources(); vi.restoreAllMocks(); });

const goal = (over: object) => ({ id: "g", title: "x", kind: "done", target: null, unit: "", progress: 0, done: false, notes: "", value: 0, percent: 0, state: "open", source: null, ...over });

describe("SirisOS 12.36: goal categories", () => {
  it("groups the year's goals by category, and a goal's category can be changed", async () => {
    signIn();
    const calls = mockFetch({
      "/api/v1/goals/": () => jsonResponse({}),
      "/api/v1/goals?year=2026": () => jsonResponse({ year: 2026, today: "2026-10-24", through_year: 81, set_them: false,
        goals: [
          goal({ id: "run", title: "Run 1,000 km", kind: "running_km", target: 1000, unit: "km", value: 612, percent: 61, state: "behind", category: "fitness" }),
          goal({ id: "bench", title: "Bench 120 kg", kind: "lift", target: 120, unit: "kg", value: 120, percent: 100, state: "done", category: "fitness" }),
          goal({ id: "cpeng", title: "Get chartered", category: "career" }),
        ],
        categories: [{ id: "fitness", label: "Fitness", goals: 2, done: 1, behind: 1 }, { id: "career", label: "Career", goals: 1, done: 0, behind: 0 }] }),
    });
    const user = userEvent.setup();
    render(<GoalsCard thisYear={2026} />);
    const fitness = await screen.findByRole("region", { name: "Fitness goals" });
    expect(within(fitness).getByText(/1 of 2 done/)).toBeInTheDocument();
    expect(within(fitness).getByText("1 behind")).toBeInTheDocument();
    expect(within(fitness).getAllByRole("listitem")).toHaveLength(2);
    const career = screen.getByRole("region", { name: "Career goals" });
    expect(within(career).getByText("Get chartered")).toBeInTheDocument();
    await user.selectOptions(within(career).getByRole("combobox", { name: 'Category for "Get chartered"' }), "development");
    const patch = calls.find((c) => c.init.method === "PATCH")!;
    expect([patch.url, JSON.parse(String(patch.init.body))]).toEqual(["/api/v1/goals/cpeng?year=2026", { category: "development" }]);
  });

  it("a new goal takes a category, or leaves it for SirisOS to pick", async () => {
    signIn();
    const calls = mockFetch({ "/api/v1/goals?year=2027": (_u, init) => init.method === "POST" ? jsonResponse({ id: "n" })
      : jsonResponse({ year: 2027, today: "2027-01-02", through_year: 1, set_them: true, goals: [] }) });
    const user = userEvent.setup();
    render(<GoalsCard thisYear={2027} />);
    await user.type(await screen.findByRole("textbox", { name: "Goal" }), "Save $10k");
    await user.selectOptions(screen.getByRole("combobox", { name: "Category" }), "finance");
    await user.click(screen.getByRole("button", { name: "Add goal" }));
    await user.type(await screen.findByRole("textbox", { name: "Goal" }), "Learn Spanish");
    await user.click(screen.getByRole("button", { name: "Add goal" }));
    const posts = calls.filter((c) => c.init.method === "POST").map((c) => JSON.parse(String(c.init.body)));
    expect(posts).toEqual([{ title: "Save $10k", kind: "done", target: null, category: "finance" }, { title: "Learn Spanish", kind: "done", target: null }]);
  });
});

describe("SirisOS 12.36: from the review on to next year's goals", () => {
  it("in December, once the review is done, Home asks for next year's goals", async () => {
    signIn();
    mockFetch({ "/api/v1/goals/prompt": () => jsonResponse({ prompt: { kind: "set", year: 2027, goals: 0, ahead: true } }) });
    render(<MemoryRouter><GoalsPromptCard /></MemoryRouter>);
    expect(await screen.findByText("Time to set your 2027 goals")).toBeInTheDocument();
    expect(screen.getByText(/Your 2026 review's done/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Set them" })).toHaveAttribute("href", "/year?goals=2027");
  });

  it("?goals=2027 opens next year's goals", async () => {
    signIn();
    window.history.pushState({}, "", "/year?goals=2027");
    mockFetch({ "/api/v1/goals?year=2027": () => jsonResponse({ year: 2027, today: "2026-12-12", through_year: 0, set_them: true, setting_due: true, goals: [] }) });
    render(<GoalsCard thisYear={2026} />);
    expect(await screen.findByRole("region", { name: "2027 goals" })).toBeInTheDocument();
    expect(await screen.findByRole("form", { name: "New goal for 2027" })).toBeInTheDocument();
    window.history.pushState({}, "", "/");
  });
});
