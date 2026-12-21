import { describe, expect, it } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { clearResources } from "../api/resource";
import { noteError, screenName, sendReport } from "../api/speedReport";
import { ApiError } from "../api/client";
import { BackupsCard } from "./BackupsCard";
import { ChangesScreen } from "./Changes";
import { SpeedScreen } from "./Speed";

const save = (id: string, extra = {}) => ({ id, at: "2026-12-21T09:00:00+00:00", area: "Tasks", url: "/tasks", who: "you", total: 1, undoable: true,
  changes: [{ id: `${id}-1`, action: "changed", label: "Pay the rego", detail: ["due: 2026-12-20 → 2026-12-22"], undone: false }], ...extra });

describe("12.64", () => {
  it("lists changes, filters them and undoes one", async () => {
    signIn(); clearResources();
    let undone = false;
    const calls = mockFetch({
      "/api/v1/changes/a/undo": () => { undone = true; return jsonResponse({ undone: 1, text: "Tasks: Pay the rego is back as it was" }); },
      "/api/v1/changes": () => jsonResponse({ saves: [save("a", undone ? { undoable: false } : {}), save("b", { who: "SirisAI", total: 9, changes: [1, 2].map((n) => ({ id: `b${n}`, action: "added", label: `Thing ${n}`, detail: [], undone: false })) })], more: null, areas: ["Tasks", "Budget"], keep_days: 30 }),
    });
    const user = userEvent.setup();
    render(<MemoryRouter><ChangesScreen /></MemoryRouter>);
    expect(await screen.findByText("Pay the rego")).toBeInTheDocument();
    expect(screen.getByText("due: 2026-12-20 → 2026-12-22")).toBeInTheDocument();
    expect(screen.getByText("and 7 more")).toBeInTheDocument();
    expect(calls[0].url).toContain("by=me");
    await user.click(screen.getByRole("button", { name: "Undo Pay the rego" }));
    expect(await screen.findByText("Undone")).toBeInTheDocument();
    expect(calls.some((c) => c.url.endsWith("/changes/a/undo") && c.init.method === "POST")).toBe(true);
    await user.selectOptions(screen.getByLabelText("Which list"), "Budget");
    expect(calls[calls.length - 1].url).toContain("area=Budget");
  });

  it("shows slow screens, errors and the comparison with last week", async () => {
    signIn(); clearResources();
    const row = { count: 12, slow_ms: 3000, max_ms: 4000, failed: 0 };
    mockFetch({ "/api/v1/speed": () => jsonResponse({ since: "2026-12-15", requests: 1200, quick_share: 0.91, average_ms: 80,
      screens: [{ ...row, name: "/budget", average_ms: 1900, before_ms: 900 }, { ...row, name: "/", average_ms: 300, before_ms: null }],
      routes: [{ ...row, name: "GET /api/v1/gym", average_ms: 700, before_ms: 710 }],
      errors: [{ on: "screen", where: "/gym", what: "TypeError: x", n: 3, at: "2026-12-21T09:00:00+00:00" }] }) });
    render(<MemoryRouter><SpeedScreen /></MemoryRouter>);
    const screens = await screen.findByRole("region", { name: "Slowest screens" });
    expect(within(screens).getByText("Budget")).toBeInTheDocument();
    expect(within(screens).getByText(/slower than last week \(900 ms\)/)).toBeInTheDocument();
    expect(screen.getByText(/1 screen takes over a second/)).toBeInTheDocument();
    expect(screen.getByText("TypeError: x")).toBeInTheDocument();
    expect(screen.getByText(/91% within 200 ms/)).toBeInTheDocument();
  });

  it("sends a screen's address without names, and only real errors", async () => {
    signIn();
    expect(screenName("/projects/mums-kitchen")).toBe("/projects/:id");
    expect(screenName("/gym/history")).toBe("/gym/history");
    expect(screenName("/")).toBe("/");
    const calls = mockFetch({ "/api/v1/speed/report": () => jsonResponse({ ok: true }) });
    noteError(new ApiError(500, "no"));
    sendReport();
    expect(calls).toHaveLength(0);
    noteError(new TypeError("x is undefined"));
    noteError(new TypeError("x is undefined"));
    sendReport();
    expect(JSON.parse(String(calls[0].init.body)).errors).toEqual([{ screen: "/", what: "TypeError: x is undefined" }]);
  });

  it("says when the off-site copy last went, and brings one back", async () => {
    signIn(); clearResources();
    const offsite = { configured: true, missing: [], sent: "x", sent_at: "2026-12-21T16:00:00+00:00", bytes: 9, error: null, stale: false, check: null, keep: 30 };
    const calls = mockFetch({
      "/api/v1/backups/offsite/sirisos": () => jsonResponse({ name: "x" }),
      "/api/v1/backups/offsite": () => jsonResponse({ ...offsite, files: [{ name: "sirisos-20261221-160000-nightly.tar.gz.enc", bytes: 52_000 }] }),
      "/api/v1/backups": () => jsonResponse({ enabled: true, folder: "/b", newest: null, count: 0, stale: false, error: null, nightly_hour: 3, backups: [], offsite }),
    });
    const user = userEvent.setup();
    render(<BackupsCard />);
    expect(await screen.findByText(/Encrypted copy sent off-site/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "What's off-site" }));
    await user.click(await screen.findByRole("button", { name: "Bring back" }));
    expect(await screen.findByText(/It's back in the list/)).toBeInTheDocument();
    expect(calls.some((c) => c.url.endsWith("nightly.tar.gz.enc/fetch"))).toBe(true);
  });
});
