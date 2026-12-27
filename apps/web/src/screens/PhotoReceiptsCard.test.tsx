import { expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { clearResources } from "../api/resource";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { PhotoReceiptsCard } from "./PhotoReceiptsCard";

const show = (body: unknown) => {
  signIn();
  clearResources();
  mockFetch({ "/api/v1/photo-receipts": () => jsonResponse(body) });
  render(<MemoryRouter><PhotoReceiptsCard /></MemoryRouter>);
};

it("says where each receipt from Photos went, and why a photo stayed", async () => {
  show({ on: true, waiting: 0, phone: { at: "2026-12-28T07:40:00+11:00" }, items: [
    { id: "a", state: "filed", taken: "2026-12-27T14:10:00+11:00", shop: "Sample Fuel", bought: "2026-12-27", total: 71.4, where: "Car logbook", doc_id: 1 },
    { id: "b", state: "filed", taken: "2026-12-27T14:10:00+11:00", shop: "Sample Tyres", bought: "2026-12-27", total: 44, where: "Car logbook", doc_id: 2, held: "Its entry in the car logbook isn't there any more." },
    { id: "c", state: "unsure", taken: "2026-12-26T18:20:00+11:00", why: "The total couldn't be read for sure." }] });
  expect(await screen.findByText("Sample Fuel, $71.40")).toBeInTheDocument();
  expect(screen.getByText(/Car logbook · photo ready to delete/)).toBeInTheDocument();
  expect(screen.getByText(/the photo stays: Its entry in the car logbook/)).toBeInTheDocument();
  expect(screen.getByText("The total couldn't be read for sure. The photo stays in Photos.")).toBeInTheDocument();
});

it("says how to turn it on until the phone has", async () => {
  show({ on: true, waiting: 0, phone: {}, items: [] });
  expect(await screen.findByText(/Settings, Receipts from Photos/)).toBeInTheDocument();
});
