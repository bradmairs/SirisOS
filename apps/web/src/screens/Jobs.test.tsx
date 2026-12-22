import { afterEach, describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { clearResources } from "../api/resource";
import { ago } from "../api/jobs";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { JobsScreen } from "./Jobs";
import { AsOf } from "../components/AsOf";

const hoursAgo = (h: number) => new Date(Date.now() - h * 3600_000).toISOString();

describe("Background jobs (12.7)", () => {
  afterEach(() => clearResources());

  it("shows each job, a failing one's error, and how old each feed is", async () => {
    signIn();
    mockFetch({
      "/api/v1/jobs": () => jsonResponse({ problems: 2, feeds: [
        { id: "health", label: "Apple Health", at: hoursAgo(40), age_hours: 40, stale_after_hours: 36, stale: true, url: "/fitness", what: "Health Auto Export's last delivery" }],
        jobs: [
          { id: "trails", label: "SirisTrail", what: "Names new walks.", every_s: 600, parent: null, state: "ok", last_run: hoursAgo(0.1), runs: 4, failures: 0 },
          { id: "trails-streets", label: "Streets explored", what: "Streets.", every_s: 600, parent: "trails", state: "failing", streak: 3, last_run: hoursAgo(0.1),
            last_error: { at: hoursAgo(0.1), error: "HTTPStatusError: 502" } },
        ] }),
    });
    render(<MemoryRouter><JobsScreen /></MemoryRouter>);
    expect(await screen.findByText("2 need a look")).toBeTruthy();
    expect(screen.getByText(/Health Auto Export's last delivery: 40 hours ago \(expected within 36 hours\)/)).toBeTruthy();
    expect(screen.getByText(/Failing · ran 6 minutes ago · HTTPStatusError: 502/)).toBeTruthy();
    await userEvent.click(screen.getByText("Streets explored"));
    expect(screen.getByText(/Runs every 10 min/)).toBeTruthy();
  });

  it("turns one off, after saying what you'd miss, and back on (12.69)", async () => {
    signIn();
    const sent: [string, boolean][] = [];
    let off: string[] = [];
    const list = () => ({ problems: 0, feeds: [], jobs: [
      { id: "backup", label: "Nightly backup", what: "Backs up.", every_s: 900, parent: null, warning: "Your data is no longer backed up." },
      { id: "push", label: "Notifications", what: "Sends.", every_s: 60, parent: null, warning: null },
      { id: "reminder-bins", label: "Reminder: Bin night", what: "Bins.", every_s: 60, parent: "push", warning: null },
    ].map((j) => ({ ...j, can_switch: true, turned_off: off.includes(j.id) ? hoursAgo(0) : null, parent_off: !!j.parent && off.includes(j.parent), state: off.includes(j.id) || (j.parent && off.includes(j.parent)) ? "off" : "ok" })) });
    const put = (id: string) => (_u: unknown, init: RequestInit) => {
      const on = JSON.parse(String(init.body)).on as boolean;
      sent.push([id, on]);
      off = on ? off.filter((x) => x !== id) : [...off, id];
      return jsonResponse(list());
    };
    mockFetch({ "/api/v1/jobs/backup": put("backup"), "/api/v1/jobs/push": put("push"), "/api/v1/jobs": () => jsonResponse(list()) });
    render(<MemoryRouter><JobsScreen /></MemoryRouter>);
    await userEvent.click(await screen.findByText("Nightly backup"));
    await userEvent.click(screen.getByRole("switch", { name: "Run Nightly backup" }));
    expect(sent).toEqual([]);
    expect(screen.getByText("Your data is no longer backed up.")).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "Turn it off" }));
    expect((await screen.findByRole("switch", { name: "Run Nightly backup" })).getAttribute("aria-checked")).toBe("false");
    await userEvent.click(screen.getByRole("switch", { name: "Run Nightly backup" }));
    await userEvent.click(screen.getByText("Notifications"));
    await userEvent.click(screen.getByRole("switch", { name: "Run Notifications" }));
    await userEvent.click(screen.getByText("Reminder: Bin night"));
    expect(await screen.findByText("Off because Notifications is off.")).toBeTruthy();
    expect(sent).toEqual([["backup", false], ["backup", true], ["push", false]]);
  });

  it("puts the data's age on a card", async () => {
    signIn();
    mockFetch({ "/api/v1/jobs/feeds": () => jsonResponse([{ id: "bank", label: "Bank", at: hoursAgo(72), age_hours: 72, stale_after_hours: 240, stale: false, url: "/budget", what: "x" }]) });
    render(<AsOf feed="bank" prefix="bank import" />);
    expect(await screen.findByText("bank import 3 days ago")).toBeTruthy();
    expect(ago(null)).toBe("never");
  });
});
