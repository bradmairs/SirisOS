import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import type { TwicePair } from "../api/tax";
import { Twice } from "./Twice";

const entry = { date: "2026-12-17", vendor: "Corner Fuel", description: "Petrol", amount: 65.2, doc_id: null };
const PAIR: TwicePair = { counted: { ...entry, id: "car_1", where: "car", doc_id: 7 }, held: { ...entry, id: "tx_1", where: "claims" }, same_receipt: false };
afterEach(() => vi.restoreAllMocks());

describe("entries that may be in twice", () => {
  it.each([["Keep in Car log", { keep: "car_1", other: "tx_1", same: true }], ["Keep in Claims", { keep: "tx_1", other: "car_1", same: true }], ["Two purchases", { keep: "car_1", other: "tx_1", same: false }]])(
    "%s", async (button, body) => {
      signIn();
      const calls = mockFetch({ "/api/v1/tax/twice": () => jsonResponse({ ok: true }) });
      const changed = vi.fn();
      render(<Twice pairs={[PAIR]} onChange={changed} />);
      const card = screen.getByRole("region", { name: "Might be in twice" });
      expect(within(card).getByText(/Claims: Corner Fuel.*not counted/)).toBeInTheDocument();
      await userEvent.setup().click(within(card).getByRole("button", { name: button }));
      await waitFor(() => expect(changed).toHaveBeenCalled());
      expect(JSON.parse(String(calls[0].init.body))).toEqual(body);
    });

  it("is one or the other when it's the same receipt, one button within the log, and nothing with no pairs", () => {
    const { rerender, container } = render(<Twice pairs={[{ ...PAIR, same_receipt: true }]} onChange={() => {}} />);
    expect(screen.queryByRole("button", { name: "Two purchases" })).toBeNull();
    rerender(<Twice pairs={[{ ...PAIR, held: { ...PAIR.held, where: "car" } }]} onChange={() => {}} />);
    expect(screen.getByRole("button", { name: "One purchase" })).toBeInTheDocument();
    rerender(<Twice onChange={() => {}} />);
    expect(container).toBeEmptyDOMElement();
  });
});
