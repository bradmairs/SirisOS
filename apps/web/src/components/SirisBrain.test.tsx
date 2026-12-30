import { cleanup, render } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { iconFor } from "./icons";
import { NAV } from "./Sidebar";
import { sectionFor } from "./Sections";
import { SirisBrain } from "./SirisBrain";

afterEach(cleanup);

describe("Siris's icon (NEXT_VERSION)", () => {
  it("is the solid brain on its app tile and in the menu, and the bottom bar keeps its own", () => {
    expect(iconFor("brain")).toBe(SirisBrain);
    expect(sectionFor("/brain")?.section.Icon).toBe(SirisBrain);
    expect(NAV.find((n) => n.to === "/brain")?.Icon).not.toBe(SirisBrain);
  });

  it("keeps its folds when it's drawn twice on a page", () => {
    const { container } = render(<><SirisBrain /><SirisBrain size={16} /></>);
    const ids = [...container.querySelectorAll("mask")].map((m) => m.id);
    expect(new Set(ids).size).toBe(2);
    expect([...container.querySelectorAll("path[mask]")].map((p) => p.getAttribute("mask"))).toEqual(ids.map((i) => `url(#${i})`));
  });
});
