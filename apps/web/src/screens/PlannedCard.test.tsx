import { describe, expect, it } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { Planned } from "../api/hub";
import { clearResources } from "../api/resource";
import { UndoBanner } from "../components/Undo";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { PlannedCard } from "./PlannedCard";

const ROWS: Planned[] = [
  { id: "once:3", kind: "once", what: "Turn the Hallway Heater off", when: "at 10:30 pm", on: true, broken: false },
  { id: "when:4", kind: "when", what: "Turn the Kitchen Light on", when: "when Sam gets home", until: "2027-01-03T08:00:00Z", on: true, broken: false },
  { id: "every:9", kind: "every", what: "Turn the Lounge Lamp off every day at 11:00 pm", on: true, broken: false },
];

function setup(rows: Planned[] | null) {
  signIn();
  clearResources();
  let now = rows;
  const answer = (_u: URL | string, init: RequestInit, id?: string) => {
    if (init.method === "PUT") now = now!.map((r) => (r.id === id ? { ...r, ...JSON.parse(String(init.body)) } : r));
    if (init.method === "DELETE") now = now!.filter((r) => r.id !== id);
    return jsonResponse({ guest_mode: now === null, planned: now });
  };
  return mockFetch({ ...Object.fromEntries(ROWS.map((r) => [`/api/v1/assistant/planned/${encodeURIComponent(r.id)}`, (u: string, i: RequestInit) => answer(u, i, r.id)])), "/api/v1/assistant/planned": answer });
}

describe("What SirisAI will do", () => {
  it("lists each kind, and pauses what happens every time", async () => {
    const calls = setup(ROWS);
    const user = userEvent.setup();
    render(<PlannedCard />);
    expect(await screen.findByText("When it happens")).toBeInTheDocument();
    expect(screen.getByText(/When Sam gets home · waits until/)).toBeInTheDocument();
    expect(screen.getAllByRole("switch")).toHaveLength(1);
    await user.click(screen.getByRole("switch"));
    expect(await screen.findByText("Paused")).toBeInTheDocument();
    expect(calls.some((c) => c.init.method === "PUT" && String(c.init.body) === '{"on":false}')).toBe(true);
  });

  it("says when a day is being skipped, before the day and on it", async () => {
    setup([{ ...ROWS[2], when: "skipping tomorrow", last_ran: "2026-12-26T12:00:00Z" }, { ...ROWS[2], id: "every:10", when: "skipping today", on: false }]);
    render(<PlannedCard />);
    expect(await screen.findByText("Skipping tomorrow, then as usual")).toBeInTheDocument();
    expect(screen.getByText("Skipping today, then as usual")).toBeInTheDocument();
    expect(screen.queryByText("Paused")).toBeNull();
  });

  it("cancels one with a moment to undo it", async () => {
    const calls = setup(ROWS);
    const user = userEvent.setup();
    render(<><PlannedCard /><UndoBanner /></>);
    await user.click(await screen.findByRole("button", { name: "Cancel: Turn the Hallway Heater off" }));
    expect(screen.queryByText("At 10:30 pm")).toBeNull();
    await user.click(screen.getByRole("button", { name: /undo/i }));
    expect(await screen.findByText("At 10:30 pm")).toBeInTheDocument();
    expect(calls.some((c) => c.init.method === "DELETE")).toBe(false);
  });

  it("says what you could ask for when there's nothing, and isn't there in guest mode", async () => {
    setup([]);
    const { unmount } = render(<PlannedCard />);
    expect(await screen.findByText(/Nothing's planned/)).toBeInTheDocument();
    unmount();
    const calls = setup(null);
    const { container } = render(<PlannedCard />);
    await waitFor(() => expect(calls.length).toBeGreaterThan(0));
    expect(container).toBeEmptyDOMElement();
  });
});
