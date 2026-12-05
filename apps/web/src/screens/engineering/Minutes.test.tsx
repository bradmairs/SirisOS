import { afterEach, describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { clearResources } from "../../api/resource";
import { jsonResponse, mockFetch, signIn } from "../../test/helpers";
import { MinutesScreen } from "./Minutes";

const DOC = {
  id: "m_0123456789", created: "2026-12-05T00:00:00Z", updated: "2026-12-05T00:01:00Z", status: "done", progress: [1, 1], error: null,
  meta: { title: "Stage 3 design review", project: "Riverside", date: "2026-12-04", time: "10:00", location: "Microsoft Teams", chair: "Alex", minute_taker: "Brad", attendees: ["Alex Chen", "Sam Patel"], apologies: [] },
  speakers: ["Alex Chen", "Sam Patel"], transcript_chars: 3000, transcript_start: "Alex Chen: Morning",
  minutes: { summary: "The pump station was reviewed.", items: [{ heading: "Pump station", points: ["Ten starts an hour."], decisions: ["Keep four hours storage."] }],
    actions: [{ action: "Add the clause reference", owner: "Sam Patel", due: "Friday", status: "Open" }], next_meeting: "Thursday the 18th" },
  learning: { status: "done", error: null, filed: [{ topic: "Pump station storage", learning: "Four hours with a generator point.", note: "Sewer Pump Stations", action: "updated", path: "" }] },
};

describe("Meeting minutes (12.17)", () => {
  afterEach(() => clearResources());

  it("shows the minutes to check, the Word download and what Siris learned", async () => {
    signIn();
    mockFetch({
      "/api/v1/engineering/minutes/m_0123456789/link": () => jsonResponse({ url: "/api/v1/engineering/minutes/m_0123456789/docx?link=1.a", filename: "2026-12-04 Stage 3 design review minutes.docx" }),
      "/api/v1/engineering/minutes/m_0123456789": () => jsonResponse(DOC),
    });
    render(<MemoryRouter initialEntries={["/engineering/minutes/m_0123456789"]}><Routes><Route path="/engineering/minutes/:id" element={<MinutesScreen />} /></Routes></MemoryRouter>);
    expect(await screen.findByDisplayValue("The pump station was reviewed.")).toBeTruthy();
    expect(screen.getByDisplayValue("Add the clause reference")).toBeTruthy();
    const link = await screen.findByText(/Download Word document/);
    expect(link.closest("a")!.getAttribute("download")).toBe("2026-12-04 Stage 3 design review minutes.docx");
    expect(screen.getByText("Pump station storage")).toBeTruthy();
    expect(screen.getByText(/Added to Sewer Pump Stations/)).toBeTruthy();
  });
});
