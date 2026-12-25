import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { dayOf, daysAgo, today } from "./day";

const files = (dir: string): string[] => readdirSync(dir).flatMap((f) => {
  const path = join(dir, f);
  return statSync(path).isDirectory() ? files(path) : /\.tsx?$/.test(f) && !/\.test\./.test(f) ? [path] : [];
});

describe("today, by this device's clock", () => {
  const zone = process.env.TZ;
  beforeEach(() => { process.env.TZ = "Australia/Melbourne"; vi.useFakeTimers(); });
  afterEach(() => { vi.useRealTimers(); if (zone === undefined) delete process.env.TZ; else process.env.TZ = zone; });

  it("is the new day at 8 in the morning in Melbourne, when it's still yesterday in UTC", () => {
    vi.setSystemTime(new Date("2026-12-31T21:00:00Z"));  // 8am on New Year's Day
    expect(today()).toBe("2027-01-01");
    expect(daysAgo(1)).toBe("2026-12-31");
    expect(dayOf(new Date("2026-12-31T12:00:00Z"))).toBe("2026-12-31");
  });

  it("is never taken from a UTC time anywhere in the app", () => {
    const wrong = files(join(process.cwd(), "src")).filter((f) => /toISOString\(\)\)?\.(slice|split|substring)\(/.test(readFileSync(f, "utf8")));
    expect(wrong).toEqual([]);
  });
});
