/**
 * Many reads in one request (NEXT_VERSION). Opening Home asked for about 50 things, and a browser only sends a handful at
 * a time. Reads asked for within a moment of each other now go as one list (POST /api/v1/batch), and each answer is used
 * the moment its line arrives, so a slow card never holds up a quick one.
 *
 * Nothing depends on it: if SirisOS can't answer a list (an older server, a proxy that gets in the way), or leaves a
 * read out, those are asked for one by one, as before.
 */

export interface Answer {
  status: number;
  body: unknown;
}

interface Waiting {
  path: string;
  resolve: (a: Answer | null) => void;
  reject: (e: unknown) => void;
}

const WAIT_MS = 12;
const MOST = 100; // the server takes 120

let on = false;
let queue: Waiting[] = [];
let timer: ReturnType<typeof setTimeout> | null = null;
let sendList: ((paths: string[]) => Promise<Response>) | null = null;

/** Turned on when the app starts. */
export function batchReads(yes: boolean): void {
  on = yes;
}

export function batching(): boolean {
  return on;
}

/** How a list is sent (client.ts, which signs it). */
export function setListSender(fn: (paths: string[]) => Promise<Response>): void {
  sendList = fn;
}

/** This read's answer, or null when it should be asked for by itself. */
export function readTogether(path: string): Promise<Answer | null> {
  return new Promise((resolve, reject) => {
    queue.push({ path, resolve, reject });
    if (queue.length >= MOST) flush();
    else timer ??= setTimeout(flush, WAIT_MS);
  });
}

function flush(): void {
  if (timer !== null) clearTimeout(timer);
  timer = null;
  const items = queue;
  queue = [];
  if (items.length < 2 || !sendList) items.forEach((w) => w.resolve(null));
  else void run(items, sendList);
}

async function run(items: Waiting[], send: (paths: string[]) => Promise<Response>): Promise<void> {
  const by = new Map<string, Waiting[]>();
  items.forEach((w) => by.set(w.path, [...(by.get(w.path) ?? []), w]));
  const paths = [...by.keys()];
  let response: Response;
  try {
    response = await send(paths);
  } catch (e) {
    items.forEach((w) => w.reject(e));
    return;
  }
  const alone = () => by.forEach((waiting) => waiting.forEach((w) => w.resolve(null)));
  if (!response.ok || !response.body || !response.headers.get("Content-Type")?.startsWith("application/x-ndjson")) {
    // A server or proxy that doesn't know it: don't try again until the app is next opened. (5xx is only for now.)
    if (response.status < 500) on = false;
    alone();
    return;
  }
  const answer = (line: string) => {
    if (!line) return;
    const got = JSON.parse(line) as { i: number; status: number; body: unknown };
    const path = paths[got.i];
    const waiting = by.get(path) ?? [];
    by.delete(path);
    // Asked for twice: each gets its own copy, as two requests would have given.
    waiting.forEach((w, n) => w.resolve(got.status ? { status: got.status, body: n ? structuredClone(got.body) : got.body } : null));
  };
  try {
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let rest = "";
    for (;;) {
      const { done, value } = await reader.read();
      rest += value ? decoder.decode(value, { stream: true }) : "";
      const lines = rest.split("\n");
      rest = lines.pop() ?? "";
      lines.forEach(answer);
      if (done) break;
    }
  } catch {
    /* cut off part way: what's left is asked for below */
  }
  alone();
}
