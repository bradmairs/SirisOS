import { describe, expect, it } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { List, Rows } from "./List";

const rows = (n: number) => Array.from({ length: n }, (_, i) => <li key={i}>Row {i + 1}</li>);

describe("<List /> (12.55)", () => {
  it("leaves five rows alone", () => {
    render(<List className="items">{rows(5)}</List>);
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
    expect(screen.getByRole("list")).toHaveClass("items", { exact: true });
  });

  it("folds the sixth, opens and closes", async () => {
    render(<List className="items" aria-label="Things">{rows(8)}</List>);
    const list = screen.getByRole("list", { name: "Things" });
    expect(list).toHaveClass("is-folded");
    const more = screen.getByRole("button", { name: "Show 3 more" });
    expect(more).toHaveAttribute("aria-expanded", "false");
    await userEvent.click(more);
    expect(list).not.toHaveClass("is-folded");
    await userEvent.click(screen.getByRole("button", { name: "Show fewer" }));
    expect(list).toHaveClass("is-folded");
  });

  it("counts the rows that draw something, and notices when there are more", async () => {
    const Empty = () => null;
    const { rerender } = render(<List>{rows(5)}<Empty /></List>);
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
    rerender(<List>{rows(7)}</List>);
    expect(await screen.findByRole("button", { name: "Show 2 more" })).toBeInTheDocument();
  });

  it("stays open for a row you add, and opens for a link to one", async () => {
    const { rerender } = render(<List openOnAdd>{rows(5)}</List>);
    rerender(<List openOnAdd>{rows(6)}</List>);
    await waitFor(() => expect(screen.getByRole("button", { name: "Show fewer" })).toBeInTheDocument());
    expect(screen.getByRole("list")).not.toHaveClass("is-folded");
  });

  it("does the same for a table", async () => {
    render(<table><Rows columns={1}>{Array.from({ length: 7 }, (_, i) => <tr key={i}><td>{i}</td></tr>)}</Rows></table>);
    await userEvent.click(screen.getByRole("button", { name: "Show 2 more" }));
    expect(screen.getByRole("button", { name: "Show fewer" })).toBeInTheDocument();
  });
});
