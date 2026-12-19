import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { clearResources } from "../api/resource";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { GoalsCard } from "./Goals";

afterEach(() => { clearResources(); vi.restoreAllMocks(); });

const spec = { entry: "day", per: "week", direction: "at_least", source: "mindful", unit: "days a week",
  label: "Days a week, on average (mindful minutes from Apple Health, or a breathing session)" };

describe("SirisOS 12.48: SirisAI suggests how to track a goal", () => {
  it("suggests a new way to track it, offers it in the list, and sends it with the goal", async () => {
    signIn();
    const calls = mockFetch({
      "/api/v1/goals/suggest": () => jsonResponse({ kind: "measure", measure: null, new_measure: spec, target: 5, unit: "days a week",
        category: "health", why: "", by: "words" }),
      "/api/v1/goals?year=2027": (_u, init) => init.method === "POST" ? jsonResponse({ id: "n" })
        : jsonResponse({ year: 2027, today: "2026-12-19", through_year: 0, set_them: true, goals: [], measures: [] }),
    });
    const user = userEvent.setup();
    render(<GoalsCard thisYear={2027} />);
    await user.type(await screen.findByRole("textbox", { name: "Goal" }), "Meditate 5 days a week");
    await user.click(screen.getByRole("button", { name: "Ask SirisAI how to track it" }));
    expect(await screen.findByRole("status")).toHaveTextContent(/Suggested: Days a week, on average/);
    expect(screen.getByRole("combobox", { name: "How it's tracked" })).toHaveValue("new");
    expect(screen.getByRole("option", { name: /New: Days a week, on average/ })).toBeInTheDocument();
    expect(screen.getByRole("spinbutton", { name: "Target" })).toHaveValue(5);
    expect(screen.getByRole("combobox", { name: "Category" })).toHaveValue("health");
    await user.click(screen.getByRole("button", { name: "Add goal" }));
    const post = calls.find((c) => c.url.startsWith("/api/v1/goals?") && c.init.method === "POST")!;
    expect(JSON.parse(String(post.init.body))).toEqual({ title: "Meditate 5 days a week", kind: "measure", target: 5, category: "health", new_measure: spec });
  });

  it("a weekly-average goal shows its days so far and can be ticked for today", async () => {
    signIn();
    const calls = mockFetch({
      "/api/v1/goals/med/log?year=2027": () => jsonResponse({ ok: true }),
      "/api/v1/goals?year=2027": () => jsonResponse({ year: 2027, today: "2027-01-10", through_year: 3, set_them: false,
        goals: [{ id: "med", title: "Meditate 5 days a week", kind: "measure", target: 5, unit: "days a week", progress: 0, done: false,
          notes: "", value: 4.9, percent: 98, state: "behind", source: spec.label, measure: "day-week-mindful", total: 7, days_gone: 10,
          entry: "day", per: "week", today_logged: 0, category: "health" }],
        measures: [{ ...spec, id: "day-week-mindful", by: "words" }] }),
    });
    const user = userEvent.setup();
    render(<GoalsCard thisYear={2027} />);
    await user.click(await screen.findByRole("button", { name: 'Tick today for "Meditate 5 days a week"' }));
    const log = calls.find((c) => c.url.includes("/log"))!;
    expect(JSON.parse(String(log.init.body))).toEqual({ day: "2027-01-10", amount: 1 });
  });
});
