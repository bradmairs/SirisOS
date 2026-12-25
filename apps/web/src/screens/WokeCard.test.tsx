import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { clearResources } from "../api/resource";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { WokeCard } from "./WokeCard";

const WOKE = { guest_mode: false, available: true, chosen: false, sensors: { temperature: ["sensor.bed_temp"], noise: [], movement: ["binary_sensor.bed"] },
  choices: { temperature: [{ id: "sensor.bed_temp", name: "Bedroom temperature" }, { id: "sensor.lounge", name: "Lounge temperature" }], noise: [], movement: [{ id: "binary_sensor.bed", name: "Bedroom motion" }] },
  text: "Warmth looks likeliest.", causes: [{ kind: "warm", likely: true, text: "The room was over 21° for 7 of 10 wake-ups." }, { kind: "movement", likely: false, text: "Movement doesn't stand out." }],
  nights: 12, wakeups: 10, read: 12, recent: [{ day: "2026-12-24", wakes: [{ at: "2026-12-24T03:10", minutes: 12, temperature: 22.4, noise: null, movement: true }] }] };

describe("What woke you", () => {
  beforeEach(signIn);
  afterEach(() => { clearResources(); localStorage.clear(); });

  it("says what's likely, shows the last wake-ups, and changes the sensors", async () => {
    const calls = mockFetch({ "/api/v1/health/woke/sensors": () => jsonResponse({ ...WOKE, chosen: true }), "/api/v1/health/woke": () => jsonResponse(WOKE) });
    render(<WokeCard />);
    expect(await screen.findByText("The room was over 21° for 7 of 10 wake-ups.")).toBeTruthy();
    expect(screen.getByText("3:10am, for 12 min")).toBeTruthy();
    expect(screen.getByText("22.4° · movement just before")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Sensors" }));
    expect(screen.getByText(/picked by their names/)).toBeTruthy();
    fireEvent.click(screen.getByLabelText("Lounge temperature"));
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(JSON.parse(String(calls.find((c) => c.init.method === "PUT")!.init.body))).toEqual({ temperature: ["sensor.lounge"], noise: [], movement: ["binary_sensor.bed"] });
  });

  it("asks for sensors when there are none, and isn't there without Home Assistant", async () => {
    mockFetch({ "/api/v1/health/woke": () => jsonResponse({ ...WOKE, sensors: { temperature: [], noise: [], movement: [] }, causes: [], recent: [] }) });
    const { unmount } = render(<WokeCard />);
    expect(await screen.findByText(/Choose your bedroom's sensors/)).toBeTruthy();
    unmount(); clearResources();
    const calls = mockFetch({ "/api/v1/health/woke": () => jsonResponse({ guest_mode: false, available: false }) });
    const { container } = render(<WokeCard />);
    await waitFor(() => expect(calls.length).toBe(1));
    expect(container.textContent).toBe("");
  });
});
