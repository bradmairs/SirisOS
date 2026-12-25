import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Link, MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { mockFetch, signIn } from "../test/helpers";
import { TrainingScreen } from "../screens/Training";
import { HealthScreen } from "../screens/Health";
import { Dock, activeTab } from "./Dock";
import { SECTIONS, SectionTabs, openHref, rememberTab, sectionHref } from "./Sections";
import { Sidebar } from "./Sidebar";
import { lastTab, rememberLastTab, screenHref } from "./tabMemory";

const section = (id: string) => SECTIONS.flatMap((g) => g.sections).find((s) => s.id === id)!;
function Where() { const l = useLocation(); return <p data-testid="where">{l.pathname + l.search}</p>; }
const where = () => screen.getByTestId("where").textContent;
function shell(at = "/") {
  signIn();
  mockFetch({});
  return render(
    <MemoryRouter initialEntries={[at]}>
      <Sidebar apps={[]} user="brad" open onClose={() => undefined} onSignOut={() => undefined} />
      <SectionTabs />
      <Where />
      <Link to="/health">From a card</Link>
      <Routes>
        <Route path="/health" element={<HealthScreen />} />
        <Route path="/fitness" element={<TrainingScreen />} />
        <Route path="*" element={<p>Elsewhere</p>} />
      </Routes>
    </MemoryRouter>,
  );
}
const menu = (name: string) => within(screen.getByRole("navigation", { name: "Screens" })).getByRole("link", { name });

afterEach(() => vi.restoreAllMocks());

describe("each section's last tab, while the app is in use (NEXT_VERSION)", () => {
  it("opens every section on its first tab after a full close, whatever was used before", () => {
    localStorage.setItem("sirisos.section.fitness", "/shoes");  // where older versions kept it, for good
    for (const s of SECTIONS.flatMap((g) => g.sections)) expect(sectionHref(s)).toBe(s.tabs[0].to);
    rememberTab("/trails");
    expect(sectionHref(section("fitness"))).toBe("/trails");
    sessionStorage.clear();  // what iOS does when the app is closed
    expect(sectionHref(section("fitness"))).toBe("/fitness");
  });

  it("reopens Health on the tab last used, and a tap on it while there goes back to Today", async () => {
    shell();
    expect(menu("Health")).toHaveAttribute("href", "/health");
    await userEvent.click(menu("Health"));
    expect(screen.getByRole("tab", { name: "Today" })).toHaveAttribute("aria-selected", "true");
    await userEvent.click(screen.getByRole("tab", { name: "Sleep" }));
    await userEvent.click(menu("Budget"));
    await userEvent.click(menu("Health"));
    expect(where()).toBe("/health?view=sleep");
    expect(screen.getByRole("tab", { name: "Sleep" })).toHaveAttribute("aria-selected", "true");
    await userEvent.click(menu("Health"));
    expect(where()).toBe("/health");
  });

  it("remembers both rows: the section's tab, and the tab inside it", async () => {
    shell("/fitness");
    await userEvent.click(screen.getByRole("tab", { name: "Running" }));
    await userEvent.click(within(screen.getByRole("navigation", { name: "Fitness" })).getByRole("link", { name: "SirisTrail" }));
    await userEvent.click(menu("Health"));
    await userEvent.click(menu("Fitness"));
    expect(where()).toBe("/trails");
    await userEvent.click(within(screen.getByRole("navigation", { name: "Fitness" })).getByRole("link", { name: "Fitness" }));
    expect(where()).toBe("/fitness?view=running");
  });

  it("leaves links to a page alone: they go where they say", async () => {
    rememberLastTab("/health", "/health?view=sleep");
    shell();
    await userEvent.click(screen.getByRole("link", { name: "From a card" }));
    expect(where()).toBe("/health");
    expect(lastTab("/health")).toBe("/health");
  });

  it("doesn't take an old address that moved for a tab", () => {
    rememberLastTab("/health", "/health?view=sleep");
    shell("/health?view=fitness");
    expect(where()).toContain("/fitness");
    expect(lastTab("/health")).toBe("/health?view=sleep");
  });

  it("remembers Tax's Car logbook, but not a page opened from a tab", () => {
    rememberTab("/tax/car");
    expect(sectionHref(section("budget"))).toBe("/tax/car");
    rememberTab("/engineering/hydro");
    expect(sectionHref(section("work"))).toBe("/engineering");
  });

  it("opens the tab bar's sections the same way, but never Home, and not a page with its own place in the bar", () => {
    rememberTab("/sections");
    rememberTab("/site-visit");
    rememberTab("/timeline");
    rememberLastTab("/career", "/career?view=cpd");
    expect(openHref("/", "Home")).toBe("/");
    expect(openHref("/work", "Work", ["/", "/work"])).toBe("/site-visit");
    expect(openHref("/wrapup", "Wrap Up")).toBe("/wrapup");  // it says Wrap Up, so that's what it opens
    expect(openHref("/career", "Career")).toBe("/career?view=cpd");
    rememberTab("/career");
    expect(openHref("/work", "Work", ["/", "/work", "/career"])).toBe("/work");
    expect(openHref("/work", "Work", ["/", "/work"])).toBe("/career?view=cpd");
  });

  it("lights the section's place in the bar on its other tabs", () => {
    const bar = [{ to: "/", label: "Home", end: true }, { to: "/work", label: "Work", end: false }, { to: "/wrapup", label: "Wrap Up", end: false }];
    expect(activeTab(bar, "/site-visit")).toBe(1);
    expect(activeTab(bar, "/timeline")).toBe(-1);
    expect(activeTab(bar, "/sections")).toBe(-1);
  });

  it("goes there from the iPhone app's bar too", async () => {
    const w = window as unknown as { webkit?: unknown; sirisosApp?: unknown; sirisosTab?: (to: string) => void };
    w.webkit = { messageHandlers: { sirisos: { postMessage: vi.fn(async () => null) } } };
    w.sirisosApp = { tabs: true };
    rememberLastTab("/brain", "/brain?view=x");
    signIn();
    mockFetch({});
    render(<MemoryRouter initialEntries={["/"]}><Dock /><Where /></MemoryRouter>);
    act(() => w.sirisosTab!("/brain"));
    expect(where()).toBe("/brain?view=x");
    act(() => w.sirisosTab!("/brain"));
    expect(where()).toBe("/brain");
    delete w.webkit; delete w.sirisosApp;
  });

  it("isn't changed by getting ready for offline, which opens every screen out of sight", async () => {
    const prep = await import("../api/prepare");
    vi.spyOn(prep, "inPrepFrame").mockReturnValue(true);
    rememberTab("/shoes");
    expect(lastTab("section:fitness")).toBeNull();
  });

  it("only takes an address that belongs to the screen", () => {
    rememberLastTab("/health", "/healthy");
    expect(screenHref("/health")).toBe("/health");
  });
});
