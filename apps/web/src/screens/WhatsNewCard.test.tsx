import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { clearResources } from "../api/resource";
import { WhatsNewCard } from "./WhatsNewCard";

const news = { version: "13.2.0", since: "13.0.0", items: [
  { version: "13.2.0", headline: "Shortcuts on the computer", points: ["Jump to a section", "Add a task"] },
  { version: "13.1.0", headline: "Home opens sooner", points: [] },
] };

describe("What's new after an update", () => {
  beforeEach(() => { localStorage.clear(); clearResources(); signIn(); });

  it("says what each version brought, and goes with Got it", async () => {
    const calls = mockFetch({ "/api/v1/updates/new": (_u, init) => jsonResponse(init.method === "POST" ? { ...news, items: [] } : news) });
    render(<WhatsNewCard />);
    expect(await screen.findByText("Home opens sooner")).toBeTruthy();
    expect(screen.getByText("Jump to a section")).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "Got it" }));
    await waitFor(() => expect(screen.queryByText("What's new")).toBeNull());
    expect(calls.some((c) => c.url.endsWith("/updates/new/seen") && c.init.method === "POST")).toBe(true);
  });

  it("shows the newest one's picture, and loads another's only once it's opened", async () => {
    URL.createObjectURL = vi.fn(() => "blob:picture"); URL.revokeObjectURL = vi.fn();
    const pictured = { ...news, items: [{ ...news.items[1], points: [] }, { ...news.items[0], pictures: [{ name: "shortcuts.jpg", alt: "The shortcuts" }] },
      { version: "13.0.1", headline: "A new card", points: ["The card"], pictures: [{ name: "gone.jpg", alt: "The card" }] }] };
    const calls = mockFetch({ "/api/v1/updates/new/pictures/shortcuts.jpg": () => new Response(new Blob(["x"]), { headers: { "Content-Type": "image/jpeg" } }),
      "/api/v1/updates/new/pictures/gone.jpg": () => jsonResponse({ detail: "no" }, 404), "/api/v1/updates/new": () => jsonResponse(pictured) });
    render(<WhatsNewCard />);
    expect(await screen.findByRole("img", { name: "The shortcuts" })).toHaveAttribute("src", "blob:picture");
    expect(calls.some((c) => c.url.includes("gone.jpg"))).toBe(false);
    await userEvent.click(screen.getByText("A new card"));
    await waitFor(() => expect(calls.some((c) => c.url.includes("gone.jpg"))).toBe(true));
    await waitFor(() => expect(document.querySelectorAll("figure")).toHaveLength(1));  // one that can't load leaves no gap
  });
});
