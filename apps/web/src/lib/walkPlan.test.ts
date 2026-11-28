import { describe, expect, it } from "vitest";
import { driveText, walkLine } from "./walkPlan";
import { keepPinned } from "../screens/Home";

describe("Plan a walk and pinned Home cards (12.8)", () => {
  it("says the walk, how long, the drive and the weather there", () => {
    expect(driveText(0)).toBe("from home");
    expect(driveText(95)).toBe("1h 35m away");
    expect(walkLine({ source: "wishlist", id: "x", name: "Cathedral Range", kind: "park", km: 11, ascent_m: 600, walk_hours: 3.8, drive_min: 100,
      weather_there: { low_c: 14, high_c: 19, rain_chance: 10, wind_kmh: 12, sky: "Clear", icon: "☀️", ok: true } }))
      .toBe("★ Cathedral Range · 11 km · about 3.8 h · 1h 40m away · there: ☀️ 14–19°, 10% rain");
    expect(walkLine({ source: "favourite", id: "g", name: "Creek loop", kind: "walk", km: 6.6, ascent_m: 60, walk_hours: 1.2, drive_min: 0, times: 40 }))
      .toBe("Creek loop (walked 40×) · 6.6 km · about 1.2 h · from home");
  });

  it("sorts Home by use but leaves pinned cards where they are", () => {
    const slots = ["a", "b", "c", "d"].map((id) => ({ id }));
    const score: Record<string, number> = { a: 1, b: 9, c: 5, d: 7 };
    const sorted = keepPinned(slots, (x, y) => score[y.id] - score[x.id], new Set(["a"]));
    expect(sorted.map((s) => s.id)).toEqual(["a", "b", "d", "c"]);
    expect(keepPinned(slots, null, new Set()).map((s) => s.id)).toEqual(["a", "b", "c", "d"]);
  });
});
