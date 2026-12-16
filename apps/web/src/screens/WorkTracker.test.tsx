import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { clearResources } from "../api/resource";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { HoursCard, NowCard, TodayTimelineCard, elapsed, hue } from "./WorkTracker";

afterEach(() => { clearResources(); vi.restoreAllMocks(); });

const IDLE = { running: null, paused: null, today_h: 1.5, recent: [{ what: "Team meeting", code: "" }],
  codewords: [{ word: "pump", code: "GVW-123", project: "Melrose East Pump Station" }], round_min: 0, at: "2026-12-16T10:00:00+11:00" };
const started = new Date(Date.now() - 65 * 60_000).toISOString();
const RUNNING = { ...IDLE, running: { what: "Melrose East Pump Station", code: "GVW-123", project: "Melrose East Pump Station", started, start: "09:00",
  elapsed_min: 65, focus: null, kept: false },
  closed: { id: "e1", date: "2026-12-16", what: "Team meeting", hours: 0.5, code: "", start: "08:30", end: "09:00" } };

const DAY = {
  date: "2026-12-16", today: "2026-12-16", hours: { start: "08:00", end: "16:30" },
  blocks: [{ id: "e1", what: "Team meeting", code: "", project: "", start: "08:30", end: "09:00", hours: 0.5 },
    { id: null, what: "Melrose East Pump Station", code: "GVW-123", project: "Melrose East Pump Station", start: "09:00", end: "10:05", hours: 1.08, running: true }],
  gaps: [{ start: "08:00", end: "08:30" }],
  meetings: [{ title: "Design review", start: "11:00", end: "12:00", logged: false }],
  untimed: [],
  hours_today: { hours: 1.58, expected: 8 },
  week: { hours: 17.58, expected: 40, expected_so_far: 24, days: ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((d, i) => ({ date: `2026-12-1${4 + i}`, weekday: d, hours: [8, 8, 1.58, 0, 0, 0, 0][i], expected: i < 5 ? 8 : 0 })) },
  flexi: { since: "2026-12-01", opening: 2, hours: 3.25, with_today: -3.17 },
};

describe("The Now tracker (12.38)", () => {
  it("starts from a codeword, then switches, pauses and stops", async () => {
    signIn();
    let state: object = IDLE;
    const calls = mockFetch({
      "/api/v1/work/tracker/start": () => { state = RUNNING; return jsonResponse(RUNNING); },
      "/api/v1/work/tracker/pause": () => { state = { ...IDLE, paused: { what: "Melrose East Pump Station", code: "GVW-123", project: "", since: new Date().toISOString() } }; return jsonResponse(state); },
      "/api/v1/work/tracker": () => jsonResponse(state),
      "/api/v1/work/day": () => jsonResponse(DAY),
    });
    const user = userEvent.setup();
    render(<MemoryRouter><NowCard /></MemoryRouter>);
    expect(await screen.findByText(/Nothing running/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "pump" }));
    expect(JSON.parse(String(calls.find((c) => c.url.endsWith("/tracker/start"))!.init.body))).toEqual({ text: "pump" });
    expect(await screen.findByRole("timer", { name: "1h 05m on Melrose East Pump Station" })).toBeInTheDocument();
    expect(screen.getByText("Team meeting: 08:30–09:00 (0.5 h) written down.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Switch/ })).toBeDisabled();
    await user.type(screen.getByLabelText("What you're starting"), "RFI responses");
    await user.click(screen.getByRole("button", { name: /Switch/ }));
    expect(JSON.parse(String(calls.filter((c) => c.url.endsWith("/tracker/start"))[1].init.body))).toEqual({ text: "RFI responses" });
    await user.click(screen.getByRole("button", { name: /Pause/ }));
    expect(await screen.findByText("Paused: Melrose East Pump Station")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Resume/ })).toBeInTheDocument();
  });

  it("asks whether you're still on it after the finish", async () => {
    signIn();
    const calls = mockFetch({ "/api/v1/work/tracker/keep": () => jsonResponse({ ...RUNNING, running: { ...RUNNING.running, kept: true } }),
      "/api/v1/work/tracker": () => jsonResponse(RUNNING), "/api/v1/work/day": () => jsonResponse(DAY) });
    render(<MemoryRouter initialEntries={["/work?still=1"]}><NowCard /></MemoryRouter>);
    expect(await screen.findByText("Still on Melrose East Pump Station?")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Yes, keep going" }));
    await vi.waitFor(() => expect(calls.some((c) => c.url.endsWith("/tracker/keep"))).toBe(true));
    expect(await screen.findByText("Keeping it going.")).toBeInTheDocument();
  });

  it("shows nothing broken when an older server answers", async () => {
    signIn();
    mockFetch({ "/api/v1/work": () => jsonResponse({ hours: {} }) });
    render(<MemoryRouter><NowCard /><TodayTimelineCard /><HoursCard /></MemoryRouter>);
    expect(await screen.findByRole("region", { name: "Now" })).toBeInTheDocument();
    expect(screen.queryByRole("timer")).not.toBeInTheDocument();
  });
});

describe("Today as a timeline, and hours (12.38)", () => {
  it("shows blocks, gaps and meetings, fills a gap and logs a meeting", async () => {
    signIn();
    const calls = mockFetch({ "/api/v1/work/timesheet": () => jsonResponse({ entry: {}, days: [] }), "/api/v1/work/day": () => jsonResponse(DAY),
      "/api/v1/work/tracker": () => jsonResponse(IDLE) });
    const user = userEvent.setup();
    render(<MemoryRouter><TodayTimelineCard /></MemoryRouter>);
    await user.click(await screen.findByRole("button", { name: "08:00 to 08:30, nothing logged. Fill it" }));
    await user.type(screen.getByLabelText("What it was"), "Email");
    await user.click(screen.getByRole("button", { name: "Save" }));
    await vi.waitFor(() => expect(calls.some((c) => c.url.endsWith("/work/timesheet"))).toBe(true));
    expect(JSON.parse(String(calls.find((c) => c.url.endsWith("/work/timesheet"))!.init.body))).toEqual({ what: "Email", date: "2026-12-16", start: "08:00", end: "08:30" });
    expect(screen.getByRole("button", { name: /09:00 to 10:05, Melrose East Pump Station, running/ })).toBeDisabled();
    await user.click(screen.getByRole("button", { name: "Log Design review" }));
    expect(await screen.findByText("Design review logged.")).toBeInTheDocument();
  });

  it("shows hours against the contract and the flexi balance", async () => {
    signIn();
    mockFetch({ "/api/v1/work/day": () => jsonResponse(DAY) });
    render(<MemoryRouter><HoursCard /></MemoryRouter>);
    expect(await screen.findByText("+3.25 h")).toBeInTheDocument();
    expect(screen.getByText(/of 40 h this week/)).toBeInTheDocument();
    expect(screen.getByRole("listitem", { name: "Mon: 8 of 8 hours" })).toBeInTheDocument();
  });

  it("formats time and keeps a project's colour", () => {
    expect(elapsed(65)).toBe("1h 05m");
    expect(elapsed(12)).toBe("12m");
    expect(hue("Pump")).toBe(hue("pump"));
  });
});
