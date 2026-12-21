import { afterEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { clearResources } from "../api/resource";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { FeatureTracker, hidingRules } from "./FeatureTracker";
import { UnusedCard } from "./UnusedCard";
import { SectionTabs } from "./Sections";
import { SectionsUseScreen } from "../screens/SectionsUse";

afterEach(() => { clearResources(); vi.restoreAllMocks(); vi.unstubAllGlobals(); vi.useRealTimers(); localStorage.clear(); document.getElementById("sirisos-removed")?.remove(); });

const body = (init: RequestInit) => JSON.parse(String(init.body));
const NW = { id: "/house#Network Watch", kind: "sub", label: "Network Watch", section: "Smart Home", page: "/house", last_used: "2026-08-30",
  first_seen: "2026-08-01", idle_days: 98, decision: null };

describe("SirisOS 12.19: sections and cards not used in three months", () => {
  it("reports the menu's sections, a page's cards, and the one you tap; hides a removed card", async () => {
    signIn();
    const calls = mockFetch({ "/api/v1/features/seen": () => jsonResponse({ ok: true }),
      "/api/v1/features": () => jsonResponse({ due: [], removed: [], removed_ids: ["/house#Lights"], counting_since: null, unused_days: 90 }) });
    render(
      <MemoryRouter initialEntries={["/house"]}>
        <main className="shell">
          <FeatureTracker />
          <section aria-label="Network Watch"><button type="button">Scan</button><section aria-label="Inner">x</section></section>
          <section aria-label="Lights">y</section>
          <section aria-label="Trip to Hobart" data-feature-skip>z</section>
        </main>
      </MemoryRouter>);
    await waitFor(() => expect(calls.filter((c) => c.url.endsWith("/seen")).length).toBeGreaterThanOrEqual(2), { timeout: 3000 });
    const sent = calls.filter((c) => c.url.endsWith("/seen")).map((c) => body(c.init));
    const present = sent.flatMap((b) => b.present.map((p: { id: string }) => p.id));
    expect(present).toContain("/house");                                       // a menu section
    expect(present).toEqual(expect.arrayContaining(["/house#Network Watch", "/house#Lights"]));
    expect(present).not.toContain("/house#Inner");                             // only the outermost card
    expect(present).not.toContain("/house#Trip to Hobart");                    // names that change aren't tracked
    fireEvent.pointerDown(screen.getByRole("button", { name: "Scan" }));
    await waitFor(() => expect(calls.some((c) => c.url.endsWith("/seen") && body(c.init).used.includes("/house#Network Watch"))).toBe(true));
    await waitFor(() => expect(document.getElementById("sirisos-removed")?.textContent).toContain('section[aria-label="Lights"]'));
  });

  it("asks on Home: keep, remove or not now", async () => {
    signIn();
    let due = [NW, { ...NW, id: "/travel", kind: "section", label: "Trips", section: "Life Admin", page: "/travel" }];
    const calls = mockFetch({
      "/api/v1/features/decide": (_u, init) => { due = due.slice(1); return jsonResponse({ text: "Removed Network Watch and turned off its notifications. Bring it back any time from Sections you use.", due, removed: [], removed_ids: [body(init).id], counting_since: null, unused_days: 90 }); },
      "/api/v1/features": () => jsonResponse({ due, removed: [], removed_ids: [], counting_since: "2026-08-01", unused_days: 90 }),
    });
    render(<MemoryRouter><UnusedCard /></MemoryRouter>);
    expect(await screen.findByText(/Network Watch on Smart Home: last used .*2026, 3 months ago\. Keep it, or remove it from its page\?/)).toBeInTheDocument();
    expect(screen.getByText("1 more")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Remove it" }));
    expect(body(calls.find((c) => c.url.endsWith("/decide"))!.init)).toEqual({ id: "/house#Network Watch", choice: "remove" });
    expect(await screen.findByText(/turned off its notifications/)).toBeInTheDocument();
    expect(await screen.findByText(/Trips: last used/)).toBeInTheDocument();
  });

  it("leaves a removed page out of its section's tabs, and Sections you use brings it back", async () => {
    signIn();
    let removed = [{ ...NW, id: "/travel", kind: "section", label: "Trips", section: "Life Admin", page: "/travel", removed_on: "2026-12-01" }];
    const calls = mockFetch({
      "/api/v1/features/decide": () => { removed = []; return jsonResponse({ text: "Trips is back.", due: [], removed, removed_ids: [], counting_since: null, unused_days: 90 }); },
      "/api/v1/features": () => jsonResponse({ due: [], removed, removed_ids: removed.map((r) => r.id), counting_since: "2026-08-01", unused_days: 90 }),
      "/api/v1/home/usage": () => jsonResponse({ on: true, phases: {}, usually: {}, sections: {}, counting_since: null, menu_hidden: [] }),
    });
    render(<MemoryRouter initialEntries={["/life"]}><SectionTabs /><SectionsUseScreen /></MemoryRouter>);
    await screen.findByRole("button", { name: "Bring back" });
    expect(screen.queryByRole("link", { name: "Trips" })).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Things & People" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Bring back" }));
    expect(body(calls.find((c) => c.url.endsWith("/decide"))!.init)).toEqual({ id: "/travel", choice: "restore" });
    expect(await screen.findByText("Trips is back.")).toBeInTheDocument();
    await act(async () => undefined);
  });

  it("counts the tab that's open and hides removed tools, tabs and pages (12.67)", async () => {
    signIn();
    const calls = mockFetch({ "/api/v1/features/seen": () => jsonResponse({ ok: true }), "/api/v1/features": () => jsonResponse({ due: [], removed: [], removed_ids: [], counting_since: null, unused_days: 90 }) });
    render(<MemoryRouter initialEntries={["/health"]}><main className="shell"><FeatureTracker />
      <button role="tab" data-tab="Today" aria-selected={false}>Today</button><button role="tab" data-tab="Sleep" aria-selected>Sleep</button></main></MemoryRouter>);
    await waitFor(() => expect(calls.some((c) => c.url.endsWith("/seen") && body(c.init).used.includes("/health?tab=Sleep"))).toBe(true), { timeout: 3000 });
    const sent = calls.filter((c) => c.url.endsWith("/seen")).map((c) => body(c.init));
    expect(sent.flatMap((b) => b.present.map((p: { id: string }) => p.id))).toEqual(expect.arrayContaining(["/health?tab=Today", "/engineering/minutes"]));
    expect(sent.flatMap((b) => b.used)).not.toContain("/health?tab=Today");
    expect(hidingRules(new Set(["tool:talk", "/health?tab=Log", "/gym?tab=Routines", "*#Garden", "/work#CPD", "/engineering/minutes", "/travel"]), "/health")).toEqual([
      '[data-tool="talk"] { display: none !important; }', 'main.shell [data-tab="Log"] { display: none !important; }',
      'main.shell section[aria-label="Garden"] { display: none !important; }', 'a[href="/engineering/minutes"] { display: none !important; }']);
  });

  it("says what's hardly used, lists every tool least used first, and removes one after asking (12.67)", async () => {
    signIn();
    const tool = (id: string, label: string, days_used: number) => ({ id, kind: "tool", label, section: "Reviews", page: "/wrapup", last_used: days_used ? "2026-12-01" : null, first_seen: "2026-09-01", idle_days: 5, decision: null, why: "rare", days_used, counted_days: 90, every: 1 });
    const wrap = tool("tool:wrapup", "Evening wrap-up", 3);
    const calls = mockFetch({
      "/api/v1/features/decide": () => jsonResponse({ text: "Removed Evening wrap-up.", due: [], removed: [], removed_ids: [], counting_since: null, unused_days: 90 }),
      "/api/v1/features/parts": () => jsonResponse({ parts: [tool("tool:x", "Friday debrief", 0), wrap], unused_days: 90 }),
      "/api/v1/features": () => jsonResponse({ due: [wrap], removed: [], removed_ids: [], counting_since: "2026-08-01", unused_days: 90 }),
      "/api/v1/home/usage": () => jsonResponse({ on: true, phases: {}, usually: {}, sections: {}, counting_since: null, menu_hidden: [] }),
    });
    render(<MemoryRouter><SectionsUseScreen /></MemoryRouter>);
    expect(await screen.findByText("Evening wrap-up (Reviews): used on 3 days in the last three months.")).toBeInTheDocument();
    await userEvent.click(await screen.findByRole("button", { name: "Remove Evening wrap-up" }));
    expect(calls.some((c) => c.url.endsWith("/decide"))).toBe(false);
    const card = screen.getByRole("region", { name: "How much you use each tool" });
    await userEvent.click(within(card).getByRole("button", { name: "Remove it" }));
    expect(body(calls.find((c) => c.url.endsWith("/decide"))!.init)).toEqual({ id: "tool:wrapup", choice: "remove" });
    expect(await within(card).findByText("Removed Evening wrap-up.")).toBeInTheDocument();
  });
});
