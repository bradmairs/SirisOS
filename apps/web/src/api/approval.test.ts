import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { jsonResponse, mockFetch, signIn, sseResponse } from "../test/helpers";
import { askingFor, plainly, setPromptHost } from "./approval";
import { assistant, inbox } from "./hub";
import type { ChatEvent } from "./types";

beforeEach(() => signIn());
afterEach(() => { setPromptHost(null); vi.restoreAllMocks(); vi.unstubAllGlobals(); });
const bodies = (calls: { init: RequestInit }[]) => calls.map((c) => JSON.parse(String(c.init.body)));
const CALL = { name: "ssh_restart_service", arguments: { server: "pi", service: "nginx" } };
const said = async () => { const out: ChatEvent[] = []; for await (const e of assistant.confirm("c1", CALL, false)) out.push(e); return out; };

describe("what SirisAI asks for", () => {
  it("reads the question, and leaves ordinary errors alone", () => {
    expect(askingFor("SirisAI: sudo_required: pi needs me's password.\nAdd a rule")).toMatchObject({ kind: "password", note: "pi needs me's password.", hint: "Add a rule", wrong: false });
    expect(askingFor("Wrong PIN. 3 more")).toMatchObject({ kind: "pin", wrong: true });
    expect(askingFor("sudo_locked: Too many")).toBeNull();
    expect(askingFor("It broke")).toBeNull();
    expect(plainly("SirisAI: sudo_locked: Too many wrong passwords for pi.")).toBe("Too many wrong passwords for pi.");
  });

  it("asks in chat for the PIN, then the password, and doesn't say it failed in between", async () => {
    const start = { type: "tool_start", name: CALL.name, arguments: {} };
    const calls = mockFetch({ "/api/v1/assistant/chat/confirm/stream": (_u, init) => {
      const b = JSON.parse(String(init.body));
      if (!b.pin) return jsonResponse({ detail: "SirisAI: pin_required: approving this needs your PIN" }, 403);
      if (!b.sudo_password) return sseResponse([start, { type: "tool_end", name: CALL.name, status: "error" }, { type: "error", status: 403, detail: "sudo_required: pi needs me's password to restart it." }]);
      return sseResponse([start, { type: "tool_end", name: CALL.name, status: "ok" }]);
    } });
    setPromptHost(async (a) => (a.kind === "pin" ? "2468" : "pw"));
    expect((await said()).map((e) => [e.type, "status" in e ? e.status : ""])).toEqual([["tool_start", ""], ["tool_end", "ok"]]);
    expect(bodies(calls).map((b) => [b.pin, b.sudo_password])).toEqual([[undefined, undefined], ["2468", undefined], ["2468", "pw"]]);
  });

  it("still says so when a tool really failed", async () => {
    mockFetch({ "/api/v1/assistant/chat/confirm/stream": () => sseResponse([{ type: "tool_end", name: CALL.name, status: "error" }]) });
    expect(await said()).toEqual([{ type: "tool_end", name: CALL.name, status: "error" }]);
  });

  it("asks on a card, keeping the PIN already typed", async () => {
    const calls = mockFetch({ "/api/v1/attention/ai%3A4/act": (_u, init) => (JSON.parse(String(init.body)).sudo_password
      ? jsonResponse({ item: { id: "ai:4" }, result: null }) : jsonResponse({ detail: "SirisAI: sudo_required: pi needs me's password." }, 403)) });
    await expect(inbox.act("ai:4", "restart", "2468")).rejects.toThrow("pi needs me's password.");   // nowhere to ask
    setPromptHost(async () => "pw");
    await inbox.act("ai:4", "restart", "2468");
    expect(bodies(calls).at(-1)).toEqual({ action: "restart", pin: "2468", sudo_password: "pw" });
  });
});
