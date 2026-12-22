import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { batching, batchReads } from "./batch";
import { api, ApiError, session } from "./client";

const calls: { path: string; paths?: string[] }[] = [];
const JSON_HEADERS = { "Content-Type": "application/json" };

function lines(...rows: unknown[]) {
  const enc = new TextEncoder();
  const text = rows.map((r) => JSON.stringify(r) + "\n").join("");
  // Split oddly, as a network would.
  const parts = [text.slice(0, 7), text.slice(7, 30), text.slice(30)];
  return new Response(new ReadableStream({ start(c) { parts.forEach((p) => c.enqueue(enc.encode(p))); c.close(); } }), { headers: { "Content-Type": "application/x-ndjson" } });
}

function server(list: (paths: string[]) => Response | Promise<Response>) {
  vi.stubGlobal("fetch", vi.fn(async (path: string, init?: RequestInit) => {
    const paths = path === "/api/v1/batch" ? (JSON.parse(String(init?.body)) as { paths: string[] }).paths : undefined;
    calls.push({ path, paths });
    return paths ? list(paths) : new Response(JSON.stringify({ alone: path }), { headers: JSON_HEADERS });
  }));
}

beforeEach(() => { calls.length = 0; batchReads(true); session.save("t", "brad"); });
afterEach(() => { batchReads(false); vi.unstubAllGlobals(); session.clear(); });

describe("reads together", () => {
  it("sends what's asked for at once as one request, in any order of answers", async () => {
    server((paths) => lines(...paths.map((p, i) => ({ i, status: 200, body: { p } })).reverse()));
    const got = await Promise.all([api("/api/v1/a"), api("/api/v1/b?x=1"), api("/api/v1/c")]);
    expect(got).toEqual([{ p: "/api/v1/a" }, { p: "/api/v1/b?x=1" }, { p: "/api/v1/c" }]);
    expect(calls).toEqual([{ path: "/api/v1/batch", paths: ["/api/v1/a", "/api/v1/b?x=1", "/api/v1/c"] }]);
  });

  it("asks once for the same thing, and gives each its own copy", async () => {
    server((paths) => lines(...paths.map((p, i) => ({ i, status: 200, body: { p } }))));
    const [a, b] = await Promise.all([api("/api/v1/a"), api("/api/v1/a"), api("/api/v1/b")]);
    expect(calls[0].paths).toEqual(["/api/v1/a", "/api/v1/b"]);
    expect(a).toEqual(b);
    expect(a).not.toBe(b);
  });

  it("sends one on its own as before, and never a change", async () => {
    server(() => lines());
    await api("/api/v1/a");
    await Promise.all([api("/api/v1/b", { method: "POST", body: "{}" }), api("/api/v1/c", { method: "DELETE" })]);
    expect(calls.map((c) => c.path)).toEqual(["/api/v1/a", "/api/v1/b", "/api/v1/c"]);
  });

  it("fails only the one that failed, with what the server said", async () => {
    server(() => lines({ i: 0, status: 503, body: { detail: "SirisAI isn't connected" } }, { i: 1, status: 200, body: 1 }));
    const [bad, good] = await Promise.allSettled([api("/api/v1/a"), api("/api/v1/b")]);
    expect(bad.status === "rejected" && bad.reason).toMatchObject({ status: 503, message: "SirisAI isn't connected", action: false });
    expect(good).toMatchObject({ value: 1 });
  });

  it("asks one by one for what was left out or cut off", async () => {
    server(() => lines({ i: 0, status: 0, body: null }, { i: 1, status: 200, body: 1 }));
    expect(await Promise.all([api("/api/v1/a"), api("/api/v1/b"), api("/api/v1/c")])).toEqual([{ alone: "/api/v1/a" }, 1, { alone: "/api/v1/c" }]);
  });

  it("goes back to one by one on a SirisOS that doesn't know it", async () => {
    server(() => new Response("{}", { status: 404, headers: JSON_HEADERS }));
    expect(await Promise.all([api("/api/v1/a"), api("/api/v1/b")])).toEqual([{ alone: "/api/v1/a" }, { alone: "/api/v1/b" }]);
    expect(batching()).toBe(false);
  });

  it("fails them all, as reads, when there's no connection", async () => {
    server(() => Promise.reject(new TypeError("Load failed")));
    const got = await Promise.allSettled([api("/api/v1/a"), api("/api/v1/b")]);
    got.forEach((g) => expect(g.status === "rejected" && g.reason).toBeInstanceOf(ApiError));
    got.forEach((g) => expect(g.status === "rejected" && g.reason).toMatchObject({ status: 0, action: false }));
    expect(batching()).toBe(true);
  });
});
