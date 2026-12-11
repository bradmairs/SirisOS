import { describe, expect, it, vi } from "vitest";
import { isStaleCode, reloadForNewRelease } from "./staleCode";

describe("a screen's code from an older SirisOS (12.34.1)", () => {
  it("knows the browsers' failed-module errors, and nothing else", () => {
    expect(isStaleCode(new TypeError("Failed to fetch dynamically imported module: https://x/assets/TaxCar-a1.js"))).toBe(true);
    expect(isStaleCode(new TypeError("Importing a module script failed."))).toBe(true);  // Safari, the iPhone app
    expect(isStaleCode(new Error("error loading dynamically imported module"))).toBe(true);  // Firefox
    expect(isStaleCode(new Error("Cannot read properties of undefined"))).toBe(false);
  });

  it("reloads once, then not again within a minute", () => {
    const kept = new Map<string, string>();
    const storage = { getItem: (k: string) => kept.get(k) ?? null, setItem: (k: string, v: string) => void kept.set(k, v) };
    const reload = vi.fn();
    expect(reloadForNewRelease(1_000_000, storage, reload)).toBe(true);
    expect(reloadForNewRelease(1_030_000, storage, reload)).toBe(false);
    expect(reloadForNewRelease(1_070_000, storage, reload)).toBe(true);
    expect(reload).toHaveBeenCalledTimes(2);
  });
});
