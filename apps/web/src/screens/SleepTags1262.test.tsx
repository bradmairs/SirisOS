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

  it("12.73: shows the first ones, opens the rest, puts one back and takes a suggestion or not", async () => {
    const t = (key: string, label: string, front: boolean, on = false) => ({ key, label, on, front, auto: true, source: on ? "apple_health" as const : null });
    const sent: unknown[] = [];
    let page: SleepTags = { date: "2027-01-04", tags: [t("nap", "Nap", true), t("hard_day", "Hard day", false, true), t("low_mood", "Low mood", false)],
      suggest: { key: "steps_10k", label: "10,000 steps", auto: true }, removed: [{ key: "travel", label: "Travel", on: "2027-01-02" }] };
    mockFetch({
      "/api/v1/health/tags/list": (_u, init) => { const b = JSON.parse(String(init!.body)); sent.push(b); page = { ...page, suggest: null, removed: b.key === "travel" ? [] : page.removed }; return jsonResponse(page); },
      "/api/v1/health/tags": () => jsonResponse(page),
    });
    const user = userEvent.setup();
    render(<YesterdayTags />);
    await screen.findByRole("button", { name: "Nap" });
    expect(screen.queryByRole("button", { name: /Hard day/ })).toBeNull();
    expect(screen.getByText(/Apple Health fills it in/)).toBeTruthy();
    await user.click(screen.getByRole("button", { name: "Never suggest 10,000 steps" }));
    await waitFor(() => expect(screen.queryByText(/Try 10,000 steps/)).toBeNull());
    await user.click(screen.getByRole("button", { name: "Show 2 more (1 ticked)" }));
    expect(screen.getByRole("button", { name: /Hard day/ }).getAttribute("aria-pressed")).toBe("true");
    await user.click(screen.getByRole("button", { name: "Put back Travel" }));
    await waitFor(() => expect(screen.queryByRole("button", { name: "Put back Travel" })).toBeNull());
    expect(sent).toEqual([{ key: "steps_10k", action: "decline" }, { key: "travel", action: "add" }]);
    await user.click(screen.getByRole("button", { name: "Show fewer" }));
    expect(screen.queryByRole("button", { name: /Hard day/ })).toBeNull();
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
