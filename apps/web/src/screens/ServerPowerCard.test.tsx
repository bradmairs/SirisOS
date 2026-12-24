import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { lockCron } from "../api/cron";
import { clearResources } from "../api/resource";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { SecretPrompt } from "../components/SecretPrompt";
import { ServerPowerCard } from "./ServerPowerCard";

beforeEach(() => { clearResources(); lockCron(); signIn(); });
afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals(); });

const SERVERS = [{ name: "pi", host: "192.0.2.1", up: true, last_ok: null, actions: ["reboot", "shutdown", "updates", "service"] }, { name: "nas", host: "192.0.2.2", up: false, last_ok: null, actions: ["wake"] }];
const CONTROLS = { available: true, pending: { action: "reboot", at: "2026-12-24T10:00:00+00:00" }, services: [{ unit: "smbd.service", name: "smbd", description: "File sharing", failed: true }, { unit: "nginx.service", name: "nginx", description: "Web server", failed: false }] };
function open(over: object = {}, act: (body: Record<string, unknown>) => Response = () => jsonResponse({ message: "pi is restarting. You'll be told when it's back." })) {
  const calls = mockFetch({
    "/api/v1/cron/unlock": () => jsonResponse({ key: "k1", expires_in: 600 }),
    "/api/v1/server-power/pi/controls": () => jsonResponse(CONTROLS),
    "/api/v1/server-power": (_u, init) => (init?.method === "POST" ? act(JSON.parse(String(init.body))) : jsonResponse({ available: true, set_up: true, two_factor: true, servers: SERVERS, ...over })),
  });
  render(<MemoryRouter><ServerPowerCard /><SecretPrompt /></MemoryRouter>);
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
    const { user } = open({}, () => jsonResponse({ detail: "Couldn't connect to pi" }, 409));
    expect(await screen.findByRole("button", { name: "Wake nas" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Restart nas" })).toBeNull();
    await user.click(screen.getByRole("button", { name: "Shut down pi" }));
    const sheet = await screen.findByRole("dialog");
    await user.type(within(sheet).getByLabelText(/Code from your authenticator/), "123456");
    await user.click(within(sheet).getByRole("button", { name: "Shut down" }));
    expect(await within(sheet).findByRole("alert")).toHaveTextContent("Couldn't connect to pi");
  });
  it("asks for SirisAI's PIN, then the server's password, and sends the same thing again with them", async () => {
    const PASSWORD = " it's $ecret ";
    const { posts, user } = open({}, (body) => {
      if (!body.pin) return jsonResponse({ detail: "pin_required: approving this needs your PIN" }, 403);
      if (!body.sudo_password) return jsonResponse({ detail: "sudo_required: pi needs me's password to restart nginx.service.\nTo not be asked, add: a rule" }, 403);
      if (body.sudo_password !== PASSWORD) return jsonResponse({ detail: "sudo_rejected: pi didn't accept that password for me." }, 403);
      return jsonResponse({ message: "Restarted nginx on pi." });
    });
    await user.click(await screen.findByRole("button", { name: "Restart a service on pi" }));
    const sheet = await screen.findByRole("dialog", { name: "Restart a service on pi" });
    await user.selectOptions(await within(sheet).findByLabelText(/Service/), "nginx.service");
    await user.type(within(sheet).getByLabelText(/Code from your authenticator/), "123456");
    await user.click(within(sheet).getByRole("button", { name: "Restart service" }));
    await user.type(await screen.findByLabelText("PIN"), "2468{enter}");
    const prompt = await screen.findByRole("dialog", { name: "Server password" });
    expect(prompt).toHaveTextContent("pi needs me's password to restart nginx.service.");
    expect(prompt).toHaveTextContent("a rule");
    await user.type(within(prompt).getByLabelText(/^Password/), "wrong{enter}");
    expect(await screen.findByRole("alert")).toHaveTextContent("didn't accept that password");
    const box = screen.getByLabelText(/^Password/);
    expect(box).toHaveValue("");
    expect(box).toHaveAttribute("type", "password");
    await user.type(box, `${PASSWORD}{enter}`);
    expect(await screen.findByText(/Restarted nginx on pi/)).toBeInTheDocument();
    expect(posts().at(-1)).toEqual({ key: "k1", server: "pi", action: "service", service: "nginx.service", pin: "2468", sudo_password: PASSWORD });
    expect(JSON.stringify({ ...localStorage, ...sessionStorage })).not.toContain("$ecret");
    expect(screen.queryByLabelText(/^Password/)).toBeNull();
  });
  it("does nothing more when the password isn't given", async () => {
    const { posts, user } = open({}, () => jsonResponse({ detail: "sudo_required: pi needs me's password to restart it." }, 403));
    await user.click(await screen.findByRole("button", { name: "Restart pi" }));
    const sheet = await screen.findByRole("dialog");
    await user.selectOptions(within(sheet).getByLabelText("When"), "15");
    await user.type(within(sheet).getByLabelText(/Code from your authenticator/), "123456");
    await user.click(within(sheet).getByRole("button", { name: "Restart" }));
    await user.click(within(await screen.findByRole("dialog", { name: "Server password" })).getByRole("button", { name: "Cancel" }));
    expect(await within(sheet).findByRole("alert")).toHaveTextContent("Not done");
    expect(posts()).toEqual([{ key: "k1", server: "pi", action: "reboot", delay_minutes: 15 }]);
  });
  it("shows a restart that's waiting, and cancels it", async () => {
    const { posts, user } = open({}, () => jsonResponse({ message: "Cancelled. pi stays on." }));
    await user.click(await screen.findByRole("button", { name: "Cancel it on pi" }));
    const sheet = await screen.findByRole("dialog");
    await user.type(within(sheet).getByLabelText(/Code from your authenticator/), "123456");
    await user.click(within(sheet).getByRole("button", { name: "Cancel it" }));
    expect(await screen.findByText(/pi stays on/)).toBeInTheDocument();
    expect(posts()).toEqual([{ key: "k1", server: "pi", action: "cancel" }]);
  });
  it("says how to set it up when SirisAI has no servers", async () => {
    open({ set_up: false, servers: [] });
    expect(await screen.findByText(/No servers yet/)).toBeInTheDocument();
  });
});
