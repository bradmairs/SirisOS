import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { HomeCore, powerNow } from "./HomeCore";
import { localDay } from "../api/day";
import type { Power } from "../api/power";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";

const readiness = { score: 82, band: "Good", advice: "", summary: "", contributors: [], locked: true, early: false };
const today = { readiness, energy: { now: 63.6, estimated: false }, strain: { today: 9.4, target: [8, 12], status: "in range" }, sleep: { date: localDay(), hours: 7.4 } };
const task = (id: string, area: string) => ({ id, title: id, source: "sirisos", area });
const groups = { overdue: [task("a", "work")], today: [task("b", "personal"), task("c", "personal")], week: [], later: [], someday: [] };

function show(over: { health?: unknown; power?: unknown; hideMine?: boolean; still?: boolean; area?: "work" | "personal" } = {}) {
  mockFetch({
    "/api/v1/health/today": () => jsonResponse(over.health ?? today),
    "/api/v1/tasks": () => jsonResponse({ groups, counts: { overdue: 1, today: 2, week: 0, later: 0, someday: 0 } }),
    "/api/v1/power": () => jsonResponse(over.power ?? { available: true, configured: true, house_watts: 1240, power: [], meters: [], today_kwh: 3, method: null }),
  });
  render(<MemoryRouter><HomeCore hud={{ weather: { temperature_c: 21.6, conditions: "cloudy" } } as never} energy={null} hideMine={!!over.hideMine} still={!!over.still} area={over.area} /></MemoryRouter>);
}

describe("Home's core", () => {
  beforeEach(() => signIn("brad"));
  afterEach(() => vi.unstubAllGlobals());

  it("shows readiness, battery and strain, with the four readouts beside it", async () => {
    show();
    expect(await screen.findByRole("link", { name: "Readiness 82, Good; battery 64; strain 9.4" })).toHaveAttribute("href", "/health");
    expect(screen.getByRole("link", { name: "Weather: 22 degrees, cloudy" })).toBeInTheDocument();
    expect(await screen.findByRole("link", { name: "3 tasks left today" })).toHaveAttribute("href", "/tasks");
    expect(within(await screen.findByRole("link", { name: "Slept 7 hours 24 minutes" })).getByText("7h 24")).toBeInTheDocument();
    expect(await screen.findByRole("link", { name: "Power: the house is using 1.2 kW" })).toHaveAttribute("href", "/house");
  });

  it("counts the tasks the Tasks card would: work's in work hours", async () => {
    show({ area: "work" });
    expect(await screen.findByRole("link", { name: "1 task left today" })).toBeInTheDocument();
  });

  it("says when no sleep was recorded, and doesn't pass an older night off as last night", async () => {
    show({ health: { ...today, readiness: { ...readiness, without_sleep: { label: "Without last night's sleep", text: "", waiting: false } }, sleep: { date: "2020-01-01", hours: 8 } } });
    expect(await screen.findByText("Without last night's sleep")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Sleep: none recorded last night" })).toHaveTextContent("–");
  });

  it("shows a missing score as missing, not as nought", async () => {
    show({ health: { readiness: null, energy: today.energy, strain: null, sleep: null } });
    expect(await screen.findByText("No score yet")).toBeInTheDocument();
    expect(screen.queryByText("0")).not.toBeInTheDocument();
  });

  it("keeps what's yours hidden in guest mode", async () => {
    show({ hideMine: true });
    expect(await screen.findByRole("link", { name: "Power: the house is using 1.2 kW" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "SirisAI" })).toBeInTheDocument();
    for (const hidden of [/readiness/i, /tasks/i, /sle(ep|pt)/i]) expect(screen.queryByRole("link", { name: hidden })).not.toBeInTheDocument();
  });

  it("holds still at night", async () => {
    show({ still: true });
    expect(await screen.findByRole("link", { name: /Readiness 82/ })).toHaveClass("core--still");
  });
});

describe("the power readout", () => {
  const p = (over: Partial<Power>): Power => ({ available: true, configured: true, house_watts: null, solar_watts: null, power: [], meters: [], today_kwh: null, method: null, ...over });
  it("never passes a few plugs off as the house", () => {
    expect(powerNow(p({ today_kwh: 3.24, covers: { whole_house: false, devices: 4 } }), null)).toMatchObject({ value: "3.2 kWh", label: "4 devices", say: "Power: 3.2 kWh today on the 4 devices measured" });
    expect(powerNow(p({ today_kwh: 12.6, covers: { whole_house: true, devices: 4 } }), null)).toMatchObject({ value: "13 kWh", label: "Today" });
  });
  it("falls back to the price, then to nothing", () => {
    expect(powerNow(null, { configured: true, cheap_now: true } as never).value).toBe("Cheap");
    expect(powerNow(p({ configured: false }), null).value).toBe("–");
  });
});
