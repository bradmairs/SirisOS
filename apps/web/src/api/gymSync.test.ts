import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { loadActive, saveActive, type Session } from "./gym";
import { endActive, mergeActive, pullActive, resetActiveSyncForTests, startActiveSync } from "./gymSync";

const set = (done: boolean, weight: number | null = null) => ({ reps: done ? 8 : null, weight, done, type: "normal" as const });
const workout = (sets: ReturnType<typeof set>[]): Session => ({ id: "w1", title: "Push", started_at: "2026-12-07T07:00:00Z", entries: [{ exercise: "bench", group: null, sets }] });
const doc = (session: Session | null, rev: number, more: object = {}) => ({ session, plan: null, rest: null, rev, by: "watch", ended: null, vitals: null, ...more });
const reply = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

describe("the workout in progress, in step with SirisOS (12.26)", () => {
  let fetchMock: ReturnType<typeof vi.fn>;
  beforeEach(() => { localStorage.clear(); resetActiveSyncForTests(); fetchMock = vi.fn(); vi.stubGlobal("fetch", fetchMock); });
  afterEach(() => { vi.unstubAllGlobals(); vi.useRealTimers(); });

  it("takes a workout started somewhere else, and its later changes", async () => {
    fetchMock.mockResolvedValueOnce(reply(doc(workout([set(false), set(false)]), 1)));
    await pullActive();
    expect(loadActive()?.id).toBe("w1");
    fetchMock.mockResolvedValueOnce(reply(doc(workout([set(true, 60), set(false)]), 2)));
    await pullActive();
    expect(loadActive()?.entries[0].sets[0]).toMatchObject({ done: true, weight: 60 });
  });

  it("lets go of one finished somewhere else, and leaves a correction alone", async () => {
    saveActive(workout([set(true, 60)]));
    fetchMock.mockResolvedValueOnce(reply(doc(null, 3, { ended: { id: "w1", how: "finished" } })));
    await pullActive();
    expect(loadActive()).toBeNull();
    saveActive({ ...workout([set(true, 60)]), editing: true });
    fetchMock.mockResolvedValueOnce(reply(doc(null, 4, { ended: { id: "w1", how: "finished" } })));
    await pullActive();
    expect(loadActive()?.editing).toBe(true);
  });

  it("puts each change up, and tells SirisOS when it's finished", async () => {
    vi.useFakeTimers();
    const stop = startActiveSync(() => true);
    fetchMock.mockImplementation(async (_url: string, init?: RequestInit) => reply(doc(init?.method === "PUT" ? JSON.parse(String(init.body)).session : null, 5)));
    await vi.advanceTimersByTimeAsync(10);
    fetchMock.mockClear();
    saveActive(workout([set(true, 62.5)]));
    await vi.advanceTimersByTimeAsync(300);
    const put = fetchMock.mock.calls.find(([, init]) => init?.method === "PUT");
    expect(JSON.parse(String(put?.[1]?.body))).toMatchObject({ by: "web", session: { id: "w1" } });
    endActive("w1", "discarded");
    await vi.advanceTimersByTimeAsync(10);
    expect(fetchMock.mock.calls.some(([url, init]) => init?.method === "DELETE" && String(url).includes("id=w1&how=discarded"))).toBe(true);
    stop();
  });

  it("merges when both changed it: this device's, plus what the other ticked or added", () => {
    const mine = workout([set(true, 60), set(false), set(false)]);
    const theirs = { ...workout([set(false), set(true, 65), set(false), set(true, 70)]), entries: [...workout([set(false), set(true, 65), set(false), set(true, 70)]).entries, { exercise: "row", group: null, sets: [set(true, 40)] }] };
    const out = mergeActive(mine, theirs);
    expect(out.entries[0].sets.map((x) => [x.done, x.weight])).toEqual([[true, 60], [true, 65], [false, null], [true, 70]]);
    expect(out.entries[1].exercise).toBe("row");
  });
});
