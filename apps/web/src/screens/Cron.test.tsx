import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { fromSchedule, lockCron, START, toSchedule, type CronJob } from "../api/cron";
import { clearResources } from "../api/resource";
import { fieldProblem, fill, shellWord, TEMPLATES, withLog } from "../data/cronTemplates";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { CronScreen } from "./Cron";

beforeEach(() => { clearResources(); lockCron(); signIn(); });
afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals(); });

const t = (id: string) => TEMPLATES.find((x) => x.id === id)!;
const job = (over: Partial<CronJob>): CronJob => ({ host: "brad@nas", schedule: "0 3 * * *", command: "/bin/a", line: "0 3 * * * /bin/a", enabled: true, name: "", description: "Every day at 03:00", inner: "/bin/a",
  next_run: "2026-12-21T03:00:00+11:00", last_run: null, watched: false, last_exit: null, last_exit_at: null, source: "crontab", run_as: "brad", editable: true, advice: [], ...over });
const HOSTS = [{ host: "brad@nas", hostname: "nas", reachable: true, jobs: [
  job({ name: "Nightly sync" }),
  job({ name: "Weekly reboot", line: "0 0 * * 0 reboot", inner: "reboot", schedule: "0 0 * * 0", advice: ["reboot usually needs root."] }),
  job({ line: "17 * * * * root x", inner: "run-parts", source: "/etc/crontab", run_as: "root", editable: false })] }];

function open(over: object = {}) {
  let n = 0;
  const calls = mockFetch({
    "/api/v1/cron/preview": (_u, init) => jsonResponse({ valid: true, description: `Runs ${JSON.parse(String(init?.body)).schedule}`, next_runs: [], advice: [], error: null }),
    "/api/v1/cron/unlock": (_u, init) => JSON.parse(String(init?.body)).code === "000000" ? jsonResponse({ detail: "That code didn't work." }, 422) : jsonResponse({ key: `k${++n}`, expires_in: 600 }),
    "/api/v1/cron/edit": () => jsonResponse({ line: "x" }),
    "/api/v1/cron/hosts/remove": () => jsonResponse({ hosts: [] }),
    "/api/v1/cron/hosts": (_u, init) => JSON.parse(String(init?.body)).pin === "4321" ? jsonResponse({ hostname: "pi-1" }) : jsonResponse({ detail: "pin: This needs your approval PIN." }, 403),
    "/api/v1/cron": () => jsonResponse({ available: true, hosts: HOSTS, at: null, cached: false, two_factor: true, ...over }),
  });
  render(<MemoryRouter><CronScreen /></MemoryRouter>);
  const bodies = (path: string) => calls.filter((c) => c.url.endsWith(path)).map((c) => JSON.parse(String(c.init.body)));
  return { bodies, user: userEvent.setup() };
}

describe("schedules", () => {
  it("go from the pickers to cron and back", () => {
    for (const s of ["*/15 * * * *", "7 * * * *", "0 3 * * *", "30 2 * * 0,1", "5 22 14 * *", "@reboot"]) {
      const w = fromSchedule(s);
      expect(w.kind).not.toBe("custom");
      expect(toSchedule(w)).toBe(s);
    }
    expect(fromSchedule("0 8 * * 1-5")).toMatchObject({ kind: "weekly", days: [1, 2, 3, 4, 5], time: "08:00" });
    expect(fromSchedule("0 0 * * 7").days).toEqual([0]);
    expect(fromSchedule("@weekly")).toMatchObject({ kind: "weekly", days: [0], time: "00:00" });
    for (const s of ["0 */6 * * *", "0 3 1 1,7 *", "*/7 * * * *", "0 3 1 * 1", "0 3 * * mon", "nonsense"]) expect(toSchedule(fromSchedule(s))).toBe(s);
    expect(toSchedule(START)).toBe("0 3 * * *");
  });
});

describe("templates", () => {
  it("fill in safely for the shell and for cron", () => {
    expect(fill(t("backup"), { from: "$HOME/Docker/", to: "/mnt/My NAS" })).toBe('tar -czf "/mnt/My NAS"/backup-$(date +\\%F).tar.gz $HOME/Docker');
    expect(shellWord("~/a b")).toBe('"$HOME/a b"');
    expect(shellWord("a$(reboot)`x`;")).toBe('"a\\$(reboot)\\`x\\`;"');
    expect(shellWord("https://x.y/?a=1&b=50%")).toBe('"https://x.y/?a=1&b=50\\%"');
    expect(shellWord('a\\"b\\%')).toBe('"a\\\\\\"b\\\\\\%"');
    expect(withLog("a && b", "My job!")).toBe('( a && b ) >> "$HOME/cron-my-job.log" 2>&1');
  });
  it("won't clear a whole disk or home folder", () => {
    const old = t("old-files");
    const bad = (v: string) => fieldProblem(old, old.fields[0], v);
    for (const v of ["", "/", "/home", "/home/brad", "/home/brad/", "$HOME", "$HOME/", "~", "~/", "backups", "/mnt/x/../..", "//", "/."]) expect(bad(v), v).not.toBeNull();
    for (const v of ["/mnt/backups", "$HOME/backups", "/home/brad/backups"]) expect(bad(v), v).toBeNull();
  });
  it("all open in the pickers with no unescaped %", () => {
    for (const x of TEMPLATES) {
      expect(fromSchedule(x.schedule).kind, x.id).not.toBe("custom");
      expect(/(^|[^\\])%/.test(x.command), x.id).toBe(false);
    }
  });
});

describe("<CronScreen />", () => {
  it("shows each job by name, what's wrong with one, and the system's own apart", async () => {
    const { user } = open();
    expect(await screen.findByText("Nightly sync")).toBeInTheDocument();
    expect(screen.getByText("1 needs a look")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Weekly reboot/ }));
    expect(screen.getByText("reboot usually needs root.")).toBeInTheDocument();
    expect(within(screen.getByRole("list", { name: "System jobs", hidden: true })).getByText("run-parts")).toBeInTheDocument();
  });

  it("adds one from a template with a code, then doesn't ask again for the next change", async () => {
    const { user, bodies } = open();
    await user.click(await screen.findByRole("button", { name: /New cron job/ }));
    await user.click(screen.getByRole("button", { name: /Restart a container/ }));
    const sheet = screen.getByRole("dialog");
    const add = within(sheet).getByRole("button", { name: "Add" });
    expect(add).toBeDisabled();
    await user.type(within(sheet).getByLabelText(/^Container/), "open-webui");
    await user.click(within(sheet).getByRole("button", { name: "Every day" }));
    await user.type(within(sheet).getByLabelText(/authenticator/), "000000");
    await waitFor(() => expect(add).toBeEnabled());
    await user.click(add);
    expect(await within(sheet).findByRole("alert")).toHaveTextContent("That code didn't work.");
    await user.type(within(sheet).getByLabelText(/authenticator/), "123456");
    await user.click(add);
    expect(await screen.findByText(/Added “Restart a container”/)).toBeInTheDocument();
    expect(bodies("/edit")).toEqual([{ action: "add", host: "brad@nas", schedule: "0 4 * * *", command: "docker restart open-webui", name: "Restart a container", watch: true, key: "k1" }]);

    await user.click(screen.getByRole("button", { name: /Nightly sync/ }));
    await user.click(screen.getByRole("button", { name: "Switch off" }));
    await waitFor(() => expect(bodies("/edit").at(-1)).toEqual({ action: "disable", host: "brad@nas", line: "0 3 * * * /bin/a", key: "k1" }));
    expect(bodies("/unlock")).toHaveLength(2);
    // Removing still asks
    if (!screen.queryByRole("button", { name: "Remove" })) await user.click(screen.getByRole("button", { name: /Nightly sync/ }));
    await user.click(screen.getByRole("button", { name: "Remove" }));
    const ask = screen.getByRole("dialog", { name: "Remove this job?" });
    expect(bodies("/edit")).toHaveLength(2);
    await user.click(within(ask).getByRole("button", { name: "Remove" }));
    await waitFor(() => expect(bodies("/edit").at(-1)).toMatchObject({ action: "delete" }));
  });

  it("edits only what changed", async () => {
    const { user, bodies } = open();
    await user.click(await screen.findByRole("button", { name: /Nightly sync/ }));
    await user.click(screen.getByRole("button", { name: "Edit" }));
    const sheet = screen.getByRole("dialog");
    expect(within(sheet).getByRole("button", { name: "Save" })).toBeDisabled();
    await user.click(within(sheet).getByRole("button", { name: "Every hour" }));
    await user.type(within(sheet).getByLabelText(/authenticator/), "123456");
    await waitFor(() => expect(within(sheet).getByRole("button", { name: "Save" })).toBeEnabled());
    await user.click(within(sheet).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(bodies("/edit")).toEqual([{ action: "change", host: "brad@nas", line: "0 3 * * * /bin/a", schedule: "0 * * * *", key: "k1" }]));
  });

  it("only looks until 2FA is set up", async () => {
    const { user } = open({ two_factor: false });
    await user.click(await screen.findByRole("button", { name: /Nightly sync/ }));
    expect(screen.queryByRole("button", { name: "Remove" })).toBeNull();
    expect(screen.queryByRole("button", { name: /New cron job/ })).toBeNull();
    expect(screen.getByRole("link", { name: /set up 2FA/ })).toHaveAttribute("href", "/terminal");
  });
});

describe("servers", () => {
  it("adds one, asking for SirisAI's PIN only when it wants it", async () => {
    const { bodies, user } = open();
    await user.click(await screen.findByRole("button", { name: "Add a server" }));
    const sheet = await screen.findByRole("dialog");
    const add = within(sheet).getByRole("button", { name: "Add it" });
    await user.type(within(sheet).getByLabelText(/User and address/), "brad@pi-1.test");
    expect(add).toBeDisabled();
    await user.type(within(sheet).getByLabelText(/Code from your authenticator/), "123456");
    expect(within(sheet).queryByLabelText(/SirisAI's PIN/)).toBeNull();
    await user.click(add);
    await user.type(await within(sheet).findByLabelText(/SirisAI's PIN/), "4321");
    await user.click(add);
    expect(await screen.findByText(/Added pi-1/)).toBeInTheDocument();
    expect(bodies("/cron/hosts")).toEqual([{ key: "k1", target: "brad@pi-1.test", pin: null }, { key: "k1", target: "brad@pi-1.test", pin: "4321" }]);
  });
  it("stops showing one, saying its jobs still run", async () => {
    const { bodies, user } = open();
    await user.click(await screen.findByRole("button", { name: "Stop showing this server" }));
    const sheet = await screen.findByRole("dialog");
    await user.type(within(sheet).getByLabelText(/Code from your authenticator/), "123456");
    await user.click(within(sheet).getByRole("button", { name: "Stop showing it" }));
    expect(await screen.findByText(/Its jobs still run/)).toBeInTheDocument();
    expect(bodies("/hosts/remove")).toEqual([{ key: "k1", target: "brad@nas", pin: null }]);
  });
});
