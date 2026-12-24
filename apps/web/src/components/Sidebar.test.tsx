import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { workoutName } from "../screens/Health";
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
