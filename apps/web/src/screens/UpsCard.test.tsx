import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { clearResources } from "../api/resource";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { UpsCard } from "./UpsCard";

beforeEach(() => { clearResources(); signIn(); });
afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals(); });

const NOW = { state: "mains", low: false, charging: false, replace_battery: false, overloaded: false, model: "Sample 900", charge: 100, minutes_left: 46, load: 11, watts: 50, volts: 235 };
const ON = { set_up: true, host: "192.0.2.20", answering: true, error: null, at: "2026-12-24T08:00:00+00:00", now: NOW, cut: null, listening: ["192.0.2.20"], cuts: [] };

describe("UpsCard", () => {
  it("shows mains, how long it would last, and that nothing else is listening", async () => {
    mockFetch({ "/api/v1/ups": () => jsonResponse(ON) });
    render(<UpsCard />);
    expect(await screen.findByText("On mains")).toBeInTheDocument();
    expect(screen.getByText("46 min")).toBeInTheDocument();
    expect(screen.getByText(/Only 192.0.2.20 is listening/)).toBeInTheDocument();
    expect(screen.getByText(/No power cuts since/)).toBeInTheDocument();
  });

  it("says so during a power cut, and names the machines that will shut down", async () => {
    mockFetch({ "/api/v1/ups": () => jsonResponse({ ...ON, now: { ...NOW, state: "battery", low: true, charge: 9, minutes_left: 3 }, cut: { start: "2026-12-24T07:20:00+00:00", minutes: 40 }, listening: ["192.0.2.20", "192.0.2.10"] }) });
    render(<UpsCard />);
    expect(await screen.findByText("On battery")).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("The power went out 40 min ago. The battery is nearly out.");
    expect(screen.getByText(/low battery warning: 192.0.2.10\./)).toBeInTheDocument();
  });

  it("connects one, and says why when it can't", async () => {
    let tries = 0;
    let on = false;
    const calls = mockFetch({ "/api/v1/ups": (_u, init) => {
      if (init?.method !== "PUT") return jsonResponse(on ? ON : { set_up: false, cuts: [] });
      if (!tries++) return jsonResponse({ detail: "Nothing at 192.0.2.9 answered." }, 422);
      on = true;
      return jsonResponse(ON);
    } });
    const user = userEvent.setup();
    render(<UpsCard />);
    await user.type(await screen.findByLabelText("Address"), "192.0.2.9");
    await user.click(screen.getByRole("button", { name: "Connect" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Nothing at 192.0.2.9 answered.");
    await user.click(screen.getByRole("button", { name: "Connect" }));
    expect(await screen.findByText("On mains")).toBeInTheDocument();
    expect(calls.filter((c) => c.init.method === "PUT").map((c) => JSON.parse(String(c.init.body)))).toEqual([{ host: "192.0.2.9" }, { host: "192.0.2.9" }]);
  });
});
