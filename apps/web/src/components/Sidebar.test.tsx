import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { workoutName } from "../screens/Health";
import { clearResources } from "../api/resource";
import { mostUsed } from "./Sections";
import { Sidebar } from "./Sidebar";

type Win = { webkit?: unknown };
const Where = () => { const l = useLocation(); return <p>at {l.pathname}{l.hash}</p>; };
function show(onClose = vi.fn()) {
  signIn();
  mockFetch({ "/api/v1/": () => jsonResponse({}) });
  render(<MemoryRouter><Sidebar apps={[]} user="brad" open onClose={onClose} onSignOut={vi.fn()} /><Where /></MemoryRouter>);
  onClose.mockClear();
  fireEvent.click(screen.getByRole("button", { name: "Settings" }));
  return onClose;
}

describe("Settings in the menu", () => {
  afterEach(() => { delete (window as unknown as Win).webkit; });

  it("opens the iPhone app's own settings", async () => {
    const postMessage = vi.fn(async (m: { type: string }) => m.type === "settings");
    (window as unknown as Win).webkit = { messageHandlers: { sirisos: { postMessage } } };
    const onClose = show();
    await waitFor(() => expect(postMessage).toHaveBeenCalledWith({ type: "settings" }));
    expect(onClose).toHaveBeenCalled();
    expect(screen.getByText("at /")).toBeTruthy();
  });

  it("goes to SirisOS's settings in a browser", async () => {
    show();
    expect(await screen.findByText("at /inbox#settings")).toBeTruthy();
  });

  it("and in an app too old to open its own", async () => {
    (window as unknown as Win).webkit = { messageHandlers: { sirisos: { postMessage: async () => null } } };
    show();
    expect(await screen.findByText("at /inbox#settings")).toBeTruthy();
  });

  it("a workout saved under the gym's old name shows its new one", () => {
    expect([workoutName("SirisGym: Push"), workoutName("Running"), workoutName(null)]).toEqual(["SETSTRA: Push", "Running", "Workout"]);
  });
});

describe("A shorter menu", () => {
  const USE = { "/tasks": 20, "/projects": 4, "/gym": 15, "/health": 25, "/budget": 8, "/week": 6, "/work": 18, "/brain": 2, "/links": 1 };
  const usage = (more: object = {}) => ({ on: true, phases: {}, sections: USE, counting_since: "2026-01-01", menu_hidden: [], ...more });
  const menu = async (u: object, at = "/") => {
    clearResources();
    signIn();
    mockFetch({ "/api/v1/home/usage": () => jsonResponse(u), "/api/v1/": () => jsonResponse({}) });
    render(<MemoryRouter initialEntries={[at]}><Sidebar apps={[]} user="brad" open onClose={vi.fn()} onSignOut={vi.fn()} /></MemoryRouter>);
    return within(screen.getByRole("navigation", { name: "Screens" }));
  };
  afterEach(() => { clearResources(); localStorage.clear(); });

  it("keeps the six you use most and folds the rest into their groups", async () => {
    const nav = await menu(usage());
    const server = await nav.findByRole("button", { name: "Server" });
    for (const name of ["Home", "Tasks", "SETSTRA", "Health", "Budget", "Household", "Work"]) expect(nav.getByRole("link", { name })).toBeTruthy();
    for (const name of ["Reviews", "Fitness", "Life Admin", "SirisAI", "Links", "Server"]) expect(nav.queryByRole("link", { name })).toBeNull();
    expect(nav.queryByRole("button", { name: "Work" })).toBeNull();  // nothing folded there
    fireEvent.click(server);
    expect(server.getAttribute("aria-expanded")).toBe("true");
    expect(nav.getByRole("link", { name: "Server" })).toBeTruthy();
    fireEvent.click(server);
    expect(nav.queryByRole("link", { name: "Server" })).toBeNull();
    expect(nav.getByRole("button", { name: "Settings" })).toBeTruthy();
  });

  it("always shows the one you're in", async () => {
    const nav = await menu(usage(), "/trails");
    await nav.findByRole("button", { name: "Server" });
    expect(nav.getByRole("link", { name: "Fitness" })).toBeTruthy();
  });

  it("shows everything until there's a week to go on", async () => {
    const nav = await menu(usage({ sections: { "/tasks": 2 } }));
    expect(nav.getByRole("link", { name: "Server" })).toBeTruthy();
    expect(nav.queryByRole("button", { name: "Server" })).toBeNull();
    const now = new Date("2026-12-25T10:00:00");
    expect(mostUsed(usage({ counting_since: "2026-12-20" }), new Set(), now)).toBeNull();
    expect(mostUsed(usage({ counting_since: null }), new Set(), now)).toBeNull();
    expect([...mostUsed(usage(), new Set(["health"]), now)!]).toEqual(["home", "tasks", "work", "gym", "budget", "household", "brain"]);
  });
});
