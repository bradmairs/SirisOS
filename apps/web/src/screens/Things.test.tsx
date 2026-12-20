import { describe, expect, it } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { clearResources } from "../api/resource";
import { PeopleCard, ThingsCard } from "./Things";

describe("Things & People (7.7)", () => {
  it("lists things with their warranty and adds one", async () => {
    signIn();
    clearResources();
    const calls = mockFetch({
      "/api/v1/life/things": (_url, init) => init.method === "POST" ? jsonResponse({ id: 9 }) : jsonResponse([
        { id: 1, name: "Dishwasher", brand: "Bosch", model: "", room: "Kitchen", bought: "2025-01-10", price: 1099, shop: "", warranty_until: "2026-11-20",
          manual: "https://bosch.example/manual", notes: "", document_id: null, warranty_days_left: 13, under_warranty: true },
      ]),
    });
    const user = userEvent.setup();
    render(<ThingsCard />);
    const card = await screen.findByRole("region", { name: "Things you own" });
    expect(await within(card).findByText("⚠ Warranty ends in 13 days")).toBeInTheDocument();
    expect(within(card).getByRole("link", { name: "Manual" })).toHaveAttribute("href", "https://bosch.example/manual");
    await user.click(within(card).getByRole("button", { name: "Add" }));
    await user.type(within(card).getByLabelText("What"), "TV");
    await user.type(within(card).getByLabelText("Warranty in months"), "24");
    await user.click(within(card).getByRole("button", { name: "Save" }));
    const post = calls.find((c) => c.init.method === "POST");
    expect(JSON.parse(String(post!.init.body))).toMatchObject({ name: "TV", warranty_months: 24 });
  });

  it("shows each thing's receipt, and gives one to a thing without (12.54)", async () => {
    signIn();
    clearResources();
    let given: number | null = null;
    const base = { brand: "", model: "", room: "", bought: "2026-12-19", price: 199, shop: "Bunnings", warranty_until: null, manual: "", notes: "" };
    const receipt = { title: "Bunnings: tools", sender: "Bunnings", summary: "Bunnings, 19 Dec 2026, $348.00" };
    const calls = mockFetch({
      "/api/v1/life/things/2/receipt": () => { given = 8; return jsonResponse({ id: 2 }); },
      "/api/v1/life/things/2": (_u, init) => { given = JSON.parse(String(init.body)).document_id; return jsonResponse({ id: 2 }); },
      "/api/v1/life/things": () => jsonResponse([{ ...base, id: 1, name: "Drill", document_id: 7, receipt }, { ...base, id: 2, name: "Sander", document_id: given, receipt: given ? receipt : null }]),
      "/api/v1/life/documents": () => jsonResponse([
        { id: 4, added_at: "2026-03-01T00:00:00", title: "JB Hi-Fi: TV", summary: "JB Hi-Fi, 1 Mar 2026", kind: "receipt", sender: "JB Hi-Fi", due: [] },
        { id: 7, added_at: "2026-12-19T00:00:00", title: "Bunnings: tools", summary: receipt.summary, kind: "receipt", sender: "Bunnings", due: [] }]),
    });
    const user = userEvent.setup();
    render(<ThingsCard />);
    const card = await screen.findByRole("region", { name: "Things you own" });
    expect(await within(card).findAllByText("Receipt: Bunnings, 19 Dec 2026, $348.00")).toHaveLength(1);
    await user.click(within(card).getByRole("button", { name: "Add the receipt for Sander" }));
    const list = await screen.findByRole("list", { name: "Kept receipts" });
    const picks = await within(list).findAllByRole("button");
    expect(picks[0]).toHaveTextContent("Bunnings: tools");  // bought the same day: first
    await user.click(picks[0]);
    expect(await within(card).findAllByText("Receipt: Bunnings, 19 Dec 2026, $348.00")).toHaveLength(2);
    expect(JSON.parse(String(calls.find((c) => c.init.method === "PUT")!.init.body))).toEqual({ document_id: 7 });
    expect(within(card).queryByRole("button", { name: /Add the receipt/ })).toBeNull();
  });

  it("sends a photo as a thing's receipt (12.54)", async () => {
    signIn();
    clearResources();
    const calls = mockFetch({
      "/api/v1/life/things/2/receipt": () => jsonResponse({ id: 2, document_id: 8 }),
      "/api/v1/life/things": () => jsonResponse([{ id: 2, name: "Couch", brand: "", model: "", room: "", bought: null, price: null, shop: "", warranty_until: null, manual: "", notes: "", document_id: null }]),
      "/api/v1/life/documents": () => jsonResponse([]),
    });
    const user = userEvent.setup();
    render(<ThingsCard />);
    await user.click(await screen.findByRole("button", { name: "Add the receipt for Couch" }));
    await user.upload(await screen.findByLabelText("Choose the receipt for Couch"), new File(["jpg"], "couch.jpg", { type: "image/jpeg" }));
    const sent = calls.find((c) => c.url === "/api/v1/life/things/2/receipt")!;
    expect((sent.init.body as FormData).get("file")).toBeInstanceOf(File);
  });

  it("shows birthdays and gift ideas", async () => {
    signIn();
    clearResources();
    mockFetch({
      "/api/v1/life/people/2/gifts": () => jsonResponse({ ideas: ["Sam loves pour-over coffee"], last_seen: { text: "6 days ago (2026-11-01): lunch." } }),
      "/api/v1/life/people": () => jsonResponse([{ id: 2, name: "Sam", relation: "friend", birthday: "1990-11-12", anniversary: null, notes: "",
        last_contact: null, keep_in_touch_days: null, days_to_birthday: 5, turning: 36 }]),
    });
    const user = userEvent.setup();
    render(<PeopleCard />);
    const card = await screen.findByRole("region", { name: "People" });
    expect(await within(card).findByText("birthday in 5 days (turning 36)")).toBeInTheDocument();
    await user.click(within(card).getByRole("button", { name: "Gift ideas and catch-ups for Sam" }));
    expect(await within(card).findByText(/pour-over coffee/)).toBeInTheDocument();
  });
});
