import { beforeEach, describe, expect, it } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { clearResources } from "../api/resource";
import type { Health, RestedLearning, SleepTags } from "../api/health";
import { RestedLearningCard, YesterdayTags } from "./SleepPlan";

describe("12.62: yesterday's tags and what your mornings say", () => {
  beforeEach(() => { localStorage.clear(); clearResources(); signIn(); });

  it("shows the tags with Apple Health's marked, and a tap sets one", async () => {
    let tags: SleepTags = { date: "2027-01-04", tags: [
      { key: "late_caffeine", label: "Late caffeine", on: true, source: "apple_health" },
      { key: "late_screen", label: "Late screen time", on: false, source: null }] };
    const calls = mockFetch({
      "/api/v1/health/tags": (_u, init) => {
        if (init?.method === "PUT") {
          const body = JSON.parse(String(init.body));
          tags = { ...tags, tags: tags.tags.map((t) => (t.key in body.tags ? { ...t, on: body.tags[t.key], source: "you" } : t)) };
        }
        return jsonResponse(tags);
      },
    });
    render(<YesterdayTags />);
    const caffeine = await screen.findByRole("button", { name: /Late caffeine/ });
    expect(caffeine.getAttribute("aria-pressed")).toBe("true");
    expect(screen.getByText(/ticked from Apple Health/)).toBeTruthy();
    await userEvent.setup().click(screen.getByRole("button", { name: /Late screen time/ }));
    await waitFor(() => expect(screen.getByRole("button", { name: /Late screen time/ }).getAttribute("aria-pressed")).toBe("true"));
    const put = calls.find((c) => c.init?.method === "PUT")!;
    expect(JSON.parse(String(put.init.body))).toEqual({ tags: { late_screen: true }, date: "2027-01-04" });
  });

  it("says how readiness and sleep line up with how rested you feel", () => {
    const l: RestedLearning = { mornings: 20, readiness_match: 0.42, sleep_match: 0.71, rested_sleep_h: 7.8, tired_sleep_h: 6.4,
      rested_readiness: 80, tired_readiness: 61, target_h: 7.5, suggested_target_h: 7.75, better_guide: "sleep", text: "Over 20 rated mornings, readiness follows how rested you feel fairly well." };
    render(<RestedLearningCard h={{ rested_learning: l } as unknown as Health} />);
    expect(screen.getByText("42%")).toBeTruthy();
    expect(screen.getByText("71%")).toBeTruthy();
    expect(screen.getByText("7h 48m")).toBeTruthy();
    expect(screen.getByText(/fairly well/)).toBeTruthy();
  });
});
