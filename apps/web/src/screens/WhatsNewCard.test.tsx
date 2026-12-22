import { beforeEach, describe, expect, it } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { WhatsNewCard } from "./WhatsNewCard";

const news = { version: "13.2.0", since: "13.0.0", items: [
  { version: "13.2.0", headline: "Shortcuts on the computer", points: ["Jump to a section", "Add a task"] },
  { version: "13.1.0", headline: "Home opens sooner", points: [] },
] };

describe("What's new after an update", () => {
  beforeEach(() => { localStorage.clear(); signIn(); });

  it("says what each version brought, and goes with Got it", async () => {
    const calls = mockFetch({ "/api/v1/updates/new": (_u, init) => jsonResponse(init.method === "POST" ? { ...news, items: [] } : news) });
    render(<WhatsNewCard />);
    expect(await screen.findByText("Home opens sooner")).toBeTruthy();
    expect(screen.getByText("Jump to a section")).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "Got it" }));
    await waitFor(() => expect(screen.queryByText("What's new")).toBeNull());
    expect(calls.some((c) => c.url.endsWith("/updates/new/seen") && c.init.method === "POST")).toBe(true);
  });
});
