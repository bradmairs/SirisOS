import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { clearResources } from "../api/resource";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { AskLife, DecisionsCard, DoneForYouScreen, EarlyNightCard, EnergyCard, LiveCheckCard, SpendingChecksCard, TogetherCard, TripRecapCard } from "./SmartCards2";

afterEach(() => { clearResources(); vi.restoreAllMocks(); });
const body = (init: RequestInit) => JSON.parse(String(init.body));

describe("SirisOS 12.14", () => {
  it("asks about spending worth a second look", async () => {
    signIn();
    const calls: string[] = [];
    mockFetch({ "/api/v1/spending/checks/": (u) => { calls.push(u); return jsonResponse({ text: u.endsWith("fine") ? "OK: it's fine." : "Added a task for today: Dispute the double charge" }); } });
    render(<SpendingChecksCard items={[
      { id: "twice:t12", kind: "twice", shop: "netflix.com", date: "2026-11-21", amount: 15.99, description: "NETFLIX.COM", title: "Charged twice? $15.99 at NETFLIX.COM", why: "The same amount on 2026-11-20 and 2026-11-21." },
      { id: "new:t14", kind: "new", shop: "jb hi", date: "2026-11-30", amount: 420, description: "JB HI FI", title: "$420.00 at a new place: JB HI FI", why: "You haven't paid them before." }]} />);
    const first = screen.getAllByRole("listitem")[0];
    await userEvent.click(within(first).getByRole("button", { name: "Cancel it" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Dispute the double charge");
    expect(screen.queryByText(/Charged twice/)).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "That's fine" }));
    expect(calls.map((c) => c.split("/").pop())).toEqual(["cancel", "fine"]);
  });

  it("offers what usually comes next as a task", async () => {
    signIn();
    const calls: string[] = [];
    mockFetch({ "/api/v1/together/": (u, init) => { calls.push(`${init.method} ${u}`); return jsonResponse({ text: 'Added "Go to Bunnings" for today.' }); } });
    render(<TogetherCard items={[{ id: "task:garden beds->shop:bunnings", a: "task:garden beds", b: "shop:bunnings", times: 4, of: 5, on: "2026-12-04", task: "Go to Bunnings",
      text: "You usually follow \"garden beds\" tasks with paying at Bunnings: 4 of 5 times." }]} />);
    await userEvent.click(screen.getByRole("button", { name: "Add it as a task" }));
    expect(await screen.findByRole("status")).toHaveTextContent('Added "Go to Bunnings" for today.');
    expect(calls[0]).toBe("POST /api/v1/together/task%3Agarden%20beds-%3Eshop%3Abunnings/task");
  });

  it("asks how a decision turned out and saves it to Siris", async () => {
    signIn();
    const sent: unknown[] = [];
    mockFetch({ "/api/v1/decisions/answer": (_u, init) => { sent.push(body(init)); return jsonResponse({ text: "Saved in the Decision Log." }); } });
    render(<DecisionsCard items={[{ id: "2026-09-02 Removed Authentik.|3 months", date: "2026-09-02", text: "Removed Authentik. *Why:* RAM", stage: "3 months",
      question: "3 months ago you decided: Removed Authentik. How did it turn out?" }]} />);
    await userEvent.type(screen.getByLabelText("How it turned out"), "No regrets.");
    await userEvent.click(screen.getByRole("button", { name: "Save to Siris" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Saved in the Decision Log.");
    expect(sent).toEqual([{ id: "2026-09-02 Removed Authentik.|3 months", text: "No regrets." }]);
  });

  it("tells the week's power story", () => {
    render(<EnergyCard story={{ from: "2026-11-27", to: "2026-12-03", kwh: 154, last_kwh: 126, change_pct: 22, cost: 49.28, last_cost: 40.32, estimated: false,
      top: [{ name: "Study heater", kwh: 56, share: 36 }], tip: "Study heater draws about 1,150 W overnight: 8.1 kWh a night. Is it meant to?" }} />);
    expect(screen.getByText(/22% more than last week/)).toBeInTheDocument();
    expect(screen.getByText(/Is it meant to\?/)).toBeInTheDocument();
    expect(screen.queryByText(/not the whole house/)).not.toBeInTheDocument();
  });

  it("says when the week's power is only some devices, and what each used last week", () => {
    render(<EnergyCard story={{ from: "2026-11-27", to: "2026-12-03", kwh: 28, last_kwh: 14, change_pct: 100, cost: 8.4, last_cost: 4.2, estimated: false, whole_house: false, devices: 2,
      top: [{ name: "TV", kwh: 21, share: 75, last_kwh: 7, cost: 6.3 }], tip: null }} />);
    expect(screen.getByText(/This covers the 2 devices that measure their power, not the whole house/)).toBeInTheDocument();
    expect(screen.getByText("$6.30 · 7.0 kWh last week")).toBeInTheDocument();
  });

  it("protects an early night when sleep is short", async () => {
    signIn();
    mockFetch({ "/api/v1/plan/today": () => jsonResponse({ date: "2026-12-04", readiness: 60, until: "20:15", blocks: [], left: [], free_minutes: 0, tasks: 0, events: [],
      sleep: { debt_h: 5.2, winddown: "20:15", bedtime: "22:15", earlier_min: 75, late: [{ title: "Trivia night", start: "19:30", end: "22:30" }] } }) });
    render(<EarlyNightCard />);
    expect(await screen.findByText(/5.2 hours short on sleep this week/)).toBeInTheDocument();
    expect(screen.getByText(/Trivia night \(19:30–22:30\) runs past that/)).toBeInTheDocument();
  });

  it("runs the live checks and ticks a phone one", async () => {
    signIn();
    const state = { ran: null as string | null, results: [] as unknown[], counts: {}, phone_done: 0,
      phone: [{ id: "offline", title: "Offline", how: "Get ready for offline, then flight mode." }] };
    const ticks: unknown[] = [];
    mockFetch({
      "/api/v1/livecheck/run": () => jsonResponse({ ...state, ran: new Date().toISOString(), counts: { ok: 1, warn: 1, fail: 0 },
        results: [{ name: "Home watch", state: "ok", detail: "6 sensors" }, { name: "Where you are", state: "warn", detail: "no zone" }] }),
      "/api/v1/livecheck/offline": (_u, init) => { ticks.push(body(init)); return jsonResponse({ ...state, phone_done: 1, phone: [{ ...state.phone[0], ok: false, note: "blank" }] }); },
      "/api/v1/livecheck": () => jsonResponse(state),
    });
    render(<LiveCheckCard />);
    await userEvent.click(await screen.findByRole("button", { name: "Run the checks" }));
    expect(await screen.findByText("6 sensors")).toBeInTheDocument();
    expect(screen.getByText(/1 fine, 1 worth a look, 0 broken/)).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Note for Offline"), "blank");
    await userEvent.click(screen.getByRole("button", { name: "Doesn't" }));
    expect(ticks).toEqual([{ ok: false, note: "blank" }]);
    expect(await screen.findByText("Note: blank")).toBeInTheDocument();
  });

  it("lists what was done for you, with undo", async () => {
    signIn();
    const undone: unknown[] = [];
    mockFetch({
      "/api/v1/done-for-you/undo": (_u, init) => { undone.push(body(init)); return jsonResponse({ text: "Undone: turned off light.study." }); },
      "/api/v1/done-for-you": () => jsonResponse({ days: 7, count: 2, sirisai: true, summary: "SirisAI and SirisOS did 2 things for you in the last 7 days.",
        learned: [{ target: "Ollama", how: "restarted ollama", fixes_this_week: 1 }],
        items: [{ id: "ai:1", who: "SirisAI", time: "2026-12-04T01:00:00Z", what: "turned off light.study", why: "presence: nobody home", area: "home", outcome: "done", undo: "ai:1" },
                { id: "log:1", who: "SirisOS", time: "2026-12-04T00:00:00Z", what: "Backed up SirisOS", why: "the nightly backup", area: "backups", outcome: "done", undo: null }] }),
    });
    render(<MemoryRouter><DoneForYouScreen /></MemoryRouter>);
    expect(await screen.findByText("SirisAI and SirisOS did 2 things for you in the last 7 days.")).toBeInTheDocument();
    expect(screen.getByText("Ollama")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Undo/ }));
    expect(await screen.findByText("Undone: turned off light.study.")).toBeInTheDocument();
    expect(undone).toEqual([{ id: "ai:1" }]);
  });

  it("answers a question about your life with a chart", async () => {
    signIn();
    mockFetch({ "/api/v1/ask-your-life": () => jsonResponse({ answer: "In weeks when you slept less, spent on Eating out averaged $96 a week, against $54 in the others (78% more).",
      chart: { type: "bar", unit: "$", points: [{ label: "When you slept less", value: 96 }, { label: "Others", value: 54 }] }, spec: {} }) });
    render(<MemoryRouter><AskLife /></MemoryRouter>);
    await userEvent.click(screen.getByRole("button", { name: "How much did I spend on eating out in weeks I slept badly?" }));
    expect(await screen.findByRole("status")).toHaveTextContent("78% more");
    expect(screen.getByLabelText("When you slept less: $96.00")).toBeInTheDocument();
  });

  it("looks back on a trip", () => {
    render(<MemoryRouter><TripRecapCard recap={{ id: "t1", destination: "Tokyo", start: "2026-12-20", end: "2027-01-04", days: 16, walks: [{ title: "Meiji Shrine", detail: "6 km", day: "2026-12-22" }],
      workouts: 2, spent: 1840.5, top_shops: [{ shop: "Uniqlo Shibuya", amount: 200 }], photos: 14 }} /></MemoryRouter>);
    expect(screen.getByText(/16 days/)).toHaveTextContent("1 walk and 14 photos. 2 workouts. Spent $1,840.50, most at Uniqlo Shibuya.");
  });
});
