import { act, render, screen } from "@testing-library/react";
import { useEffect } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { PullToRefresh, damp } from "./PullToRefresh";

function touch(type: string, y: number, target: EventTarget = window, x = 100) {
  const e = new Event(type, { bubbles: true, cancelable: true });
  Object.defineProperty(e, "touches", { value: type === "touchend" ? [] : [{ clientX: x, clientY: y }] });
  target.dispatchEvent(e);
  return e;
}

function pull(by: number, target: EventTarget = window) {
  let moved: Event | null = null;
  act(() => {
    touch("touchstart", 100, target);
    for (let y = 110; y <= 100 + by; y += 10) moved = touch("touchmove", y, target);
  });
  act(() => { touch("touchend", 0, target); });
  return moved as Event | null;
}

let mounts = 0;
function Page() {
  useEffect(() => { mounts += 1; }, []);
  return <p>The page</p>;
}

afterEach(() => {
  mounts = 0;
  Object.defineProperty(window, "scrollY", { value: 0, configurable: true });
  vi.useRealTimers();
});

describe("PullToRefresh (12.43.1)", () => {
  it("refreshes the page, and only the page, when pulled far enough", async () => {
    vi.useFakeTimers();
    const refresh = vi.fn(() => Promise.resolve());
    render(<PullToRefresh onRefresh={refresh}><Page /></PullToRefresh>);
    expect(mounts).toBe(1);
    const moved = pull(200);
    expect(moved?.defaultPrevented).toBe(true);  // the app's own pull, which moved the top bar too, is held off
    expect(screen.getByRole("status")).toHaveTextContent("Refreshing");
    expect(mounts).toBe(2);  // drawn again
    await act(async () => { await vi.advanceTimersByTimeAsync(600); });
    expect(refresh).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
  });

  it("does nothing for a short pull", () => {
    const refresh = vi.fn(() => Promise.resolve());
    render(<PullToRefresh onRefresh={refresh}><Page /></PullToRefresh>);
    pull(60);
    expect(refresh).not.toHaveBeenCalled();
    expect(mounts).toBe(1);
  });

  it("leaves the page alone when it's scrolled down, or the touch is on a map", () => {
    const refresh = vi.fn(() => Promise.resolve());
    render(<PullToRefresh onRefresh={refresh}><div role="application" aria-label="Map" /></PullToRefresh>);
    pull(200, screen.getByRole("application"));
    Object.defineProperty(window, "scrollY", { value: 300, configurable: true });
    const moved = pull(200);
    expect(moved?.defaultPrevented).toBe(false);
    expect(refresh).not.toHaveBeenCalled();
  });

  it("damps the pull", () => {
    expect(damp(-10)).toBe(0);
    expect(damp(100)).toBe(50);
    expect(damp(1000)).toBe(110);
  });
});
