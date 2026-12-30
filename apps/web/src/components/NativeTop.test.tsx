import { act, render, screen, waitFor } from "@testing-library/react";
import { useRef } from "react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { NativeTop } from "./NativeTop";

type W = { webkit?: unknown; sirisosApp?: unknown; sirisosTop?: (id: unknown) => void };
const w = () => window as unknown as W;
const pressed = vi.fn();

function inApp(top: boolean) {
  const post = vi.fn(async (_: unknown) => null);
  w().webkit = { messageHandlers: { sirisos: { postMessage: post } } };
  w().sirisosApp = { tabs: true, ...(top ? { top: true } : {}) };
  return post;
}

function Bar({ sheet = false, note = false }: { sheet?: boolean; note?: boolean }) {
  const bar = useRef<HTMLElement>(null);
  return <MemoryRouter>
    <header ref={bar}>
      <button data-top="menu" aria-label="Open menu" onClick={() => pressed("menu")} />
      <button data-top="search" aria-label="Search everything" onClick={() => pressed("search")} />
      <button aria-label="Not one of them" />
    </header>
    {sheet && <div role="dialog" />}
    {note && <div className="inapp__banner" />}
    <NativeTop bar={bar} />
  </MemoryRouter>;
}

afterEach(() => { delete w().webkit; delete w().sirisosApp; delete w().sirisosTop; pressed.mockClear(); vi.restoreAllMocks(); });

describe("the iPhone app's own Liquid Glass top buttons", () => {
  it("changes nothing in Safari, or in an app that doesn't draw them", () => {
    const { unmount } = render(<Bar />);
    unmount();
    const post = inApp(false);
    render(<Bar />);
    expect(post).not.toHaveBeenCalled();
    expect(w().sirisosTop).toBeUndefined();
    expect(document.documentElement).not.toHaveClass("native-top");
  });

  it("tells the app its buttons and where they go, presses the page's on a tap, and hides them under a sheet", async () => {
    vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockReturnValue({ top: 70, height: 38, left: 16 } as DOMRect);
    const post = inApp(true);
    const { rerender, unmount } = render(<Bar />);
    expect(document.documentElement).toHaveClass("native-top");
    expect(post).toHaveBeenLastCalledWith({ type: "top", middle: 89, side: 16, hidden: false, buttons: [
      { id: "menu", label: "Open menu", symbol: "line.3.horizontal", leading: true }, { id: "search", label: "Search everything", symbol: "magnifyingglass" }] });
    act(() => { w().sirisosTop!("search"); w().sirisosTop!("nope"); w().sirisosTop!(5); });
    expect(pressed.mock.calls).toEqual([["search"]]);
    rerender(<Bar sheet />);
    await waitFor(() => expect(post.mock.calls.at(-1)![0]).toMatchObject({ hidden: true }));
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    rerender(<Bar />);
    await waitFor(() => expect(post.mock.calls.at(-1)![0]).toMatchObject({ hidden: false }));
    rerender(<Bar note />);   // its close button is where the glass would be
    await waitFor(() => expect(post.mock.calls.at(-1)![0]).toMatchObject({ hidden: true }));
    unmount();
    expect(post).toHaveBeenLastCalledWith({ type: "top", buttons: [], middle: 0, side: 0, hidden: true });
    expect(document.documentElement).not.toHaveClass("native-top");
  });

  it("keeps out of the way where the page has no top bar", () => {
    const post = inApp(true);   // nothing has a size here, as on a wide screen
    render(<Bar />);
    expect(post.mock.calls.at(-1)![0]).toMatchObject({ hidden: true });
  });
});
