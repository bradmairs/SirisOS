import { beforeEach, describe, expect, it } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, useLocation } from "react-router-dom";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { JUMPS, Shortcuts } from "./shortcuts";

function Where() { return <p data-testid="where">{useLocation().pathname}</p>; }
const show = () => render(<MemoryRouter><Shortcuts /><Where /><input aria-label="Other field" /></MemoryRouter>);
const at = () => screen.getByTestId("where").textContent;
const idle = { running: null, paused: null, today_h: 0, recent: [{ what: "Kialla design", code: "K12" }], codewords: [], round_min: 0, at: "" };

describe("Keyboard shortcuts", () => {
  beforeEach(() => { localStorage.clear(); signIn(); mockFetch({}); });

  it("jumps with G then a letter, and only then", async () => {
    show();
    await userEvent.keyboard("b");
    expect(at()).toBe("/");
    await userEvent.keyboard("gb");
    expect(at()).toBe("/budget");
    await userEvent.keyboard("gg");
    expect(at()).toBe("/gym");
    await userEvent.keyboard("g");
    await userEvent.keyboard("zb");  // not a section: the jump is over
    expect(at()).toBe("/gym");
  });

  it("gives every section its own letter", () => {
    expect(new Set(JUMPS.map((j) => j.key)).size).toBe(JUMPS.length);
  });

  it("does nothing while you type, or with a modifier", async () => {
    show();
    await userEvent.click(screen.getByLabelText("Other field"));
    await userEvent.keyboard("gbnw?");
    expect(at()).toBe("/");
    expect(screen.queryByRole("dialog")).toBeNull();
    (document.activeElement as HTMLElement).blur();
    await userEvent.keyboard("{Control>}n{/Control}{Meta>}w{/Meta}");
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("adds a task from anywhere", async () => {
    const calls = mockFetch({ "/api/v1/tasks": () => jsonResponse({ id: "1", title: "Call the plumber", due: null, time: null, repeat: null }) });
    show();
    await userEvent.keyboard("n");
    await userEvent.type(await screen.findByLabelText("Task"), "Call the plumber{Enter}");
    expect(await screen.findByText(/Added “Call the plumber”/)).toBeTruthy();
    expect(JSON.parse(String(calls.find((c) => c.init.method === "POST")?.init.body))).toEqual({ text: "Call the plumber" });
    expect((screen.getByLabelText("Task") as HTMLInputElement).value).toBe("");
  });

  it("starts the work timer, by typing or from a recent job", async () => {
    const calls = mockFetch({ "/api/v1/work/tracker": () => jsonResponse(idle) });
    show();
    await userEvent.keyboard("w");
    await userEvent.click(await screen.findByRole("button", { name: "Kialla design · K12" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    const sent = calls.find((c) => c.init.method === "POST");
    expect(sent?.url).toContain("/work/tracker/start");
    expect(JSON.parse(String(sent?.init.body))).toEqual({ text: "Kialla design", code: "K12" });
  });

  it("lists them with ?", async () => {
    show();
    await userEvent.keyboard("?");
    expect(screen.getByRole("dialog", { name: "Keyboard shortcuts" }).textContent).toContain("Around the week");
  });
});
