import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { ALIASES, searchExercises, words } from "./exerciseSearch";

/** The built-in exercises, read from the server's own list. */
const BUILT_IN = [...readFileSync("../backend/app/gym/library.py", "utf8").matchAll(/^ {4}\("([^"]+)", "([^"]+)", "([^"]+)", \(.*?\), "([^"]+)", "[^"]+"\),/gm)]
  .map(([, id, name, primary, equipment]) => ({ id, name, primary, equipment }));
const MINE = { id: "my-row", name: "Cable Back Row", primary: "back", equipment: "cable" };
const ids = (q: string, list = BUILT_IN) => searchExercises(q, list).map((e) => e.id);

describe("searching exercises (NEXT_VERSION)", () => {
  it("reads the server's list", () => expect(BUILT_IN.length).toBeGreaterThan(80));

  it("finds a name by any of its words, in any order", () => {
    const all = [...BUILT_IN, MINE];
    for (const q of ["cable", "Back", "Row", "row back", "Row Cable", "back cable row", "rows", "ro ba", " ROW, back "]) expect(ids(q, all), q).toContain("my-row");
    expect(ids("cable back row", all)[0]).toBe("my-row");
  });

  it("finds every exercise by each word of its name, and by its name backwards", () => {
    for (const e of BUILT_IN) for (const q of [...words(e.name), words(e.name).reverse().join(" ")]) expect(ids(q), `${e.name}: ${q}`).toContain(e.id);
  });

  it("counts the main muscle and equipment as words, after the names", () => {
    expect(ids("cable back row")).toContain("seated-cable-row");
    expect(ids("chest barbell")).toContain("bench-press");
    const back = searchExercises("back", BUILT_IN);
    const lastNamed = back.map((e) => e.name.toLowerCase().includes("back")).lastIndexOf(true);
    expect(lastNamed).toBeGreaterThanOrEqual(0);
    expect(lastNamed).toBeLessThan(back.findIndex((e) => e.id === "lat-pulldown"));
  });

  it("knows other names, hyphens and plurals", () => {
    expect(ids("RDL")[0]).toBe("romanian-deadlift");
    expect(ids("pullups")[0]).toBe("pull-up");
    expect(ids("bentover row")).toContain("barbell-row");
    for (const names of Object.values(ALIASES)) expect(names.length).toBeGreaterThan(0);
  });

  it("offers the closest when nothing has every word, and nothing for nonsense", () => {
    expect(ids("bench wobble")).toContain("bench-press");
    expect(ids("bench wobble")).not.toContain("lat-pulldown");
    expect(ids("zzz")).toEqual([]);
  });

  it("leaves the list as it is for an empty search", () => {
    expect(searchExercises("  ", BUILT_IN)).toBe(BUILT_IN);
  });
});
