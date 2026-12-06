import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { DevicesCard } from "./DevicesCard";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("paired devices (12.21)", () => {
  it("makes a pairing code and unpairs a device", async () => {
    signIn();
    let listed = [{ id: "d1", name: "Brad's iPhone", platform: "ios", created_at: "2026-12-06T00:00:00Z", last_seen: null, app_version: "0.1.0", app_outdated: true }];
    const calls = mockFetch({
      "/api/v1/devices/pair": () => jsonResponse({ code: "ABCD-EFGH", expires_in: 600 }),
      "/api/v1/devices/d1": () => { listed = []; return jsonResponse({ removed: true }); },
      "/api/v1/devices": () => jsonResponse({ devices: listed }),
    });
    vi.spyOn(window, "confirm").mockReturnValue(true);
    const user = userEvent.setup();
    render(<DevicesCard />);
    const card = screen.getByRole("region", { name: "Paired devices" });
    expect(await within(card).findByText("Brad's iPhone")).toBeInTheDocument();
    expect(within(card).getByText(/app 0\.1\.0/)).toBeInTheDocument();
    expect(within(card).getByText(/update it from TestFlight/)).toBeInTheDocument();
    await user.click(within(card).getByRole("button", { name: "Pair a device" }));
    expect(await within(card).findByLabelText("Pairing code")).toHaveTextContent("ABCD-EFGH");
    expect(within(card).getByText(/stops in 10 min/)).toBeInTheDocument();
    await user.click(within(card).getByRole("button", { name: "Unpair Brad's iPhone" }));
    expect(calls.some((c) => c.url === "/api/v1/devices/d1" && c.init.method === "DELETE")).toBe(true);
    expect(within(card).queryByText("Brad's iPhone")).not.toBeInTheDocument();
  });
});
