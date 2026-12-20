import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { ReceiptsCard } from "../screens/Life";
import { clearResources } from "../api/resource";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { receiptText } from "./AddReceipt";

afterEach(() => { clearResources(); vi.restoreAllMocks(); });

const doc = { id: 5, added_at: "2026-12-18", filename: "IMG.jpg", title: "Harvey Norman: fridge", kind: "receipt", sender: "Harvey Norman", summary: "", due: [], note_title: null };

describe("SirisOS 12.53: adding a receipt by hand", () => {
  it("sends the photo and says what went into Things", async () => {
    signIn();
    const calls = mockFetch({
      "/api/v1/life/receipts": () => jsonResponse({ ...doc, things: [{ id: 1, name: "Fridge" }], already: 0 }),
      "/api/v1/life/documents": () => jsonResponse([]),
      "/api/v1/life/things/email": () => jsonResponse({ connected: false }),
    });
    const user = userEvent.setup();
    render(<MemoryRouter><ReceiptsCard /></MemoryRouter>);
    await user.upload(screen.getByLabelText("Choose a receipt"), new File(["jpg"], "IMG.jpg", { type: "image/jpeg" }));
    expect(await screen.findByText("Kept the receipt from Harvey Norman. Added to Things: Fridge.")).toBeInTheDocument();
    const sent = calls.find((c) => c.url === "/api/v1/life/receipts")!;
    expect(sent.init.method).toBe("POST");
    expect((sent.init.body as FormData).get("file")).toBeInstanceOf(File);
  });

  it("says when what was on it is already in Things, or there was nothing to keep", () => {
    expect(receiptText({ ...doc, things: [], already: 1 })).toBe("Kept the receipt from Harvey Norman. One thing on it was in Things already.");
    expect(receiptText({ ...doc, things: [], already: 1, linked: [{ id: 1, name: "Fridge" }] }))
      .toBe("Kept the receipt from Harvey Norman. One thing on it was in Things already. Added this receipt to Fridge, which had none.");
    expect(receiptText({ ...doc, sender: "", things: [], already: 0 })).toBe("Kept the receipt. Nothing on it to keep track of in Things (food and consumables are left out).");
  });
});
