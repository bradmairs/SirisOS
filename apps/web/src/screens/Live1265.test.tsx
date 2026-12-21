import { afterEach, describe, expect, it, vi } from "vitest";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { clientId } from "../api/client";
import { keysFor, startLive } from "../api/live";
import { clearResources, useResource } from "../api/resource";
import { UndoBanner } from "../components/Undo";
import { TasksScreen } from "./Tasks";

const task = (id: string, title: string, due: string | null) => ({ id: `sirisos:${id}`, source: "sirisos", title, detail: null, due, time: null, repeat: "none", group: "today", area: "personal", area_set: true });
const list = (today: ReturnType<typeof task>[]) => ({ date: "2026-12-21", weekend: false, hidden_work: 0, counts: { overdue: 0, today: today.length, week: 0, later: 0, someday: 0 }, groups: { overdue: [], today, week: [], later: [], someday: [] } });

afterEach(() => vi.useRealTimers());

describe("several tasks at once (12.65)", () => {
  it("picks some, moves them together and offers Undo", async () => {
    signIn(); clearResources();
    let undone = false;
    const calls = mockFetch({
      "/api/v1/tasks/many": () => jsonResponse({ changed: 2, missing: 0, undo: "batch1" }),
      "/api/v1/changes/batch1/undo": () => { undone = true; return jsonResponse({ undone: 2, text: "Tasks: 2 changes undone" }); },
      "/api/v1/tasks/lists": () => jsonResponse({ lists: [] }),
      "/api/v1/tasks": () => jsonResponse(list([task("a", "Mow", "2026-12-21"), task("b", "Edge", "2026-12-21"), task("c", "Rake", "2026-12-21")])),
    });
    const user = userEvent.setup();
    render(<MemoryRouter><TasksScreen /><UndoBanner /></MemoryRouter>);
    await user.click(await screen.findByRole("button", { name: "Select" }));
    const bar = screen.getByRole("toolbar");
    expect(within(bar).getByRole("button", { name: "Delete" })).toBeDisabled();
    await user.click(screen.getByRole("checkbox", { name: "Mow" }));
    await user.click(screen.getByRole("button", { name: "All 3" }));
    await user.click(screen.getByRole("checkbox", { name: "Rake" }));
    expect(within(bar).getByText("2 picked")).toBeInTheDocument();
    await user.click(within(bar).getByRole("button", { name: "Move" }));
    await user.click(within(bar).getByRole("button", { name: "Next week" }));
    await waitFor(() => expect(screen.queryByRole("toolbar")).toBeNull());
    const sent = calls.find((c) => c.url.endsWith("/many"))!;
    expect(JSON.parse(String(sent.init.body))).toEqual({ ids: ["sirisos:a", "sirisos:b"], action: "move", until: "next-week" });
    await user.click(await screen.findByRole("button", { name: "Undo" }));
    await waitFor(() => expect(undone).toBe(true));
  });
});

describe("live updates (12.65)", () => {
  it("fetches again what another device changed, and leaves out its own changes", async () => {
    signIn(); clearResources();
    let push: (text: string) => void = () => undefined;
    let fetched = 0;
    const calls = mockFetch({
      "/api/v1/live": () => new Response(new ReadableStream({ start(c) { push = (t) => c.enqueue(new TextEncoder().encode(t)); } }), { headers: { "content-type": "text/event-stream; charset=utf-8" } }),
    });
    const Shows = () => <p>{useResource("tasks:list", async () => { fetched += 1; return fetched; }, { persist: false }).data}</p>;
    render(<Shows />);
    await screen.findByText("1");
    const stop = startLive();
    await waitFor(() => expect(calls).toHaveLength(1));
    const say = (body: object) => act(async () => { push(`data: ${JSON.stringify({ at: "x-1", ...body })}\n\n`); await new Promise((r) => setTimeout(r, 30)); });
    await say({ lists: ["tasks"], by: [clientId] });
    await say({ lists: ["gym"], by: ["other"] });
    expect(fetched).toBe(1);
    await say({ lists: ["tasks"], by: ["other", clientId] });
    expect(await screen.findByText("2")).toBeInTheDocument();
    stop();
    expect((calls[0].init.signal as AbortSignal).aborted).toBe(true);
    expect(keysFor(["*", "tasks"])).toBe("all");
    expect(keysFor(["read-later"])).toEqual(["read-later"]);
  });
});
