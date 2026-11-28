import { afterEach, describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { clearResources } from "../api/resource";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { TimelineScreen } from "./Timeline";

describe("Timeline (12.9)", () => {
  afterEach(() => clearResources());

  it("shows a day from every section and finds when something last happened", async () => {
    signIn();
    mockFetch({
      "/api/v1/timeline/search": () => jsonResponse({ q: "bunnings", count: 2, last: null, events: [
        { at: null, day: "2026-11-20", kind: "spending", title: "Spent $42.50", detail: "BUNNINGS $42.50", url: "/budget" }] }),
      "/api/v1/timeline": () => jsonResponse({ day: "2026-11-21", kinds: ["walk", "dinner"], events: [
        { at: "2026-11-21T09:04", day: "2026-11-21", kind: "walk", title: "Kaiapoi loop", detail: "6.6 km · 70 min", url: "/trails" },
        { at: null, day: "2026-11-21", kind: "dinner", title: "Spag bol", detail: "Dinner", url: "/meals" }] }),
    });
    render(<MemoryRouter initialEntries={["/timeline?day=2026-11-21"]}><TimelineScreen /></MemoryRouter>);
    expect(await screen.findByText("Kaiapoi loop")).toBeTruthy();
    expect(screen.getByText("Spag bol")).toBeTruthy();
    expect(screen.getByText(/Saturday.*21.*2026/)).toBeTruthy();
    await userEvent.type(screen.getByLabelText("Search the timeline"), "bunnings");
    await userEvent.click(screen.getByRole("button", { name: /Find/ }));
    expect(await screen.findByText("2 times in the last year")).toBeTruthy();
    expect(screen.getByText("BUNNINGS $42.50")).toBeTruthy();
  });
});
