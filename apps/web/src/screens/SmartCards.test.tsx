import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { clearResources } from "../api/resource";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { HereCard, HomeWatchCard, NotWorkingCard, NotificationLog, RepeatsCard, SlippingCard, SuggestWeek, TakeItEasyCard, WhatChanged, leadFirst } from "./SmartCards";

afterEach(() => { clearResources(); vi.restoreAllMocks(); });

const body = (init: RequestInit) => JSON.parse(String(init.body));

describe("SirisOS 12.12 cards", () => {
  it("says on Home when a reminder is failing, and stays away when all's well", async () => {
    signIn();
    mockFetch({
      "/api/v1/jobs": () => jsonResponse({ problems: 1, feeds: [], jobs: [
        { id: "reminder-fuel", label: "Reminder: Fuel on the way", what: "", every_s: 60, parent: "push", state: "failing", last_error: { at: "2026-12-04T00:00:00Z", error: "Fair Fuel turned down the key" } },
        { id: "push", label: "Notifications", what: "", every_s: 60, parent: null, state: "ok" },
      ] }),
    });
    render(<MemoryRouter><NotWorkingCard /></MemoryRouter>);
    expect(await screen.findByText("Reminder: Fuel on the way")).toBeInTheDocument();
    expect(screen.getByText("Fair Fuel turned down the key")).toBeInTheDocument();
    expect(screen.queryByText("Notifications")).not.toBeInTheDocument();
  });

  it("turns off a job you don't need from the card (12.72)", async () => {
    signIn();
    const sent: unknown[] = [];
    const job = { id: "reminder-fuel", label: "Reminder: Fuel on the way", what: "", every_s: 60, parent: "push", state: "stale", last_run: "2026-12-17T00:00:00Z", can_switch: true, warning: null };
    mockFetch({
      "/api/v1/jobs/reminder-fuel": (_u, init) => { sent.push(body(init)); return jsonResponse({ problems: 0, feeds: [], jobs: [{ ...job, state: "off" }] }); },
      "/api/v1/jobs": () => jsonResponse({ problems: 1, feeds: [], jobs: [job] }),
    });
    render(<MemoryRouter><NotWorkingCard /></MemoryRouter>);
    await userEvent.click(await screen.findByRole("button", { name: "Turn off Reminder: Fuel on the way" }));
    expect(sent).toEqual([]);
    await userEvent.click(screen.getByRole("button", { name: "Turn off" }));
    expect(await screen.findByText(/Reminder: Fuel on the way is off. Turn it back on/)).toBeInTheDocument();
    expect(sent).toEqual([{ on: false }]);
  });

  it("lists the week's notifications with what happened and why", async () => {
    signIn();
    mockFetch({
      "/api/v1/push/log": () => jsonResponse({ items: [{ key: "fuel:2026-12-04", kind: "fuel", label: "Fuel", title: "Fill up today: 1.79 at Ampol", outcome: "Held for the quiet hours", at: "2026-12-04T00:00:00Z",
        steps: [{ at: "2026-12-04T00:00:00Z", what: "held", why: "Held for the quiet hours" }] }] }),
    });
    render(<NotificationLog />);
    expect(await screen.findByText("Fill up today: 1.79 at Ampol")).toBeInTheDocument();
    expect(screen.getByText(/Held for the quiet hours/)).toBeInTheDocument();
  });

  it("shows a home alert and learns that it's normal", async () => {
    signIn();
    const said: string[] = [];
    let alerts = [{ key: "door:binary_sensor.garage", kind: "door", entity: "binary_sensor.garage", title: "Garage door open 2 hours", body: "Usually under 20 minutes.", since: "2026-12-04T00:00:00Z", urgent: false }];
    mockFetch({
      "/api/v1/home/watch/normal": (_u, init) => { said.push(body(init).key); alerts = []; return jsonResponse({ alerts, watching: 4, learned: {} }); },
      "/api/v1/home/watch": () => jsonResponse({ alerts, watching: 4, learned: {} }),
    });
    render(<HomeWatchCard />);
    expect(await screen.findByText("Garage door open 2 hours")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "That's normal" }));
    expect(said).toEqual(["door:binary_sensor.garage"]);
    await vi.waitFor(() => expect(screen.queryByText("Garage door open 2 hours")).not.toBeInTheDocument());
  });

  it("tells you to take it easy when SirisAI thinks you're getting sick", async () => {
    signIn();
    mockFetch({ "/api/v1/plan/today": () => jsonResponse({ date: "2026-12-04", readiness: 35, until: "21:00", blocks: [], left: [], free_minutes: 0, tasks: 0, events: [], sick: ["resting heart rate up", "HRV down"] }) });
    render(<TakeItEasyCard />);
    expect(await screen.findByText(/resting heart rate up, HRV down/)).toBeInTheDocument();
  });

  it("leads with where you are", () => {
    render(<MemoryRouter><HereCard where={{ place: "gym", zone: "Anytime Fitness", since: null, lead: ["body-rings"] }} /></MemoryRouter>);
    expect(screen.getByText("At the gym · Anytime Fitness")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open SETSTRA" })).toHaveAttribute("href", "/gym");
    const ids = leadFirst([{ id: "clock" }, { id: "fuel" }, { id: "weather" }, { id: "coming-up" }], ["fuel", "coming-up"]).map((s) => s.id);
    expect(ids).toEqual(["fuel", "coming-up", "clock", "weather"]);
  });

  it("stops saying the workout's ready once it's finished in My SETSTRA", () => {
    const at = { place: "gym" as const, zone: "Anytime Fitness", since: null, lead: [] };
    const { rerender } = render(<MemoryRouter><HereCard where={{ ...at, workout_done: false }} /></MemoryRouter>);
    expect(screen.getByText(/Your workout is ready/)).toBeInTheDocument();
    rerender(<MemoryRouter><HereCard where={{ ...at, workout_done: true }} /></MemoryRouter>);
    expect(screen.queryByText(/Your workout is ready/)).not.toBeInTheDocument();
    rerender(<MemoryRouter><HereCard where={{ ...at, place: "work", workout_done: true }} /></MemoryRouter>);
    expect(screen.getByText(/At work/)).toBeInTheDocument();
  });

  it("triages a task that keeps slipping: a smaller first step", async () => {
    signIn();
    const sent: unknown[] = [];
    let items = [{ id: "sirisos:abc", title: "Call the plumber", due: "2026-11-01", snoozes: 5, why: "Snoozed 5 times", step: "Find the number for the plumber" }];
    mockFetch({
      "/api/v1/tasks/slipping": () => jsonResponse({ items }),
      "/api/v1/tasks/sirisos%3Aabc/triage": (_u, init) => { sent.push(body(init)); items = []; return jsonResponse({ action: "smaller", text: "Today: Find the number. Call the plumber moved to next week." }); },
    });
    render(<SlippingCard />);
    await userEvent.click(await screen.findByRole("button", { name: "Make it smaller" }));
    const box = screen.getByLabelText("A first step");
    expect(box).toHaveValue("Find the number for the plumber");
    await userEvent.clear(box);
    await userEvent.type(box, "Find the number");
    await userEvent.click(screen.getByRole("button", { name: "Do this today" }));
    expect(sent).toEqual([{ action: "smaller", step: "Find the number" }]);
    expect(await screen.findByRole("status")).toHaveTextContent("moved to next week");
  });

  it("offers a repeating task, and lets one go", async () => {
    signIn();
    const calls: string[] = [];
    mockFetch({
      "/api/v1/tasks/repeats/": (u, init) => { calls.push(`${init.method} ${u}`); return jsonResponse(init.method === "DELETE" ? { ok: true } : { task: "sirisos:x", text: "Haircut: repeats every 7 weeks, next on 2026-12-25" }); },
      "/api/v1/tasks/repeats": () => jsonResponse({ items: [
        { id: "r1", source: "tasks", key: "haircut", title: "Haircut", every_days: 49, gap: "7 weeks", next: "2026-12-25", last: "2026-11-06", times: 3, why: "You've done it 3 times, about every 7 weeks." },
        { id: "r2", source: "bank", key: "bunnings", title: "Bunnings again", every_days: 30, gap: "month", next: "2026-12-20", last: "2026-11-20", times: 4, why: "" },
      ] }),
    });
    render(<RepeatsCard />);
    expect(await screen.findByText("Haircut: every 7 weeks?")).toBeInTheDocument();
    const items = screen.getAllByRole("listitem");
    await userEvent.click(within(items[0]).getByRole("button", { name: "Make it repeating" }));
    expect(await screen.findByRole("status")).toHaveTextContent("repeats every 7 weeks");
    await userEvent.click(within(screen.getAllByRole("listitem")[1]).getByRole("button", { name: "Not a thing" }));
    expect(calls.map((c) => c.split(" ")[0])).toEqual(["POST", "DELETE"]);
  });

  it("shows what changed on a task and undoes it", async () => {
    signIn();
    const undone: string[] = [];
    mockFetch({
      "/api/v1/history/c1/undo": () => { undone.push("c1"); return jsonResponse({ text: "Call Sam: due back to 2026-12-01" }); },
      "/api/v1/history": () => jsonResponse({ items: [{ id: "c1", kind: "task", ref: "sirisos:a", label: "Call Sam", field: "due", before: "2026-12-01", after: "2026-12-08", by: "you", why: "snoozed", at: "2026-12-04T00:00:00Z", undoable: true }] }),
    });
    render(<WhatChanged refKey="sirisos:a" label="Call Sam" />);
    await userEvent.click(screen.getByRole("button", { name: /What changed/ }));
    expect(await screen.findByText("due 2026-12-01 → 2026-12-08")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Undo" }));
    expect(undone).toEqual(["c1"]);
    expect(await screen.findByRole("status")).toHaveTextContent("due back to 2026-12-01");
  });

  it("suggests the week's dinners and accepts them all", async () => {
    signIn();
    const accepted: unknown[] = [];
    mockFetch({
      "/api/v1/meals/suggest/accept": (_u, init) => { accepted.push(body(init)); return jsonResponse({}); },
      "/api/v1/meals/suggest": () => jsonResponse({ start: "2026-12-04", busy: ["2026-12-05"], why: null, suggestions: [
        { date: "2026-12-04", title: "Lasagne", slug: "lasagne", recipe_id: null, ingredients: ["mince"], quick: false, why: "You've had it 9 times" },
        { date: "2026-12-05", title: "Chicken stir-fry", slug: null, recipe_id: null, ingredients: null, quick: true, why: "Quick, for a busy evening" },
      ] }),
    });
    render(<SuggestWeek start="2026-12-04" />);
    await userEvent.click(screen.getByRole("button", { name: "Suggest the week" }));
    expect(await screen.findByText(/Chicken stir-fry/)).toBeInTheDocument();
    expect(screen.getByText("Quick, for a busy evening")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Accept all" }));
    expect((accepted[0] as { items: unknown[] }).items).toHaveLength(2);
  });
});
