import { afterEach, describe, expect, it } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { InboxPanel, resetInbox } from "./Inbox";
import { cardContext } from "./CardReply";
import { jsonResponse, mockFetch, signIn, sseResponse } from "../test/helpers";
import type { InboxItem } from "../api/types";

const item = (over: Partial<InboxItem>): InboxItem => ({
  id: "ai:1", origin: "sirisai", kind: "alert", severity: "attention", title: "Something", body: "", source: "siris", app: "SirisAI",
  url: null, link: null, actions: [{ id: "acknowledge", label: "Got it", style: "primary" }], created_at: "2026-12-22T07:00:00Z",
  updated_at: "2026-12-22T07:00:00Z", ...over,
});
const QUESTION = item({ id: "ai:41", kind: "suggestion", severity: "info", source: "brain_question", title: "Finances: Siris doesn't know this yet. Tell me where your super is.",
  body: "Reply here or in chat and I'll put it in Siris.", actions: [{ id: "not_now", label: "Not now", style: "secondary" }, { id: "never", label: "Don't ask again", style: "secondary" }] });
const DOWN = item({ id: "os:app:archive:down", origin: "sirisos", title: "Engineering Archive is down", body: "Timed out", app: "Engineering Archive", actions: [] });
const final = (response: string | null, over = {}) => ({ type: "final", response: { conversation_id: "c1", response, tool_call: null, confirmation_required: null, plan: null, used_planner: false, ...over } });
const snap = (...items: InboxItem[]) => ({ type: "snapshot", items, counts: { open: items.length, urgent: 0 } });
const show = () => render(<MemoryRouter><InboxPanel /></MemoryRouter>);

afterEach(() => resetInbox());

describe("Replying to SirisAI on a card (12.72)", () => {
  it("has the box open on a question from Siris, and sends the card with the reply", async () => {
    signIn();
    const sent: unknown[] = [];
    mockFetch({
      "/api/v1/attention/stream": () => sseResponse([snap(QUESTION, DOWN)]),
      "/api/v1/attention": () => jsonResponse({ items: [QUESTION, DOWN], counts: { open: 2, urgent: 0 } }),
      "/api/v1/assistant/chat/stream": (_u, init) => { sent.push(JSON.parse(String(init.body))); return sseResponse([{ type: "status", message: "Thinking" }, { type: "content", delta: "Tha" }, final("Thanks. That's in Siris now, on Finances.")]); },
    });
    show();
    await userEvent.type(await screen.findByRole("textbox", { name: /Reply to SirisAI about Finances/ }), "Hostplus, high growth{Enter}");
    expect(await screen.findByText("Thanks. That's in Siris now, on Finances.")).toBeInTheDocument();
    expect(sent).toEqual([{ prompt: "Hostplus, high growth", card: { id: 41, title: QUESTION.title, body: QUESTION.body, app: "SirisAI" } }]);
    expect(screen.getByText("You: Hostplus, high growth")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Carry on in chat" })).toHaveAttribute("href", "/assistant?c=c1");
  });

  it("keeps the answer on screen when the card goes because of it", async () => {
    signIn();
    let open = [QUESTION];
    mockFetch({
      "/api/v1/attention/stream": () => new Response(null, { status: 502 }),
      "/api/v1/attention": () => jsonResponse({ items: open, counts: { open: open.length, urgent: 0 } }),
      "/api/v1/attention/ai:41/act": () => { open = []; return jsonResponse({ item: QUESTION, result: null }); },
      "/api/v1/assistant/chat/stream": () => new Promise<Response>((r) => window.setTimeout(() => r(sseResponse([final("Thanks. That's in Siris now.")])), 400)),
    });
    show();
    await userEvent.type(await screen.findByRole("textbox"), "Hostplus{Enter}");
    await userEvent.click(screen.getByRole("button", { name: "Not now" }));   // the card is gone before the answer is in
    await waitFor(() => expect(screen.getByText("Thanks. That's in Siris now.")).toBeInTheDocument());
    expect(screen.queryByText(QUESTION.title)).not.toBeInTheDocument();
  });

  it("is behind Reply on any other card, carries on, and asks before running something", async () => {
    signIn();
    const sent: { prompt: string; conversation_id?: string }[] = [];
    let confirmed: unknown = null;
    const call = { name: "restart_container", arguments: { name: "archive" } };
    mockFetch({
      "/api/v1/attention/stream": () => sseResponse([snap(DOWN)]),
      "/api/v1/attention": () => jsonResponse({ items: [DOWN], counts: { open: 1, urgent: 0 } }),
      "/api/v1/assistant/chat/confirm/stream": (_u, init) => { confirmed = JSON.parse(String(init.body)); return sseResponse([final("Restarted.")]); },
      "/api/v1/assistant/chat/stream": (_u, init) => { sent.push(JSON.parse(String(init.body))); return sseResponse([sent.length === 1 ? final("Its container stopped.") : final(null, { confirmation_required: call })]); },
    });
    show();
    const row = (await screen.findByText(DOWN.title)).closest("li")!;
    expect(within(row).queryByRole("textbox")).toBeNull();
    await userEvent.click(within(row).getByRole("button", { name: /^Reply/ }));
    await userEvent.type(within(row).getByRole("textbox"), "why?{Enter}");
    await within(row).findByText("Its container stopped.");
    await userEvent.type(within(row).getByRole("textbox"), "restart it{Enter}");
    await userEvent.click(await within(row).findByRole("button", { name: "Run it" }));
    expect(await within(row).findByText("Restarted.")).toBeInTheDocument();
    expect(sent[1].conversation_id).toBe("c1");
    expect(confirmed).toMatchObject({ conversation_id: "c1", tool_name: "restart_container" });
  });

  it("says why it failed and gives back what was typed", async () => {
    signIn();
    mockFetch({
      "/api/v1/attention/stream": () => sseResponse([snap(QUESTION)]),
      "/api/v1/attention": () => jsonResponse({ items: [QUESTION], counts: { open: 1, urgent: 0 } }),
      "/api/v1/assistant/chat/stream": () => sseResponse([{ type: "error", status: 502, detail: "LLM backend call failed." }]),
    });
    show();
    const box = await screen.findByRole("textbox");
    await userEvent.type(box, "Hostplus{Enter}");
    expect(await screen.findByRole("alert")).toHaveTextContent("LLM backend call failed.");
    expect(box).toHaveValue("Hostplus");
  });

  it("cuts a long card to what the server takes, and only SirisAI's cards have a number", () => {
    expect(cardContext({ ...DOWN, body: "x".repeat(5000) })).toEqual({ title: DOWN.title, body: "x".repeat(2000), app: "Engineering Archive" });
  });
});
