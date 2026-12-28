import { describe, expect, it } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { clearResources } from "../api/resource";
import type { WatchedDevice } from "../api/netwatch";
import { NetworkWatchCard } from "./NetworkWatch";

const d = (over: Partial<WatchedDevice>): WatchedDevice => ({ id: "x", name: "x", kind: "client", first_seen: "2026-10-29T09:00:00+00:00", last_seen: null,
  trusted: true, important: false, blocked: false, online: true, offline_minutes: null, ...over });

describe("<NetworkWatchCard />", () => {
  it("asks about new devices, shows what's watched, and blocks", async () => {
    signIn();
    clearResources();
    const devices = [d({ id: "cc:09", name: "espressif", trusted: false }), d({ id: "bb:01", name: "Synology NAS", important: true, online: false, offline_minutes: 14 }),
      d({ id: "bb:02", name: "Brad's iPhone" })];
    const calls = mockFetch({
      "/api/v1/netwatch/cc%3A09/block": () => jsonResponse({ watching: true, devices: [{ ...devices[0], blocked: true, trusted: true }, ...devices.slice(1)] }),
      "/api/v1/netwatch": () => jsonResponse({ watching: true, devices }),
    });
    const user = userEvent.setup();
    render(<NetworkWatchCard />);
    const card = await screen.findByRole("region", { name: "Network watch" });
    expect(await within(card).findByText("espressif")).toBeInTheDocument();
    expect(within(card).getByText("Offline for 14 min")).toBeInTheDocument();
    expect(within(card).getByText("Everything else (1): star one to watch it")).toBeInTheDocument();
    await user.click(within(card).getByRole("button", { name: "Block it" }));
    await waitFor(() => expect(within(card).getByRole("button", { name: "Unblock" })).toBeInTheDocument());
    expect(JSON.parse(String(calls.at(-1)!.init.body))).toEqual({ blocked: true });
  });

  it("names a new device, and keeps what was typed when UniFi refuses", async () => {
    signIn();
    clearResources();
    const espressif = d({ id: "cc:09", name: "espressif", unifi_name: "espressif", trusted: false });
    let refuse = true;
    const calls = mockFetch({
      "/api/v1/netwatch/cc%3A09": () => refuse ? jsonResponse({ detail: "SirisAI: UniFi won't let SirisAI rename devices" }, 409)
        : jsonResponse({ watching: true, devices: [{ ...espressif, name: "Porch light", unifi_name: "Porch light", trusted: true }] }),
      "/api/v1/netwatch": () => jsonResponse({ watching: true, devices: [espressif] }),
    });
    const user = userEvent.setup();
    render(<NetworkWatchCard />);
    await user.click(await screen.findByRole("button", { name: "Describe espressif" }));
    await user.type(screen.getByRole("textbox", { name: "Name" }), "Porch light");
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("won't let SirisAI rename");
    expect(screen.getByRole("textbox", { name: "Name" })).toHaveValue("Porch light");
    refuse = false;
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(screen.queryByRole("textbox", { name: "Name" })).not.toBeInTheDocument());
    expect(JSON.parse(String(calls.at(-1)!.init.body))).toEqual({ label: "Porch light", owner: "", type: "" });
  });
});
