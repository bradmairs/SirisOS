import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useShowMore } from "./ShowMore";
import { ComingUpWidget } from "../screens/HudWidgets";

function List({ items, limit }: { items: string[]; limit: number }) {
  const { shown, toggle } = useShowMore(items, limit);
  return <><ul>{shown.map((i) => <li key={i}>{i}</li>)}</ul>{toggle}</>;
}

describe("12.43: shortened lists open and close at their foot", () => {
  it("shows the first rows, then the rest, then fewer again", async () => {
    const user = userEvent.setup();
    render(<List items={["a", "b", "c", "d", "e", "f", "g"]} limit={5} />);
    expect(screen.getAllByRole("listitem")).toHaveLength(5);
    await user.click(screen.getByRole("button", { name: "Show 2 more" }));
    expect(screen.getAllByRole("listitem")).toHaveLength(7);
    expect(screen.getByRole("button", { name: "Show fewer" })).toHaveAttribute("aria-expanded", "true");
    await user.click(screen.getByRole("button", { name: "Show fewer" }));
    expect(screen.getAllByRole("listitem")).toHaveLength(5);
  });

  it("has no button when nothing is hidden", () => {
    render(<List items={["a", "b"]} limit={5} />);
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });

  it("Coming up shows five events and the rest at the foot", async () => {
    const events = Array.from({ length: 7 }, (_, i) => ({ summary: `Event ${i + 1}`, start: `2026-12-${10 + i}T09:00:00` }));
    render(<ComingUpWidget events={events as never} />);
    expect(screen.queryByText("Event 6")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Show 2 more" }));
    expect(screen.getByText("Event 7")).toBeInTheDocument();
  });
});
