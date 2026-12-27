import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { Linked, withoutLinks } from "./Linked";

const links = () => screen.getAllByRole("link").map((a) => [a.getAttribute("href"), a.textContent]);

describe("<Linked />", () => {
  it("makes web addresses tappable and leaves the sentence round them alone", () => {
    const { container } = render(<Linked text={"Two fit (see https://www.example.com/pumps/).\nhttps://example.org/a_(b)\nhttp://example.net?q=1, then"} />);
    expect(links()).toEqual([
      ["https://www.example.com/pumps/", "example.com/pumps"], ["https://example.org/a_(b)", "example.org/a_(b)"], ["http://example.net?q=1", "example.net?q=1"],
    ]);
    expect(container.textContent).toBe("Two fit (see example.com/pumps).\nexample.org/a_(b)\nexample.net?q=1, then");
    for (const a of screen.getAllByRole("link")) expect(a).toHaveAttribute("rel", "noreferrer noopener");
  });

  it("shortens a long address and links nothing but http and https", () => {
    const long = `https://example.com/${"a".repeat(80)}`;
    render(<Linked text={`${long} javascript:alert(1) data:text/html,x mailto:a@example.com`} />);
    expect(links()).toEqual([[long, `example.com/${"a".repeat(35)}…`]]);
  });

  it("keeps text without an address as it is", () => {
    const { container } = render(<Linked text="Backup failed on the NAS." />);
    expect(container.innerHTML).toBe("Backup failed on the NAS.");
  });

  it("isn't read aloud", () => {
    expect(withoutLinks("The best is the Alpha.\nhttps://example.com/a\nhttps://example.com/b\nIt costs $40 (https://example.com/c).")).toBe("The best is the Alpha.\nIt costs $40.");
  });
});
