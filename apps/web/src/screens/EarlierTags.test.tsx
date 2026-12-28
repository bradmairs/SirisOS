import { beforeEach, describe, expect, it } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { clearResources } from "../api/resource";
import type { SleepTag, SleepTags, TaggedEvening } from "../api/health";
import { EarlierTagsCard } from "./SleepPlan";

const NOW = new Date(2027, 0, 5, 9);

describe("earlier sleep tags", () => {
  beforeEach(() => { localStorage.clear(); clearResources(); signIn(); });

  function serve() {
    const evenings: Record<string, SleepTag[]> = {
      "2027-01-04": [{ key: "alcohol", label: "Alcohol", on: false, source: null }],
      "2027-01-02": [{ key: "alcohol", label: "Alcohol", on: true, source: "you" }, { key: "nap", label: "Nap", on: false, source: "apple_health" }],
    };
    const page = (date: string): SleepTags => ({ date, tags: evenings[date], first: "2026-01-05", yours: evenings[date].some((t) => t.source === "you") });
    return mockFetch({
      "/api/v1/health/tags/history": (url) => {
        const until = new URL(url, "http://x").searchParams.get("until");
        const rows: TaggedEvening[] = Object.keys(evenings).filter((d) => !until || d <= until).map((date) => ({ date, yours: true, sleep_h: 6.5, readiness: 58, rested: 2,
          tags: evenings[date].filter((t) => t.on).map((t) => ({ key: t.key, label: t.label, source: "you", night: false })) }));
        return jsonResponse({ first: "2026-01-05", evenings: rows });
      },
      "/api/v1/health/tags": (url, init) => {
        if (init?.method !== "PUT") return jsonResponse(page(new URL(url, "http://x").searchParams.get("date") ?? "2027-01-04"));
        const body = JSON.parse(String(init.body)) as { date: string; tags: Record<string, boolean | null> };
        evenings[body.date] = evenings[body.date].map((t) => (t.key in body.tags ? { ...t, on: !!body.tags[t.key], source: body.tags[t.key] === null ? null : "you" } : t));
        return jsonResponse(page(body.date));
      },
    });
  }
  const sent = (calls: ReturnType<typeof mockFetch>) => calls.filter((c) => c.init?.method === "PUT").map((c) => JSON.parse(String(c.init!.body)));

  it("starts folded, asks for nothing until it's opened, and folds again", async () => {
    const calls = serve();
    render(<EarlierTagsCard now={NOW} />);
    const head = screen.getByRole("button", { name: "Earlier sleep tags" });
    expect(head).toHaveAttribute("aria-expanded", "false");
    expect(calls).toHaveLength(0);
    fireEvent.click(head);
    expect(await screen.findByRole("button", { name: /2 Jan/ })).toBeTruthy();
    fireEvent.click(head);
    expect(head).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("button", { name: /2 Jan/ })).toBeNull();
    expect(screen.queryByLabelText("Go to")).toBeNull();
  });

  it("lists each evening with its tags and night, and changes the one you open", async () => {
    const calls = serve();
    const user = userEvent.setup();
    render(<EarlierTagsCard now={NOW} />);
    fireEvent.click(screen.getByRole("button", { name: "Earlier sleep tags" }));
    const row = await screen.findByRole("button", { name: /2 Jan/ });
    expect(row.textContent).toMatch(/6h 30m · readiness 58 · rested 2\/5/);
    expect(row.textContent).toMatch(/Alcohol/);
    await user.click(row);
    const chips = await screen.findByRole("group", { name: "The evening's tags" });
    await user.click(within(chips).getByRole("button", { name: "Alcohol" }));
    await waitFor(() => expect(screen.getByRole("button", { name: /2 Jan/ }).textContent).toMatch(/No tags/));
    expect(sent(calls)).toEqual([{ tags: { alcohol: false }, date: "2027-01-02" }]);
  });

  it("takes back what you said about a night", async () => {
    const calls = serve();
    const user = userEvent.setup();
    render(<EarlierTagsCard now={NOW} />);
    fireEvent.click(screen.getByRole("button", { name: "Earlier sleep tags" }));
    await user.click(await screen.findByRole("button", { name: /2 Jan/ }));
    await user.click(await screen.findByRole("button", { name: "Clear my answers for this night" }));
    await waitFor(() => expect(screen.queryByRole("button", { name: "Clear my answers for this night" })).toBeNull());
    expect(sent(calls)).toEqual([{ tags: { alcohol: null }, date: "2027-01-02" }]);
  });

  it("goes to a date and back, and not past yesterday", async () => {
    const calls = serve();
    render(<EarlierTagsCard now={NOW} />);
    fireEvent.click(screen.getByRole("button", { name: "Earlier sleep tags" }));
    await screen.findByRole("button", { name: /4 Jan/ });
    fireEvent.change(screen.getByLabelText("Go to"), { target: { value: "2027-01-02" } });
    await waitFor(() => expect(screen.queryByRole("button", { name: /4 Jan/ })).toBeNull());
    expect(await screen.findByRole("group", { name: "The evening's tags" })).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Go to"), { target: { value: "2027-02-01" } });
    expect(calls.some((c) => c.url.includes("until=2027-02-01"))).toBe(false);
    await userEvent.setup().click(screen.getByRole("button", { name: "Latest" }));
    expect(await screen.findByRole("button", { name: /4 Jan/ })).toBeTruthy();
  });
});
