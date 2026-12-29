import { afterEach, describe, expect, it } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { clearResources } from "../api/resource";
import type { TaxYear } from "../api/tax";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { TaxScreen } from "./Tax";

const YEAR: TaxYear = {
  fy: 2027, label: "2026-27", start: "2026-07-01", end: "2027-06-30",
  claims: [{ id: "tx_1", date: "2026-11-03", vendor: "Officeworks", description: "Monitor", category: "equipment", amount: 1249, work_pct: 80, reimbursed: false,
    has_receipt: true, doc_id: 7, source: "email", claimable: 999.2, treatment: "depreciate", treatment_note: "Over $300: claim its decline in value", work: true }],
  by_category: [{ category: "equipment", label: "Tools and equipment", count: 1, claimable: 0, depreciate: 1 }],
  wfh: { hours: 100, rate: 0.7, claimable: 70 }, car: { km: 0, rate: 0.88, cap: 5000, claimable: 0 },
  work_total: 70, total: 70, missing_receipts: [], checks: [{ level: "ok", text: "Work claims come to $70.00: $300 or less" }],
  to_sort: [{ doc_id: 8, date: "2026-10-01", vendor: "Engineers Australia", description: "Membership", amount: 512.5, category: "professional" }],
  years: [2027, 2026], email_problem: null,
  categories: [{ id: "equipment", label: "Tools and equipment", hint: "Over $300 is depreciated" }, { id: "professional", label: "Memberships and registration", hint: "Fees" }],
};

afterEach(() => clearResources());

describe("SirisOS 11.18: tax claims", () => {
  it("shows the year, and claims a receipt from email with its guess filled in", async () => {
    signIn();
    const calls = mockFetch({ "/api/v1/tax/claims": () => jsonResponse({ id: "tx_2" }), "/api/v1/tax": () => jsonResponse(YEAR) });
    const user = userEvent.setup();
    render(<MemoryRouter><TaxScreen /></MemoryRouter>);
    expect(await screen.findByLabelText("Total to claim")).toHaveTextContent("$70.00");
    expect(screen.getByText(/\$300 or less/)).toBeInTheDocument();
    expect(screen.getByText(/depreciate/, { selector: ".item__subtitle" })).toBeInTheDocument();
    const sort = screen.getByRole("region", { name: "Receipts to sort" });
    await user.click(within(sort).getByRole("button", { name: "Claim Engineers Australia" }));
    expect(within(sort).getByRole("combobox", { name: "Category" })).toHaveValue("professional");
    expect(within(sort).getByRole("textbox", { name: "Amount" })).toHaveValue("512.5");
    await user.click(within(sort).getByRole("button", { name: "Add the claim" }));
    await waitFor(() => expect(calls.some((c) => c.url === "/api/v1/tax/claims")).toBe(true));
    const body = JSON.parse(String(calls.find((c) => c.url === "/api/v1/tax/claims")!.init.body));
    expect(body).toMatchObject({ doc_id: 8, amount: 512.5, category: "professional", work_pct: 100, has_receipt: true });
  });

  it("puts fuel in the car log when it's claimed, unless you say it wasn't for your car", async () => {
    signIn();
    const calls = mockFetch({ "/api/v1/tax/claims": () => jsonResponse({ id: "car_2", in: "car" }),
      "/api/v1/tax": () => jsonResponse({ ...YEAR, to_sort: [{ doc_id: 11, date: "2026-12-17", vendor: "Corner Fuel", description: "Fuel", amount: 65.2, category: "other-work", car_kind: "fuel" }] }) });
    const user = userEvent.setup();
    render(<MemoryRouter><TaxScreen /></MemoryRouter>);
    const sort = await screen.findByRole("region", { name: "Receipts to sort" });
    await user.click(within(sort).getByRole("button", { name: "Claim Corner Fuel" }));
    expect(within(sort).queryByRole("combobox", { name: "Category" })).toBeNull();
    await user.selectOptions(within(sort).getByRole("combobox", { name: "Goes in" }), "claims");
    expect(within(sort).getByRole("button", { name: "Add the claim" })).toBeInTheDocument();
    await user.selectOptions(within(sort).getByRole("combobox", { name: "Goes in" }), "car");
    await user.click(within(sort).getByRole("button", { name: "Add to the car log" }));
    await waitFor(() => expect(calls.some((c) => c.url === "/api/v1/tax/claims")).toBe(true));
    expect(JSON.parse(String(calls.find((c) => c.url === "/api/v1/tax/claims")!.init.body))).toMatchObject({ doc_id: 11, amount: 65.2, car: "fuel" });
  });

  it("opens a receipt with a tap, and says when there's no price or no receipt any more", async () => {
    signIn();
    const doc = { id: 8, added_at: "2026-10-01", filename: "", title: "Membership", kind: "receipt", sender: "Sample Institute", summary: "Sample Institute, 1 Oct 2026", due: [], note_title: null,
      files: [], text: "Total $512.50", total: 512.5, total_from: "receipt", no_total: null };
    const more = [{ doc_id: 9, date: "2026-10-02", vendor: "Parcel Shop", description: "Return", amount: null, category: "equipment", no_amount: "returned" as const },
      { doc_id: 10, date: "2026-10-03", vendor: "Pen Shop", description: "Order", amount: null, category: "equipment", no_amount: "not_found" as const }];
    mockFetch({ "/api/v1/life/documents/8": () => jsonResponse(doc), "/api/v1/life/documents/7": () => jsonResponse({ detail: "No such document" }, 404),
      "/api/v1/tax": () => jsonResponse({ ...YEAR, to_sort: [...YEAR.to_sort, ...more] }) });
    const user = userEvent.setup();
    render(<MemoryRouter><TaxScreen /></MemoryRouter>);
    const sort = await screen.findByRole("region", { name: "Receipts to sort" });
    expect(within(sort).getByText("$512.50")).toHaveClass("item__price");
    expect(within(sort).getByText("Return", { selector: ".item__price" })).toBeInTheDocument();
    expect(within(sort).getByText("No price")).toBeInTheDocument();
    await user.click(within(sort).getByText("Engineers Australia"));
    const sheet = await screen.findByRole("dialog", { name: "Receipt: Engineers Australia" });
    expect(await within(sheet).findByText(/\$512\.50, read from the receipt/)).toBeInTheDocument();
    expect(within(sheet).getByText("Total $512.50")).toBeInTheDocument();   // no file kept: its text is shown
    await user.click(within(sheet).getByRole("button", { name: "Close" }));
    // A saved claim opens its receipt too; its details are a tap further in. This one's receipt was removed.
    await user.click(screen.getByText("Officeworks"));
    const claim = await screen.findByRole("dialog", { name: "Receipt: Officeworks" });
    expect(await within(claim).findByText(/isn't kept any more/)).toBeInTheDocument();
    await user.click(within(claim).getByRole("button", { name: "Edit details" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.getByRole("form", { name: "Change the claim" })).toBeInTheDocument();
  });
});
