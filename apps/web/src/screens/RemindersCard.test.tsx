import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { TasksScreen } from "./Tasks";
import { CHANGES_TASKS } from "../api/nativeApp";
import type { RemindersStatus, TaskItem, TaskList } from "../api/tasks";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";

const item = (over: Partial<TaskItem>): TaskItem => ({ id: "sirisos:a", source: "sirisos", title: "x", detail: null, due: null, time: null, repeat: "none", group: "someday", list: "Reminders", ...over });
const GROUPS = ["overdue", "today", "week", "later", "someday"] as const;
function listOf(items: TaskItem[]): TaskList {
  const groups = Object.fromEntries(GROUPS.map((g) => [g, items.filter((t) => t.group === g)])) as TaskList["groups"];
  return { date: "2026-12-26", groups, counts: Object.fromEntries(GROUPS.map((g) => [g, groups[g].length])) as TaskList["counts"], reminders: true };
}
const LIST = listOf([
  item({ id: "sirisos:milk", title: "Milk", list: "Groceries" }),
  item({ id: "sirisos:tiles", title: "Choose tiles", project: "Kitchen Renovation", project_set: false }),
  item({ id: "sirisos:filter", title: "Water filter", repeat_words: "Every 3 months", waiting: true, list: null }),
]);
const ON: RemindersStatus = { state: "on", last_sync: new Date().toISOString(), phone: "iPhone", problem: null, waiting: 0, default_list: "Reminders", checked: false, errors: [], held: [],
  move: { at: "2026-12-26T00:00:00Z", total: 2, arrived: 2, tasks: [{ title: "Pay rego", due: "2026-12-30", how: "moved" }, { title: "Call Mum", due: null, how: "there" }] } };
const PROJECTS = { available: true, projects: [{ title: "Kitchen Renovation", status: "active" }, { title: "Home Lab", status: "active" }, { title: "Old", status: "done" }] };

function serve(status: RemindersStatus, more: Record<string, () => Response> = {}) {
  signIn();
  return mockFetch({ ...more, "/api/v1/tasks/reminders": () => jsonResponse(status), "/api/v1/tasks": () => jsonResponse(LIST), "/api/v1/siris-projects": () => jsonResponse(PROJECTS) });
}

afterEach(() => vi.restoreAllMocks());

describe("Apple Reminders on the Tasks page", () => {
  it("shows how the move went, each one, and puts the card away", async () => {
    let status = ON;
    const calls = serve(status, { "/api/v1/tasks/reminders/checked": () => { status = { ...ON, checked: true }; return jsonResponse(status); } });
    const user = userEvent.setup();
    render(<TasksScreen />);
    const card = await screen.findByRole("region", { name: "Moved to Apple Reminders" });
    expect(within(card).getByText(/All 2 SirisOS tasks got there/)).toBeInTheDocument();
    await user.click(within(card).getByRole("button", { name: "Check each one" }));
    expect(within(card).getByText(/Was there already/)).toBeInTheDocument();
    await user.click(within(card).getByRole("button", { name: "Looks right" }));
    await waitFor(() => expect(calls.some((c) => c.url.endsWith("/reminders/checked"))).toBe(true));
  });

  it("asks before undoing the move", async () => {
    const calls = serve(ON, { "/api/v1/tasks/reminders/undo": () => jsonResponse({ back: 0, text: "Tasks are SirisOS's own again." }) });
    const ask = vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValueOnce(true);
    const user = userEvent.setup();
    render(<TasksScreen />);
    const button = await screen.findByRole("button", { name: "Undo the move" });
    await user.click(button);
    expect(calls.some((c) => c.url.endsWith("/undo"))).toBe(false);
    await user.click(button);
    await waitFor(() => expect(calls.some((c) => c.url.endsWith("/undo"))).toBe(true));
    expect(ask).toHaveBeenCalledTimes(2);
  });

  it("asks what to do when many went at once, and says when it can't get there", async () => {
    const calls = serve({ ...ON, checked: true, held: ["A", "B", "C", "D", "E", "F"], problem: "SirisOS isn't allowed to use Reminders on your iPhone." },
      { "/api/v1/tasks/reminders/held": () => jsonResponse({ tasks: 6, text: "6 tasks will go back." }) });
    const user = userEvent.setup();
    render(<TasksScreen />);
    expect(await screen.findByText(/isn't allowed to use Reminders/)).toBeInTheDocument();
    expect(screen.getByText(/A, B, C, D and 2 more/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Put them back in Reminders" }));
    await waitFor(() => expect(JSON.parse(String(calls.find((c) => c.url.endsWith("/held"))!.init.body))).toEqual({ action: "restore" }));
  });

  it("shows tasks by list and by project, and changes a project in SirisOS", async () => {
    const calls = serve({ ...ON, checked: true }, { "/api/v1/tasks/sirisos%3Amilk": () => jsonResponse({}) });
    const user = userEvent.setup();
    render(<TasksScreen />);
    await user.click(await screen.findByRole("button", { name: "By list" }));
    expect(within(screen.getByRole("region", { name: "Groceries" })).getByText("Milk")).toBeInTheDocument();
    const waiting = screen.getByRole("region", { name: "On its way to Reminders" });
    expect(within(waiting).getByLabelText("On its way to Apple Reminders")).toBeInTheDocument();
    expect(within(waiting).getByLabelText("Repeats every 3 months")).toBeInTheDocument();
    await user.click(await screen.findByRole("button", { name: "By project" }));
    expect(within(screen.getByRole("region", { name: "Kitchen Renovation" })).getByText("Choose tiles")).toBeInTheDocument();
    const choose = screen.getByLabelText("Project for Milk");
    expect(within(choose).queryByText("Old")).not.toBeInTheDocument();  // finished
    await user.selectOptions(choose, "Home Lab");
    await waitFor(() => expect(JSON.parse(String(calls.find((c) => c.init.method === "PATCH")!.init.body))).toEqual({ project: "Home Lab" }));
  });

  it("tells the iPhone app once after a few changes", async () => {
    const sent = vi.fn(() => Promise.resolve(null));
    const w = window as unknown as { webkit?: unknown };
    w.webkit = { messageHandlers: { sirisos: { postMessage: sent } } };
    try {
      serve({ ...ON, checked: true }, { "/api/v1/tasks/sirisos%3Amilk": () => jsonResponse({}) });
      const user = userEvent.setup();
      render(<TasksScreen />);
      const choose = await screen.findByLabelText("Project for Milk");
      await user.selectOptions(choose, "Home Lab");
      await user.selectOptions(await screen.findByLabelText("Project for Milk"), "Kitchen Renovation");
      await waitFor(() => expect(sent.mock.calls.filter((c) => (c as unknown[])[0] && ((c as unknown[])[0] as { type: string }).type === "tasks")).toHaveLength(1), { timeout: 3000 });
    } finally {
      delete w.webkit;
    }
    expect(CHANGES_TASKS.test("/api/v1/wrapup")).toBe(true);
    expect(CHANGES_TASKS.test("/api/v1/gym/active")).toBe(false);
  });
});
