import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { clearResources } from "../api/resource";
import { UndoBanner } from "../components/Undo";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { OwnListsCard } from "./OwnListsCard";

afterEach(() => { clearResources(); vi.restoreAllMocks(); });

const item = (text: string, done = false) => ({ text, done });
const answer = (items: { text: string; done: boolean }[]) => ({ guest_mode: false, available: true, lists: [], own: [{ id: "l1", name: "Camping checklist", items }], can_restore: null });

describe("Your lists", () => {
  it("ticks as fast as you tap, adds and takes off", async () => {
    signIn();
    let items = [item("Tent"), item("Torch"), item("Hat", true)];
    const calls = mockFetch({
      "/api/v1/tasks/lists/own/l1/done": (_url: string, init: RequestInit) => { const b = JSON.parse(String(init.body)); items = items.map((i) => (i.text === b.item ? item(i.text, b.done) : i)); return jsonResponse(answer(items)); },
      "/api/v1/tasks/lists/own/l1/items": (_url: string, init: RequestInit) => { items = [...items, item(JSON.parse(String(init.body)).item)]; return jsonResponse(answer(items)); },
      "/api/v1/tasks/lists/own/l1/remove": (_url: string, init: RequestInit) => { items = items.filter((i) => i.text !== JSON.parse(String(init.body)).item); return jsonResponse(answer(items)); },
      "/api/v1/tasks/lists": () => jsonResponse(answer(items)),
    });
    const user = userEvent.setup();
    render(<MemoryRouter><OwnListsCard /><UndoBanner /></MemoryRouter>);
    const card = await screen.findByRole("region", { name: "Your lists" });
    expect(within(card).getByText("2 to go")).toBeInTheDocument();
    await user.click(within(card).getByRole("button", { name: /Camping checklist/ }));
    await user.click(within(card).getByRole("button", { name: "Tent: done" }));
    await user.click(within(card).getByRole("button", { name: "Torch: done" }));
    expect(await within(card).findByText("All done")).toBeInTheDocument();
    await user.type(within(card).getByRole("textbox", { name: "Add to Camping checklist" }), "Matches{Enter}");
    expect(await within(card).findByText("Matches")).toBeInTheDocument();
    expect(calls.filter((c) => c.url.endsWith("/done"))).toHaveLength(2);
    await user.click(within(card).getByRole("button", { name: "Take Matches off" }));
    expect(await screen.findByText("Took Matches off.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Undo" }));
    expect(await within(card).findByText("Matches")).toBeInTheDocument();
  });

  it("isn't there with an older SirisAI, or in guest mode", async () => {
    signIn();
    const calls = mockFetch({ "/api/v1/tasks/lists": () => jsonResponse({ guest_mode: true, available: true, lists: null, own: null }) });
    render(<MemoryRouter><OwnListsCard /></MemoryRouter>);
    await new Promise((r) => setTimeout(r, 30));
    expect(calls.length).toBeGreaterThan(0);
    expect(screen.queryByRole("region", { name: "Your lists" })).toBeNull();
  });
});
