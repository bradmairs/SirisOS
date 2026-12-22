import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { clearResources } from "../api/resource";
import { saveActive, type Gym } from "../api/gym";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { GymScreen } from "./Gym";

/** 12.37: SirisGym is SETSTRA now. Once Brad's own SETSTRA has synced, it logs the workouts and this is the overview. */
const GYM: Gym = {
  settings: { unit: "kg", bar: 20, plates: [25, 20, 15, 10, 5, 2.5, 1.25], increment: 2.5, rest_s: 90, current_gym: "home", warmups: true,
    warmup_steps: [], gyms: [{ id: "home", name: "Home", bar: 20, plates: [25, 20], dumbbells: [], stack_step: null }] },
  exercises: [{ id: "bench-press", name: "Bench Press", primary: "chest", secondary: ["triceps"], equipment: "barbell", kind: "weight", custom: false }],
  routines: [{ id: "r1", name: "Push, pull, legs", days: [{ name: "Push", exercises: [{ exercise: "bench-press", sets: 3, reps: "5-8", rest_s: 120 }] }], active: true }],
  active: { routine: "r1", next_day: 0 }, recent: [], week: { week_of: "2026-12-14", sessions: 2, sets_by_muscle: { chest: 6 }, volume: 4800 },
  streak_weeks: 9, total_sessions: 240,
};

afterEach(() => { saveActive(null); clearResources(); });

describe("SETSTRA 12.37", () => {
  it("is called SETSTRA, and logs here as before until the app has synced", async () => {
    signIn();
    mockFetch({ "/api/v1/gym": () => jsonResponse({ ...GYM, setstra: { last_sync: null, app_version: null, removed: 0 } }) });
    render(<MemoryRouter><GymScreen /></MemoryRouter>);
    expect(await screen.findByRole("heading", { name: "SETSTRA" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Start Push" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Routines" })).toBeInTheDocument();
  });

  it("is the overview once SETSTRA syncs: no starting workouts here, every workout and stat kept", async () => {
    signIn();
    mockFetch({ "/api/v1/gym": () => jsonResponse({ ...GYM, setstra: { last_sync: "2026-12-16T07:45:00", app_version: "0.66.2", removed: 0 } }) });
    render(<MemoryRouter><GymScreen /></MemoryRouter>);
    expect(await screen.findByRole("region", { name: "SETSTRA" })).toHaveTextContent("Train in SETSTRA");
    expect(screen.getByText(/Last synced/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Start Push" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Empty workout" })).not.toBeInTheDocument();
    expect(screen.getByText("240 workouts · 9-week streak")).toBeInTheDocument();
    expect(screen.getByRole("list", { name: "Sets by muscle this week" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Overview" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "History" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Progress" })).toBeInTheDocument();
    expect(screen.queryByRole("tab", { name: "Routines" })).not.toBeInTheDocument();
    expect(screen.queryByRole("tab", { name: "Settings" })).not.toBeInTheDocument();
  });

  it("keeps the rest of the page when one card's data is broken (12.67.2)", async () => {
    signIn();
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    const error = vi.spyOn(console, "error").mockImplementation(() => {});
    const broken = [null] as unknown as Gym["recovery"];
    mockFetch({ "/api/v1/gym": () => jsonResponse({ ...GYM, recovery: broken, setstra: { last_sync: "2026-12-16T07:45:00", app_version: "0.66.2", removed: 0 } }) });
    render(<MemoryRouter><GymScreen /></MemoryRouter>);
    expect(await screen.findByRole("region", { name: "SETSTRA" })).toHaveTextContent("Train in SETSTRA");
    expect(screen.getByRole("list", { name: "Sets by muscle this week" })).toBeInTheDocument();
    expect(screen.queryByText("This screen didn't load.")).not.toBeInTheDocument();
    warn.mockRestore();
    error.mockRestore();
  });
});
