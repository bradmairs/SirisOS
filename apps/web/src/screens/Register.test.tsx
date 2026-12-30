import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { clearResources } from "../api/resource";
import { find, type Entry, type Kind, type Register } from "../api/register";
import { RegisterDrafts } from "../components/RegisterDrafts";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { RegisterScreen } from "./Register";

// Every entry here is made up.
const kinds: Kind[] = [
  { id: "decision", label: "Decisions", one: "Decision", main: "description", note: false, fields: [{ key: "date", label: "Date", type: "date" }, { key: "project", label: "Project", type: "text" }, { key: "description", label: "Decision", type: "long" }, { key: "action", label: "Action", type: "long" }] },
  { id: "learning", label: "Learnings", one: "Learning", main: "learning", note: true, fields: [{ key: "date", label: "Date", type: "date" }, { key: "area", label: "Area", type: "text" }, { key: "learning", label: "Learning", type: "long" }] },
];
const entry = (id: string, kind: string, fields: Record<string, string>, more: Partial<Entry> = {}): Entry => ({ id, kind, number: "1", fields, from: "spreadsheet", added_at: "2026-12-01", pictures: [], odd_date: null, ...more });
const reg = (more: Partial<Register> = {}): Register => ({ kinds, tray: { pictures: [], rows: [] }, entries: [
  entry("a", "decision", { date: "2026-03-02", project: "Example Creek", description: "Use twin pipes", action: "Tell the surveyor" }),
  entry("b", "decision", { date: "2925-04-01", project: "Sample Street", description: "Go north" }, { odd_date: "The year is 2925." }),
  entry("c", "learning", { date: "2026-05-01", area: "Survey", learning: "Ask which datum" })], ...more });
const body = (c: { init: RequestInit }) => JSON.parse(String(c.init.body));
const page = (at = "/register") => render(<MemoryRouter initialEntries={[at]}><RegisterScreen /></MemoryRouter>);
const none = { "/api/v1/register/drafts": () => jsonResponse({ ask: true, drafts: [] }), "/api/v1/register/notes": () => jsonResponse({ notes: [], reached: true }) };
const START = { q: "", kind: "", group: "", year: "", check: false };

describe("The work register", () => {
  beforeEach(signIn);
  afterEach(() => { clearResources(); localStorage.clear(); vi.unstubAllGlobals(); });

  it("finds entries by any word in them, the month too, newest first", () => {
    const ids = (f: object) => find(reg(), { ...START, ...f }).map((e) => e.id);
    expect(ids({})).toEqual(["b", "c", "a"]);
    expect(ids({ q: "surveyor twin" })).toEqual(["a"]);
    expect(ids({ q: "decision mar" })).toEqual(["a"]);
    expect(ids({ group: "Survey" })).toEqual(["c"]);
    expect(ids({ year: "2026", kind: "decision" })).toEqual(["a"]);
    expect(ids({ check: true })).toEqual(["b"]);
  });

  it("searches, opens an entry and changes only what you changed", async () => {
    const calls = mockFetch({ ...none, "/api/v1/register/entries/b": () => jsonResponse(reg()), "/api/v1/register": () => jsonResponse(reg()) });
    page();
    fireEvent.change(await screen.findByLabelText("Search the register"), { target: { value: "north" } });
    expect(await screen.findByText("1 of 3 entries")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Go north/ }));
    const sheet = within(screen.getByRole("dialog"));
    expect(sheet.getByText(/is that right\? The year is 2925/)).toBeTruthy();
    fireEvent.click(sheet.getByRole("button", { name: "Change it" }));
    fireEvent.change(sheet.getByLabelText("Date"), { target: { value: "2026-04-01" } });
    fireEvent.click(sheet.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(calls.some((c) => c.init.method === "PATCH")).toBe(true));
    expect(body(calls.find((c) => c.init.method === "PATCH")!)).toEqual({ fields: { date: "2026-04-01" } });
  });

  it("adds a decision to the register, and a learning to your notes", async () => {
    const calls = mockFetch({ ...none, "/api/v1/register/entries": () => jsonResponse({ note: "Datum", page: reg() }), "/api/v1/register": () => jsonResponse(reg()) });
    page();
    await screen.findByText("3 entries");
    fireEvent.click(screen.getByRole("button", { name: "Add" }));
    const sheet = within(screen.getByRole("dialog"));
    expect(sheet.queryByText(/note in Siris/)).toBeNull();
    fireEvent.click(sheet.getByRole("button", { name: "Learning" }));
    expect(sheet.getByText(/Saved as a note in Siris/)).toBeTruthy();
    expect((sheet.getByRole("button", { name: "Save the note" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(sheet.getByLabelText("Learning", { selector: "textarea" }), { target: { value: "Check the datum" } });
    fireEvent.click(sheet.getByRole("button", { name: "Save the note" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(body(calls.find((c) => c.init.method === "POST")!)).toMatchObject({ kind: "learning", fields: { learning: "Check the datum" } });
  });

  it("shows what's in a spreadsheet before bringing it in", async () => {
    const report = { pictures: 2, rows: 1, warnings: ["Decisions: 1 comment on cells can't be brought in."], sheets: [
      { title: "Decisions", kind: "decision", new: 35, changed: 0, kept_yours: 0, same: 0, deleted: 0, empty: 7, headings: ["Cost"], pictures: 2 }, { title: "Cover", kind: null, new: 0, changed: 0, kept_yours: 0, same: 0, deleted: 0, empty: 0, headings: [], pictures: 0 }] };
    const calls = mockFetch({ ...none, "/api/v1/register/import": (url) => jsonResponse(String(url).includes("look") ? { report } : { report, page: reg() }), "/api/v1/register": () => jsonResponse(reg({ entries: [] })) });
    page();
    fireEvent.click(await screen.findByRole("button", { name: "Import the spreadsheet" }));
    fireEvent.change(screen.getByLabelText("Spreadsheet file"), { target: { files: [new File(["x"], "r.xlsx")] } });
    expect(await screen.findByText(/35 new entries · 2 pictures · 7 numbered rows with nothing in them, skipped · extra column kept: Cost/)).toBeTruthy();
    expect(screen.getByText(/no entries, so nothing to bring in/)).toBeTruthy();
    expect(screen.getByText(/1 comment on cells/)).toBeTruthy();
    expect(calls.filter((c) => c.url.endsWith("/import"))).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: "Bring it in" }));
    expect(await screen.findByText("It's in.")).toBeTruthy();
    expect(screen.getByText("3 entries")).toBeTruthy();
  });

  it("puts a picture where you say, not where it guesses", async () => {
    vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: () => "blob:x", revokeObjectURL: () => undefined }));
    const tray = { rows: [], pictures: [{ id: "0123456789ab", shown: true, sheet: "Decisions", row: 2, near: "a" }] };
    const calls = mockFetch({ ...none, "/api/v1/register/pictures/0123456789ab": (_url, init) => (init?.method === "PUT" ? jsonResponse(reg()) : new Response("x")), "/api/v1/register": () => jsonResponse(reg({ tray })) });
    page();
    fireEvent.click(await screen.findByRole("button", { name: "Go through them" }));
    expect(screen.getByText("Closest entry: Use twin pipes")).toBeTruthy();
    expect(calls.some((c) => c.init.method === "PUT")).toBe(false);
    fireEvent.change(screen.getByLabelText("Find the entry it belongs to"), { target: { value: "datum" } });
    fireEvent.click(within(screen.getByRole("region", { name: "To put in place" })).getByRole("button", { name: /Ask which datum/ }));
    await waitFor(() => expect(screen.queryByRole("region", { name: "To put in place" })).toBeNull());
    expect(body(calls.find((c) => c.init.method === "PUT")!)).toEqual({ entry: "c" });
  });
});

describe("What SirisAI noticed", () => {
  beforeEach(signIn);
  afterEach(() => { clearResources(); localStorage.clear(); });
  const drafts = [{ id: "reg_1", kind: "decision", fields: { description: "Move the valve" }, missing: ["project"], quote: "Let's move it.", where: "Your chat", on: "2026-12-29" }, { id: "reg_2", kind: "learning", fields: { learning: "Ask first" }, missing: [], quote: "", where: "Your chat", on: null }];

  it("asks on Home one at a time, with the date filled in, and can be turned down", async () => {
    const calls = mockFetch({ "/api/v1/register/drafts/reg_1": () => jsonResponse({ entry: "e" }), "/api/v1/register/drafts/reg_2": () => jsonResponse({ declined: true }), "/api/v1/register/drafts": () => jsonResponse({ ask: true, drafts }), "/api/v1/register": () => jsonResponse(reg()) });
    render(<MemoryRouter><RegisterDrafts home /></MemoryRouter>);
    expect(await screen.findByText("Move the valve")).toBeTruthy();
    expect(screen.queryByText("Ask first")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Fill in the rest" }));
    fireEvent.change(await screen.findByLabelText("Project"), { target: { value: "Example Creek" } });
    fireEvent.click(screen.getByRole("button", { name: "Add to the register" }));
    expect(await screen.findByText("Ask first")).toBeTruthy();
    expect(body(calls.find((c) => c.url.endsWith("reg_1"))!)).toMatchObject({ kind: "decision", fields: { project: "Example Creek", date: "2026-12-29", description: "Move the valve" } });
    fireEvent.click(screen.getByRole("button", { name: "Not this one" }));
    await waitFor(() => expect(screen.queryByText("For your register")).toBeNull());
    expect(body(calls.find((c) => c.url.endsWith("reg_2"))!)).toEqual({ decline: true });
  });

  it("doesn't ask on Home on days off, but keeps it in the register", async () => {
    mockFetch({ "/api/v1/register/drafts": () => jsonResponse({ ask: false, drafts }) });
    render(<><RegisterDrafts home /><RegisterDrafts /></>);
    expect(await screen.findAllByText("For your register")).toHaveLength(1);
  });
});
