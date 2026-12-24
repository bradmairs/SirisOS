import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { lockCron } from "../api/cron";
import { clearResources } from "../api/resource";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { ServerPowerCard } from "./ServerPowerCard";

beforeEach(() => { clearResources(); lockCron(); signIn(); });
afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals(); });

const SERVERS = [{ name: "pi", host: "192.0.2.1", up: true, last_ok: null, actions: ["reboot", "shutdown"] }, { name: "nas", host: "192.0.2.2", up: false, last_ok: null, actions: ["wake"] }];
function open(over: object = {}, act: () => Response = () => jsonResponse({ message: "pi is restarting. You'll be told when it's back." })) {
  const calls = mockFetch({
    "/api/v1/cron/unlock": () => jsonResponse({ key: "k1", expires_in: 600 }),
    "/api/v1/server-power": (_u, init) => (init?.method === "POST" ? act() : jsonResponse({ available: true, set_up: true, two_factor: true, servers: SERVERS, ...over })),
  });
  render(<MemoryRouter><ServerPowerCard /></MemoryRouter>);
  return { posts: () => calls.filter((c) => c.url.endsWith("/api/v1/server-power") && c.init.method === "POST").map((c) => JSON.parse(String(c.init.body))), user: userEvent.setup() };
}

describe("ServerPowerCard", () => {
  it("asks and needs a code before it restarts anything", async () => {
    const { posts, user } = open();
    await user.click(await screen.findByRole("button", { name: "Restart pi" }));
    const sheet = await screen.findByRole("dialog");
    expect(within(sheet).getByRole("button", { name: "Restart" })).toBeDisabled();
    expect(posts()).toEqual([]);
    await user.type(within(sheet).getByLabelText(/Code from your authenticator/), "123456");
    await user.click(within(sheet).getByRole("button", { name: "Restart" }));
    expect(await screen.findByText(/pi is restarting/)).toBeInTheDocument();
    expect(posts()).toEqual([{ key: "k1", server: "pi", action: "reboot" }]);
  });
  it("offers only Wake for one that's off, and says why something failed", async () => {
    const { user } = open({}, () => jsonResponse({ detail: "brad needs passwordless sudo for this" }, 409));
    expect(await screen.findByRole("button", { name: "Wake nas" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Restart nas" })).toBeNull();
    await user.click(screen.getByRole("button", { name: "Shut down pi" }));
    const sheet = await screen.findByRole("dialog");
    await user.type(within(sheet).getByLabelText(/Code from your authenticator/), "123456");
    await user.click(within(sheet).getByRole("button", { name: "Shut down" }));
    expect(await within(sheet).findByRole("alert")).toHaveTextContent("passwordless sudo");
  });
  it("says how to set it up when SirisAI has no servers", async () => {
    open({ set_up: false, servers: [] });
    expect(await screen.findByText(/No servers yet/)).toBeInTheDocument();
  });
});
