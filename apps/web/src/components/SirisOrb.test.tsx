import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { SirisOrb } from "./SirisOrb";

describe("SirisOrb", () => {
  it("is square before anything is drawn on it", () => {
    const { container } = render(<SirisOrb state="idle" size={210} label="Talk" onClick={() => undefined} />);
    const canvas = container.querySelector<HTMLCanvasElement>(".orb-core")!;
    expect(canvas.width).toBe(canvas.height);
  });
});
