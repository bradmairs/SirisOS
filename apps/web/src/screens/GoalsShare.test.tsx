import { afterEach, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { clearResources } from "../api/resource";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { GoalsCard } from "./Goals";

afterEach(() => { clearResources(); vi.restoreAllMocks(); });

it("a share-of-nights goal says how many nights of how many, and ticks tonight", async () => {
  signIn();
  const calls = mockFetch({
    "/api/v1/goals/brush/log?year=2027": () => jsonResponse({ ok: true }),
    "/api/v1/goals?year=2027": () => jsonResponse({ year: 2027, today: "2027-01-12", through_year: 3, set_them: false,
      goals: [{ id: "brush", title: "Use my electric toothbrush at least 80% of nights", kind: "measure", target: 80, unit: "%", progress: 0, done: false,
        notes: "", value: 81.8, percent: 100, state: "on_track", source: "Nights", measure: "day-share-brushing", total: 9, days_gone: 11,
        entry: "day", per: "share", each: "night", today_logged: 0, category: "health" }], measures: [] }),
  });
  render(<GoalsCard thisYear={2027} />);
  expect(await screen.findByText(/9 of 11 nights/)).toBeInTheDocument();
  const tick = screen.getByRole("button", { name: /^Tick tonight for/ });
  expect(tick).toHaveTextContent("Tonight");
  await userEvent.setup().click(tick);
  expect(JSON.parse(String(calls.find((c) => c.url.includes("/log"))!.init.body))).toEqual({ day: "2027-01-12", amount: 1 });
});
