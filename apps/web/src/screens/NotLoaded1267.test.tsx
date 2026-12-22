import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import type { ReactElement } from "react";
import { clearResources } from "../api/resource";
import { InboxScreen, resetInbox } from "../components/Inbox";
import { Cards } from "../components/WidgetBoundary";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { BudgetScreen } from "./Budget";
import { HabitsView } from "./HealthMind";
import { HomeTimes } from "./HomeTimes";
import { WeekScreen } from "./Routines";
import { SiteVisitScreen } from "./SiteVisit";
import { TodayTimeline } from "./TodayTimeline";

const down = () => jsonResponse({ detail: "SirisAI isn't connected." }, 503);
const show = (el: ReactElement) => render(<MemoryRouter>{el}</MemoryRouter>);
const saves = (calls: { url: string; init: RequestInit }[]) => calls.filter((c) => c.init.method === "PUT");

beforeEach(() => { clearResources(); localStorage.clear(); resetInbox(); signIn(); });

describe("What couldn't be loaded says so, and is never saved over (12.67.5)", () => {
  it("a budget that didn't load can't be edited, and loads when tried again", async () => {
    let up = false;
    const line = { id: "e1", name: "Rent", amount: 2000, every: "monthly" };
    const calls = mockFetch({ "/api/v1/budget": () => (up ? jsonResponse({ currency: "AUD", income: [], sections: { expenses: [line], savings: [], spending: [] }, history: [], totals: {} }) : down()) });
    show(<BudgetScreen />);
    expect(await screen.findByText(/Couldn't load your budget/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Add/ })).not.toBeInTheDocument();
    up = true;
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByDisplayValue("Rent")).toBeInTheDocument();
    expect(saves(calls)).toHaveLength(0);
  });

  it("times of day that didn't load aren't shown as the defaults", async () => {
    mockFetch({ "/api/v1/home/schedule": down });
    show(<HomeTimes onClose={() => undefined} onSaved={() => undefined} />);
    expect(await screen.findByText(/Couldn't load your times of day/)).toBeInTheDocument();
    expect(screen.queryByLabelText("Work · Daytime, weekdays")).not.toBeInTheDocument();
  });

  it("a route or bin can't be added until the list has loaded: adding saves the whole list", async () => {
    mockFetch({ "/api/v1/routines": down });
    show(<WeekScreen />);
    expect(await screen.findByText(/Couldn't load your routes/)).toBeInTheDocument();
    expect(await screen.findByText(/Couldn't load your bins/)).toBeInTheDocument();
    expect(screen.queryByLabelText("Route name")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("A collection day")).not.toBeInTheDocument();
  });

  it("an inbox and a day that didn't load aren't called empty", async () => {
    mockFetch({ "/api/v1/": down });
    show(<><InboxScreen /><TodayTimeline /></>);
    expect(await screen.findByText(/Couldn't load your inbox/)).toBeInTheDocument();
    expect(await screen.findByText(/Couldn't load your day/)).toBeInTheDocument();
    expect(screen.queryByText("Nothing needs you right now.")).not.toBeInTheDocument();
    expect(screen.queryByText(/Nothing in the calendar/)).not.toBeInTheDocument();
  });

  it("a site visit that didn't load doesn't wait for ever", async () => {
    mockFetch({ "/api/v1/site-visit": down });
    show(<SiteVisitScreen />);
    expect(await screen.findByText(/Couldn't load your site visits: SirisAI isn't connected/)).toBeInTheDocument();
  });

  it("one card that fails leaves the rest of the page", () => {
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    vi.spyOn(console, "warn").mockImplementation(() => undefined);
    const Broken = (): ReactElement => { throw new Error("no such field"); };
    render(<Cards><p>First</p><Broken />{false}<span>Last</span></Cards>);
    expect(screen.getByText("First")).toBeInTheDocument();
    expect(screen.getByText("Last")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("This card couldn't be shown");
    vi.restoreAllMocks();
  });
});

describe("Fixing a habit's past day (12.67.5)", () => {
  it("opens the days from the strip, and changes the one tapped", async () => {
    const habit = { id: "h1", name: "Read", created: "2026-11-01", streak: 0, best: 0, today: false, rate: 50, days: [], when: "Every day",
      month: [{ date: "2026-11-30", done: false }, { date: "2026-12-01", done: true }] };
    const calls = mockFetch({ "/api/v1/mind/habits": () => jsonResponse({ habits: [habit], stopped: [] }) });
    show(<HabitsView />);
    const strip = await screen.findByRole("button", { name: "Read, the last 30 days: 1 done. Change a day" });
    expect(screen.queryByRole("group", { name: "Read: change a day" })).not.toBeInTheDocument();
    await userEvent.click(strip);
    const days = within(screen.getByRole("group", { name: "Read: change a day" })).getAllByRole("button");
    expect(days.map((d) => d.textContent)).toEqual(["30", "1"]);
    expect(days[0]).toHaveStyle({ gridColumnStart: "1" });  // 30 November 2026 is a Monday
    await userEvent.click(days[0]);
    const sent = calls.find((c) => c.init.method === "POST" || c.init.method === "PUT");
    expect(JSON.parse(String(sent?.init.body))).toMatchObject({ date: "2026-11-30", done: true });
  });
});
