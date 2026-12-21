import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../api/client";
import { clearResources } from "../api/resource";
import { copyText, UndoBanner, watchForFailedActions } from "../components/Undo";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { Engineering } from "./Engineering";
import { WeekScreen } from "./Routines";

/** 12.63: what the big test of SirisOS found in the web app. */
describe("12.63: actions that fail say so", () => {
  afterEach(() => clearResources());

  const refuse = (reason: unknown) => {
    const event = new Event("unhandledrejection") as Event & { reason: unknown };
    event.reason = reason;
    act(() => { window.dispatchEvent(event); });
  };

  it("shows a failed change nothing else caught, and stays quiet about reads and signing out", () => {
    const stop = watchForFailedActions();
    render(<UndoBanner />);
    refuse(new ApiError(502, "A read failed"));
    refuse(new ApiError(401, "Sign in", true));
    refuse(new Error("Something else"));
    expect(screen.queryByRole("status")).toBeNull();
    refuse(new ApiError(422, "That date can't be right", true));
    expect(screen.getByRole("status")).toHaveTextContent("That didn't work: That date can't be right");
    stop();
  });

  it("says whether a copy worked", async () => {
    render(<UndoBanner />);
    Object.defineProperty(navigator, "clipboard", { configurable: true, value: undefined });  // not https: there's none
    await act(async () => { expect(await copyText("abc")).toBe(false); });
    expect(screen.getByRole("status")).toHaveTextContent("Couldn't copy");
    const writeText = vi.fn(async () => undefined);
    Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText } });
    await act(async () => { expect(await copyText("abc", "Key copied")).toBe(true); });
    expect(screen.getByRole("status")).toHaveTextContent("Key copied.");
  });

  it("says why a weekend route wasn't kept, and keeps what was typed", async () => {
    signIn();
    mockFetch({
      "/api/v1/weekend/routes": () => jsonResponse({ detail: "A link starts with https://" }, 422),
      "/api/v1/weekend": () => jsonResponse({ days: [], windows: [], routes: [], readiness: null, recover: false, note: null }),
      "/api/v1/": () => jsonResponse({}, 502),
    });
    render(<MemoryRouter><WeekScreen /></MemoryRouter>);
    await userEvent.type(await screen.findByLabelText("Route name"), "Merri Creek");
    await userEvent.click(screen.getAllByRole("button", { name: "Add" })[0]);
    expect(await screen.findByText("A link starts with https://")).toBeInTheDocument();
    expect(screen.getByLabelText("Route name")).toHaveValue("Merri Creek");
  });

  it("goes to Engineering for an address it doesn't have, not a blank page", async () => {
    signIn();
    mockFetch({ "/api/v1/": () => jsonResponse({ apps: [] }) });
    render(<MemoryRouter initialEntries={["/engineering/nothing-here"]}><Routes><Route path="/engineering/*" element={<Engineering />} /></Routes></MemoryRouter>);
    expect(await screen.findByText("Calculators")).toBeInTheDocument();
  });
});
