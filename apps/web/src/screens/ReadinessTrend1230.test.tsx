import { describe, expect, it } from "vitest";
import { readinessTrend } from "./Health";

describe("Readiness trend (12.30)", () => {
  const today = new Date(2026, 11, 10);

  it("puts each morning on its date, leaves gaps, and averages the scored ones", () => {
    const t = readinessTrend([
      { date: "2026-12-06", score: 60 },
      { date: "2026-12-08", score: 70 },
      { date: "2026-12-09", score: null },
      { date: "2026-12-10", score: 80 },
      { date: "2026-08-01", score: 10 }, // older than 30 days: left out
    ], 30, today);
    expect(t.dates).toHaveLength(30);
    expect(t.dates[29]).toBe("2026-12-10");
    expect(t.values.slice(-5)).toEqual([60, null, 70, null, 80]);
    expect(t.average).toBe(70);
    expect(t.scored).toBe(3);
    expect(t.dates[t.first]).toBe("2026-12-06");
  });

  it("has no average with nothing scored", () => {
    expect(readinessTrend([], 90, today).average).toBeNull();
  });
});
