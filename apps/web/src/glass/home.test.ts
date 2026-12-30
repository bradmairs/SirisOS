import { readFileSync } from "node:fs";
import { expect, it } from "vitest";

// Brad had 12.104.0's brighter glass taken back out everywhere, the top of Home included (NEXT_VERSION).
it("Home's own styles leave the look of the cards and shared pieces to glass.css", () => {
  const css = readFileSync("src/glass/home.css", "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
  const rules = [...css.matchAll(/([^{}]+)\{([^{}]*)\}/g)].map(([, selector, body]) => ({ selector: selector.trim(), body }));
  expect(rules.length).toBeGreaterThan(20);
  for (const { selector, body } of rules) {
    expect(selector).not.toMatch(/\.(glass|dock|topbar|sheet|sidebar|chip|field|section-tabs|composer|button)\b/);
    if (/readout|now-card|ask-bar/.test(selector)) expect(body).not.toMatch(/background|box-shadow/);
  }
});
