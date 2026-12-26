import { readFileSync } from "node:fs";
import { beforeEach, describe, expect, it, vi } from "vitest";

/** public/sw.js, run here with a pretend browser around it: what it keeps for opening SirisOS with no signal. */
type Handler = (event: { request: { method: string; url: string; mode: string }; respondWith: (r: Promise<Response>) => void; waitUntil: (p: Promise<unknown>) => void }) => void;
const APP = '<div id="root"></div>';
const page = () => new Response(APP, { headers: { "content-type": "text/html" } });
const check = () => new Response('{"status":"ok"}', { headers: { "content-type": "application/json" } });

let kept: Map<string, Response>;
let on: Record<string, Handler>;
let network: ReturnType<typeof vi.fn>;

beforeEach(() => {
  kept = new Map();
  on = {};
  network = vi.fn();
  const cache = { match: async (k: string) => kept.get(k)?.clone(), put: async (k: string, r: Response) => void kept.set(k, r), delete: async (k: string) => kept.delete(k), keys: async () => [] };
  const caches = { open: async () => cache, keys: async () => ["sirisos-shell-v3"], delete: async () => true };
  const self = { addEventListener: (name: string, fn: Handler) => { on[name] = fn; }, skipWaiting: () => undefined, clients: { claim: async () => undefined }, location: { origin: "https://sirisos.test" } };
  new Function("self", "caches", "fetch", readFileSync("public/sw.js", "utf8"))(self, caches, network);
});

async function open(path: string): Promise<string> {
  let answer: Promise<Response> | undefined;
  on.fetch({ request: { method: "GET", url: `https://sirisos.test${path}`, mode: "navigate" }, respondWith: (r) => { answer = r; }, waitUntil: () => undefined });
  const text = await (await answer!).text();
  await new Promise((r) => setTimeout(r, 0));
  return text;
}

describe("the service worker's offline copy", () => {
  it("is the app, whichever page was opened last", async () => {
    network.mockResolvedValueOnce(page());
    expect(await open("/health")).toBe(APP);
    network.mockRejectedValueOnce(new TypeError("offline"));
    expect(await open("/tasks")).toBe(APP);
  });

  it("is never an answer that isn't the app", async () => {
    network.mockResolvedValueOnce(page());
    await open("/");
    network.mockResolvedValueOnce(check());
    await open("/health");
    network.mockResolvedValueOnce(new Response("API docs", { headers: { "content-type": "text/html" } }));
    await open("/docs");
    network.mockRejectedValueOnce(new TypeError("offline"));
    expect(await open("/")).toBe(APP);
  });

  it("drops a bad copy kept before this", async () => {
    const start = async () => {
      let done: Promise<unknown> = Promise.resolve();
      on.activate({ waitUntil: (p: Promise<unknown>) => { done = p; } } as never);
      await done;
    };
    kept.set("/", check());
    await start();
    expect(kept.has("/")).toBe(false);
    kept.set("/", page());
    await start();
    expect(kept.has("/")).toBe(true);
  });
});
