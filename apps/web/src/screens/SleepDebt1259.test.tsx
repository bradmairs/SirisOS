import { beforeEach, describe, expect, it } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import type { Health } from "../api/health";
import { SleepDebtCard } from "./SleepDebt";

const h = (owed: number | null, inReadiness = true) => ({
  sleep: { need: 7.5, last_night: null, score: null, debt_7d: 1.2, bedtime_spread_min: null, average_7d: 7, nights: [],
           debt_h: owed, debt_nights: 14, debt_target_h: 7.5, debt_in_readiness: inReadiness },
  sleep_debt_settings: { target_h: 7.5, in_readiness: inReadiness, updated_at: null },
}) as unknown as Health;

describe("Sleep debt as hours owed, with its settings (12.59)", () => {
  beforeEach(() => { localStorage.clear(); signIn(); });

  it("shows the hours owed over two weeks against the target", () => {
    render(<SleepDebtCard h={h(7.5)} />);
    expect(screen.getByText("7h 30m")).toBeTruthy();
    expect(screen.getByText("7.5 h")).toBeTruthy();
    expect(screen.getByText(/short of 7.5 h a night over the last 14 nights/)).toBeTruthy();
    expect(screen.getByText(/From 7 hours owed it counts against readiness/)).toBeTruthy();
  });

  it("says when it's off, and when there aren't enough nights", () => {
    const { unmount } = render(<SleepDebtCard h={h(3, false)} />);
    expect(screen.getByText("Off")).toBeTruthy();
    expect(screen.getByText(/isn't counting against readiness/)).toBeTruthy();
    unmount();
    render(<SleepDebtCard h={h(null)} />);
    expect(screen.getByText(/at least 7 of the last 14 nights/)).toBeTruthy();
  });

  it("is left out with a SirisAI older than 4.60", () => {
    const old = { sleep: { need: 7.5, debt_7d: 1, nights: [] } } as unknown as Health;
    const { container } = render(<SleepDebtCard h={old} />);
    expect(container.textContent).toBe("");
  });

  it("changes the target and the readiness switch", async () => {
    const calls = mockFetch({
      "/api/v1/health/sleep-debt": (_u, init) => jsonResponse({ target_h: 8, in_readiness: false, updated_at: "2026-12-20T09:00:00Z", changed: true, rescored: 12, ...JSON.parse(String(init.body ?? "{}")) }),
      "/api/v1/health": () => jsonResponse(h(7)),
    });
    render(<SleepDebtCard h={h(7)} />);
    await userEvent.selectOptions(screen.getByLabelText("Sleep target"), "8");
    await waitFor(() => expect(screen.getByText(/worked out again for 12 mornings/)).toBeTruthy());
    await userEvent.click(screen.getByRole("checkbox", { name: /affects my readiness score/ }));
    const sent = calls.filter((c) => c.url.includes("/api/v1/health/sleep-debt")).map((c) => [c.init.method, JSON.parse(String(c.init.body))]);
    expect(sent).toEqual([["PUT", { target_h: 8 }], ["PUT", { in_readiness: false }]]);
  });
});
