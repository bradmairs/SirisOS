import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { mockFetch, signIn } from "../test/helpers";
import { NoteBody } from "./NoteBody";

describe("Pictures in a note", () => {
  beforeEach(() => { signIn(); URL.createObjectURL = vi.fn(() => "blob:picture"); URL.revokeObjectURL = vi.fn(); });

  it("shows them side by side, asks by the name in the note, and opens one larger", async () => {
    const calls = mockFetch({ "/api/v1/brain/picture": () => new Response(new Blob(["x"], { type: "image/jpeg" })) });
    const { container } = render(<NoteBody text={"Before and after:\n\n![[1.0.0 Home before.jpg|260]] ![[Old/1.0.0 Home after.jpg|260]]"} />);
    expect(await screen.findByRole("img", { name: "1.0.0 Home before" })).toHaveAttribute("src", "blob:picture");
    expect(container.querySelectorAll(".note__pictures .note__picture")).toHaveLength(2);
    expect(calls.map((c) => new URL(c.url, "http://x").searchParams.get("name"))).toEqual(["1.0.0 Home before.jpg", "Old/1.0.0 Home after.jpg"]);
    await userEvent.click(screen.getByRole("button", { name: "Open larger: 1.0.0 Home after" }));
    const sheet = screen.getByRole("dialog", { name: "1.0.0 Home after" });
    expect(within(sheet).getByRole("img", { name: "1.0.0 Home after" })).toBeInTheDocument();
    await userEvent.click(within(sheet).getByRole("button", { name: "Close" }));
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("names one that can't load, and still only mentions other files", async () => {
    mockFetch({ "/api/v1/brain/picture": () => new Response("{}", { status: 404 }) });
    render(<NoteBody text={"See ![[gone.png]] and ![[Report.pdf]]."} />);
    expect(await screen.findByText(/gone\.png \(couldn't be loaded\)/)).toBeInTheDocument();
    expect(screen.getByText(/📎 Report\.pdf/)).toBeInTheDocument();
  });
});
