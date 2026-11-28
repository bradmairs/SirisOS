import { describe, expect, it, vi } from "vitest";

vi.mock("leaflet", () => ({ default: {} }));
vi.mock("leaflet/dist/leaflet.css", () => ({}));

import { weatherLine } from "./Trails";

describe("SirisTrails 12.4", () => {
  it("puts the weather on a walk in one line, leaving out what doesn't matter", () => {
    const base = { temp_c: 13.2, temp_min_c: 13.1, temp_max_c: 13.4, feels_c: 11.1, rain_mm: 1.2, wind_kmh: 11.7, gust_kmh: 24, humidity: 84, code: 53, sky: "Drizzle", icon: "🌦️" };
    expect(weatherLine(base)).toBe("🌦️ Drizzle · 13°C · feels 11° · 1.2 mm rain · wind 12 km/h, gusts 24 · 84% humidity");
    expect(weatherLine({ ...base, temp_min_c: 18, temp_max_c: 24, feels_c: 13.5, rain_mm: 0, gust_kmh: null, humidity: null }))
      .toBe("🌦️ Drizzle · 18–24°C · wind 12 km/h");
  });
});

import { wishNumbers } from "./Trails";

describe("wishlist search results, measured (12.10.1)", () => {
  it("says how long, how much climb, how high and how far", () => {
    const p = { osm: "R1", kind: "track" as const, km: 11.2, ascent_m: 640, highest_m: 923, lowest_m: 380, whole: true, pieces: 1, shape: [], closed: false, from_home_km: 95, drive_min: 100 };
    expect(wishNumbers(p)).toBe("11.2 km · ↑640 m · 380–923 m · 1h 40m drive");
    expect(wishNumbers({ ...p, whole: false, km: 0.4, ascent_m: null, highest_m: null, drive_min: 0 })).toBe("0.4 km (this section) · near home");
    expect(wishNumbers({ ...p, from_home_km: 8000, drive_min: 9000 })).toContain("8,000 km away");
    expect(wishNumbers("busy")).toBe("Measuring…");
  });
});
