import { describe, expect, it } from "vitest";
import { chanceText } from "./Assist";

describe("Pattern evidence (12.10)", () => {
  it("says the odds it's chance in plain numbers", () => {
    expect(chanceText(0.0004)).toBe("less than 1 in 1,000");
    expect(chanceText(0.002)).toBe("2 in 1,000");
    expect(chanceText(0.03)).toBe("3 in 100");
  });
});
