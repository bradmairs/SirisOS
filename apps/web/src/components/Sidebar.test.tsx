import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { workoutName } from "../screens/Health";
import { clearResources } from "../api/resource";
import { SECTIONS } from "./Sections";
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

describe("The whole menu", () => {
  afterEach(() => { clearResources(); localStorage.clear(); });

  it("shows every section whatever you use most", async () => {
    clearResources();
    signIn();
    mockFetch({
      "/api/v1/home/usage": () => jsonResponse({ on: true, phases: {}, menu_hidden: ["brain"], counting_since: "2026-01-01",
        sections: { "/tasks": 20, "/gym": 15, "/health": 25, "/budget": 8, "/week": 6, "/work": 18 } }),
      "/api/v1/": () => jsonResponse({}),
    });
    render(<MemoryRouter><Sidebar apps={[]} user="brad" open onClose={vi.fn()} onSignOut={vi.fn()} /></MemoryRouter>);
    const nav = within(screen.getByRole("navigation", { name: "Screens" }));
    const brain = SECTIONS.flatMap((g) => g.sections).find((s) => s.id === "brain")!;
    await waitFor(() => expect(nav.queryByRole("link", { name: brain.label })).toBeNull());  // the usage has come in
    for (const g of SECTIONS) {
      if (g.heading) expect(nav.queryByRole("button", { name: g.heading })).toBeNull();
      for (const s of g.sections) if (s.id !== "brain") expect(nav.getByRole("link", { name: s.label })).toBeTruthy();
    }
  });
});
