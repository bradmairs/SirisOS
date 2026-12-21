import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { lockCron, type CronJob, type HermesJob } from "../api/cron";
import { clearResources } from "../api/resource";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { CronScreen } from "./Cron";

beforeEach(() => { clearResources(); lockCron(); signIn(); });
afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals(); });

const sys: CronJob = { host: "root@pi", schedule: "0 */12 * * *", command: "certbot -q renew", line: "0 */12 * * * root certbot -q renew", enabled: true, name: "",
  description: "Every 12 hours", inner: "certbot -q renew", next_run: null, last_run: null, watched: false, last_exit: null, last_exit_at: null,
  source: "/etc/cron.d/certbot", run_as: "root", editable: true, kind: "system", file: "/etc/cron.d/certbot", advice: [] };
const hermes: HermesJob = { host: "root@pi", kind: "hermes", id: "a1b2c3", name: "Morning digest", prompt: "Summarise my inbox", schedule: "0 7 * * *",
  description: "0 7 * * *", enabled: true, state: "scheduled", next_run: "2026-12-22T07:00:00+11:00", last_run: null, last_status: "error",
  last_error: "model timed out", profile: "", home: "/root/.hermes", source: "Hermes Agent", editable: true };

function open() {
  const calls = mockFetch({
    "/api/v1/cron/unlock": () => jsonResponse({ key: "k1", expires_in: 600 }),
    "/api/v1/cron/edit": () => jsonResponse({}),
    "/api/v1/cron": () => jsonResponse({ available: true, at: null, cached: false, two_factor: true,
      hosts: [{ host: "root@pi", hostname: "pi", reachable: true, system_access: "root", jobs: [sys], hermes: [hermes] }] }),
  });
  render(<MemoryRouter><CronScreen /></MemoryRouter>);
  const edits = () => calls.filter((c) => c.url.endsWith("/api/v1/cron/edit")).map((c) => JSON.parse(String(c.init.body)));
  return { edits, user: userEvent.setup() };
}

describe("12.62 cron", () => {
  it("shows Hermes Agent's jobs and pauses, runs and removes them through SirisAI", async () => {
    const { edits, user } = open();
    const list = await screen.findByRole("list", { name: "Hermes Agent jobs" });
    await user.click(within(list).getByRole("button", { name: /Morning digest/ }));
    expect(screen.getByText("model timed out")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Remove" }));
    expect(screen.getByText(/comes out of Hermes Agent's jobs/)).toBeInTheDocument();
    await user.type(screen.getByPlaceholderText("000000"), "123456");
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Remove" }));
    await waitFor(() => expect(edits()).toHaveLength(1));
    expect(edits()[0]).toMatchObject({ action: "delete", host: "root@pi", hermes_id: "a1b2c3", hermes_home: "/root/.hermes" });
    expect(edits()[0].line).toBeUndefined();
  });

  it("lets a system job be changed and removed when SirisAI is root there", async () => {
    const { edits, user } = open();
    await user.click(await screen.findByText(/The system's own/));
    expect(screen.getByText(/connects as root/)).toBeInTheDocument();
    await user.click(within(screen.getByRole("list", { name: "System jobs" })).getByRole("button", { name: /certbot/ }));
    expect(screen.queryByRole("button", { name: "Tell me if it fails" })).toBeNull();
    await user.click(screen.getByRole("button", { name: "Switch off" }));
    await user.type(screen.getByPlaceholderText("000000"), "123456");
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Switch off" }));
    await waitFor(() => expect(edits()).toHaveLength(1));
    expect(edits()[0]).toMatchObject({ action: "disable", host: "root@pi", line: sys.line, file: "/etc/cron.d/certbot" });
  });
});
