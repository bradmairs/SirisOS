import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { lockCron } from "../api/cron";
import { clearResources } from "../api/resource";
import { SecretPrompt } from "../components/SecretPrompt";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { UpsShutdown } from "./UpsShutdown";

const SERVERS = [{ name: "nas", has_ups: true, set_up: false, listening: true, practised_at: null, practice: null }, { name: "pi", has_ups: false, set_up: true, listening: true, practised_at: null, practice: null },
  { name: "gpu", has_ups: false, set_up: false, listening: false, practised_at: null, practice: null }];

function open(act: (b: Record<string, unknown>) => Response) {
  const calls = mockFetch({ "/api/v1/cron/unlock": () => jsonResponse({ key: "k1", expires_in: 600 }),
    "/api/v1/ups/shutdown": (_u, init) => (init?.method === "POST" ? act(JSON.parse(String(init.body))) : jsonResponse({ available: true, two_factor: true, servers: SERVERS })) });
  render(<MemoryRouter><UpsShutdown /><SecretPrompt /></MemoryRouter>);
  return { posts: () => calls.filter((c) => c.url.endsWith("/shutdown") && c.init.method === "POST").map((c) => JSON.parse(String(c.init.body))), user: userEvent.setup() };
}

describe("Shutting down in a power cut", () => {
  beforeEach(() => { clearResources(); lockCron(); signIn(); });
  afterEach(() => { clearResources(); localStorage.clear(); });

  it("says which servers will, and leaves the UPS's own machine alone", async () => {
    open(() => jsonResponse({}));
    expect(await screen.findByText("Will shut itself down · not practised yet")).toBeInTheDocument();
    expect(screen.getByText("Won't shut itself down in a power cut")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Set up nas" })).toBeNull();
  });

  it("sets one up with the UPS's login, a code and the server's password, and keeps none of them", async () => {
    const { posts, user } = open((b) => (b.sudo_password ? jsonResponse({ message: "gpu will shut itself down." }) : jsonResponse({ detail: "sudo_required: gpu needs me's password to set up safe shutdown." }, 403)));
    await user.click(await screen.findByRole("button", { name: "Set up gpu" }));
    const sheet = within(await screen.findByRole("dialog"));
    expect(sheet.getByRole("button", { name: "Set it up" })).toBeDisabled();
    await user.type(sheet.getByLabelText(/The UPS's password/), "upspass");
    await user.type(sheet.getByLabelText(/Code from your authenticator/), "123456");
    await user.click(sheet.getByRole("button", { name: "Set it up" }));
    await user.type(await screen.findByLabelText(/^Password/), "mine{enter}");
    expect(await screen.findByText(/gpu will shut itself down\./)).toBeInTheDocument();
    expect(posts().at(-1)).toEqual({ key: "k1", server: "gpu", action: "setup", user: "monuser", password: "upspass", sudo_password: "mine" });
    expect(JSON.stringify({ ...localStorage, ...sessionStorage })).not.toMatch(/upspass|mine"/);
  });

  it("a practice that fails says why", async () => {
    const { user } = open(() => jsonResponse({ detail: "It was told to shut down, and didn't." }, 409));
    await user.click(await screen.findByRole("button", { name: "Practise on pi" }));
    const sheet = within(await screen.findByRole("dialog"));
    expect(sheet.getByText(/nothing is turned off/)).toBeInTheDocument();
    await user.type(sheet.getByLabelText(/Code from your authenticator/), "123456");
    await user.click(sheet.getByRole("button", { name: "Practise" }));
    expect(await sheet.findByRole("alert")).toHaveTextContent("told to shut down, and didn't");
  });
});
