import { act, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { Dock, nativeTabs } from "./Dock";
import { nativeTabBar } from "../api/nativeApp";
import { session } from "../api/client";
import { mockFetch, signIn } from "../test/helpers";

type W = { webkit?: unknown; sirisosApp?: unknown; sirisosTab?: (to: string) => void };
const w = () => window as unknown as W;

function inApp(tabs: boolean) {
  const postMessage = vi.fn(async () => null);
  w().webkit = { messageHandlers: { sirisos: { postMessage } } };
  if (tabs) w().sirisosApp = { tabs: true };
  return postMessage;
}

function Where() {
  return <p data-testid="where">{useLocation().pathname}</p>;
}

function show(path = "/", hidden = false) {
  signIn();
  mockFetch({});
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Dock hidden={hidden} />
      <Routes><Route path="*" element={<Where />} /></Routes>
    </MemoryRouter>,
  );
}

type Sent = { type: string; tabs: { to: string; label: string; symbol: string; badge?: string }[]; active: number; hidden: boolean };
const last = (post: ReturnType<typeof inApp>) => (post.mock.calls.at(-1) as unknown as [Sent])[0];

afterEach(() => {
  delete w().webkit;
  delete w().sirisosApp;
  delete w().sirisosTab;
  session.clear();
  document.body.innerHTML = "";
  vi.unstubAllGlobals();
});

describe("the iPhone app's own Liquid Glass tab bar (12.47)", () => {
  it("marks the page while the app's own bar is up, so the composer sits just above it (12.59.2)", () => {
    inApp(true);
    const { unmount } = show();
    expect(document.documentElement.classList.contains("native-tabs")).toBe(true);
    unmount();
    expect(document.documentElement.classList.contains("native-tabs")).toBe(false);
  });

  it("leaves the page unmarked with the web dock", () => {
    show();
    expect(document.documentElement.classList.contains("native-tabs")).toBe(false);
  });

  it("says which page it's on, so the app knows when you're in a workout", async () => {
    const post = inApp(true);
    show("/tasks?new=1");
    await waitFor(() => expect((last(post) as Sent & { path?: string }).path).toBe("/tasks?new=1"));
    act(() => w().sirisosTab!("/tasks"));
    await waitFor(() => expect((last(post) as Sent & { path?: string }).path).toBe("/tasks"));
  });

  it("is only on when the app says it draws the bar", () => {
    expect(nativeTabBar()).toBe(false);
    inApp(false);
    expect(nativeTabBar()).toBe(false);   // an app older than 0.17.0, or iOS before 26
    inApp(true);
    expect(nativeTabBar()).toBe(true);
  });

  it("keeps the web bar in Safari and in an older app", () => {
    inApp(false);
    show();
    expect(screen.getByRole("navigation", { name: "Main" })).toBeTruthy();
  });

  it("draws no bar on the page, and sends the app the tabs with SF Symbols", async () => {
    const post = inApp(true);
    show("/brain");
    expect(screen.queryByRole("navigation", { name: "Main" })).toBeNull();
    await waitFor(() => expect(post).toHaveBeenCalled());
    const sent = last(post);
    expect(sent.type).toBe("tabs");
    expect(sent.tabs.slice(0, 3)).toEqual([
      { to: "/", label: "Home", symbol: "house" },
      { to: "/assistant", label: "SirisAI", symbol: "sparkles" },
      { to: "/brain", label: "Siris", symbol: "brain" },
    ]);
    expect(sent.active).toBe(2);
    expect(sent.hidden).toBe(false);
  });

  it("opens the tab the app's bar was tapped on", async () => {
    const post = inApp(true);
    show("/");
    await waitFor(() => expect(post).toHaveBeenCalled());
    act(() => w().sirisosTab!("/assistant"));
    expect(screen.getByTestId("where").textContent).toBe("/assistant");
    await waitFor(() => expect(last(post).active).toBe(1));
  });

  it("asks the app to hide its bar in a workout, and while a sheet or the menu is open", async () => {
    const post = inApp(true);
    const { unmount } = show("/gym/workout", true);
    await waitFor(() => expect(last(post).hidden).toBe(true));
    unmount();

    show("/");
    await waitFor(() => expect(last(post).hidden).toBe(false));
    const sheet = document.createElement("div");
    sheet.setAttribute("role", "dialog");
    act(() => { document.body.appendChild(sheet); });
    await waitFor(() => expect(last(post).hidden).toBe(true));
    act(() => { sheet.remove(); });
    await waitFor(() => expect(last(post).hidden).toBe(false));
  });

  it("falls back to a grid for a screen with no symbol, and carries the badge", () => {
    expect(nativeTabs([{ to: "/brain", label: "Siris" }, { to: "/new", label: "New" }], { "/brain": "2 waiting in the brain" })).toEqual([
      { to: "/brain", label: "Siris", symbol: "brain", badge: "2 waiting in the brain" },
      { to: "/new", label: "New", symbol: "square.grid.2x2" },
    ]);
  });
});
