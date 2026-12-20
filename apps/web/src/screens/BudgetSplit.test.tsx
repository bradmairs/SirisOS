import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { SplitCard } from "./BudgetSplit";

afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals(); });

const src = (id: string, name: string, every: string, total: number, income: number) => ({
  id, name, every, income, total, per_pay: every === "fortnightly" ? Math.round(total * 12 / 26) : total, left: income - total,
  percent_of_income: Math.round(total / income * 1000) / 10, share_of_budget: 50, share_of_income: 50,
  sections: { expenses: total * 0.5, savings: total * 0.3, spending: total * 0.2 }, lines: [{ id: "rent", name: "Rent", section: "expenses", monthly: 1500, whole: false, personal: false }] });
const split = (method = "income") => ({
  method, sources: [src("sam", "Sam's Pay", "monthly", 4800, 6000), src("alex", "Alex's Pay", "fortnightly", 3200, 4000)],
  left_out: [{ id: "allow", name: "Car Allowance", income: 1000 }], total: 8000, income: 10000, short: 0,
  personal: { sb: "sam" }, suggested: { sb: "sam" }, lines: [{ id: "rent", name: "Rent", section: "expenses", monthly: 3000 }, { id: "ss", name: "Sam", section: "spending", monthly: 500 }] });

describe("<SplitCard />", () => {
  it("works out the split for the chosen incomes and keeps it", async () => {
    signIn();
    const calls = mockFetch({
      "/api/v1/budget/split/preview": (_u, init) => jsonResponse(split(JSON.parse(String(init?.body)).method)),
      "/api/v1/budget/split": (_u, init) => jsonResponse({ saved: init?.method === "PUT" ? { made_at: "2026-11-27T01:00:00Z", result: split() } : null,
        now: split(), stale: false, changes: [], settings: init?.method === "PUT" ? JSON.parse(String(init.body)) : { sources: [], method: "income", personal: {} } }),
    });
    const user = userEvent.setup();
    render(<SplitCard savedAt={0} />);
    const card = await screen.findByRole("region", { name: "Split between incomes" });
    expect(await within(card).findByText("$1,477")).toBeInTheDocument();  // Alex's part per fortnight
    await user.click(within(card).getByRole("button", { name: "Car Allowance" }));  // leave it out
    await user.click(within(card).getByRole("radio", { name: "Whole lines" }));
    await waitFor(() => {
      const last = calls.filter((c) => c.url.endsWith("/split/preview")).at(-1);
      expect(JSON.parse(String(last?.init.body))).toMatchObject({ sources: ["sam", "alex"], method: "lines" });
    });
    await user.click(within(card).getByRole("button", { name: "Keep this split" }));
    const put = calls.find((c) => c.init.method === "PUT");
    expect(JSON.parse(String(put?.init.body))).toMatchObject({ sources: ["sam", "alex"], method: "lines" });
  });

  it("says what changed in the budget and redoes the split", async () => {
    signIn();
    const calls = mockFetch({
      "/api/v1/budget/split/preview": () => jsonResponse(split()),
      "/api/v1/budget/split": (_u, init) => jsonResponse({ saved: { made_at: "2026-11-20T01:00:00Z", result: split() }, now: split(),
        stale: init?.method !== "PUT", changes: ["Rent up from $3,000 to $3,400 a month"], settings: { sources: ["sam", "alex"], method: "income", personal: {} } }),
    });
    const user = userEvent.setup();
    render(<SplitCard savedAt={0} />);
    const note = await screen.findByText(/The budget changed since this split/);
    expect(note.closest("div")).toHaveTextContent("Rent up from $3,000 to $3,400 a month");
    await user.click(screen.getByRole("button", { name: /Redo the split/ }));
    await waitFor(() => expect(calls.some((c) => c.init.method === "PUT")).toBe(true));
    expect(await screen.findByText(/Kept/)).toBeInTheDocument();
  });

  it("splits by blocks, and a block can be shared or given to someone", async () => {
    signIn();
    const blockSplit = {
      ...split("blocks"),
      sources: [{ ...src("sam", "Sam's Pay", "monthly", 5300, 6000), blocks: [{ key: "expenses", name: "Expenses", monthly: 3300, shared: false, share: 100 },
        { key: "reloc", name: "Relocation", monthly: 300, shared: true, share: 60 }] },
      { ...src("alex", "Alex's Pay", "fortnightly", 3500, 4000), blocks: [{ key: "reloc", name: "Relocation", monthly: 200, shared: true, share: 40 }] }],
      blocks: [{ key: "expenses", name: "Expenses", monthly: 3300, rule: "auto", paid_by: [{ id: "sam", name: "Sam's Pay", monthly: 3300, share: 100 }] },
        { key: "reloc", name: "Relocation", monthly: 500, rule: "shared", paid_by: [{ id: "sam", name: "Sam's Pay", monthly: 300, share: 60 }, { id: "alex", name: "Alex's Pay", monthly: 200, share: 40 }] }],
    };
    const calls = mockFetch({
      "/api/v1/budget/split/preview": () => jsonResponse(blockSplit),
      "/api/v1/budget/split": () => jsonResponse({ saved: null, now: blockSplit, stale: false, changes: [], settings: { sources: [], method: "blocks", personal: {}, blocks: {} } }),
    });
    const user = userEvent.setup();
    render(<SplitCard savedAt={0} />);
    const card = await screen.findByRole("region", { name: "Split between incomes" });
    expect(await within(card).findByRole("list", { name: "Sam's Pay: the blocks" })).toHaveTextContent("Relocation · 60% share$300");
    expect(within(card).queryByText(/Personal lines/)).toBeNull();
    await user.selectOptions(within(card).getByRole("combobox", { name: "Who pays Expenses" }), "alex");
    await waitFor(() => {
      const last = calls.filter((c) => c.url.endsWith("/split/preview")).at(-1);
      expect(JSON.parse(String(last?.init.body)).blocks).toEqual({ expenses: "alex" });
    });
  });

  it("shows the line shared to make it come out even, to the cent (12.54)", async () => {
    signIn();
    const even = {
      ...split("blocks"),
      sources: [{ ...src("sam", "Sam's Pay", "monthly", 4800, 6000), blocks: [{ key: "expenses", name: "Expenses", monthly: 4500, shared: false, share: 100, lines: [] },
        { key: "spending", name: "Spending", monthly: 300, shared: true, share: 14.3, lines: [{ id: "ss", name: "Sam", monthly: 300, of: 500, whole: false }] }] },
      { ...src("alex", "Alex's Pay", "fortnightly", 3200, 4000), per_pay: 1600.5, blocks: [{ key: "spending", name: "Spending", monthly: 1800, shared: true, share: 85.7,
        lines: [{ id: "joint", name: "Joint", monthly: 1600, of: 1600, whole: true }, { id: "ss", name: "Sam", monthly: 200, of: 500, whole: false }] }] }],
      blocks: [{ key: "spending", name: "Spending", monthly: 2100, rule: "auto", paid_by: [{ id: "alex", name: "Alex's Pay", monthly: 1800, share: 85.7 }, { id: "sam", name: "Sam's Pay", monthly: 300, share: 14.3 }] }],
      split_lines: [{ id: "ss", name: "Sam", section: "spending", monthly: 500, paid_by: [{ id: "sam", name: "Sam's Pay", monthly: 300, per_pay: 300 }, { id: "alex", name: "Alex's Pay", monthly: 200, per_pay: 92.31 }] }],
    };
    mockFetch({
      "/api/v1/budget/split/preview": () => jsonResponse(even),
      "/api/v1/budget/split": () => jsonResponse({ saved: null, now: even, stale: false, changes: [], settings: { sources: [], method: "blocks", personal: {}, blocks: {} } }),
    });
    render(<SplitCard savedAt={0} />);
    const card = await screen.findByRole("region", { name: "Split between incomes" });
    expect(await within(card).findByRole("note", { name: "Shared to make it even" }))
      .toHaveTextContent("Sam ($500 a month) is shared so it comes out even: Sam's Pay $300 a month, Alex's Pay $200 a month ($92.31 a fortnight).");
    expect(within(card).getByRole("list", { name: "Alex's Pay: its part of Spending" })).toHaveTextContent("Joint$1,600Sam · shared, of $500$200");
    expect(within(card).getByText("$1,600.50")).toBeInTheDocument();
    expect(within(card).getByText(/Alex's Pay \$1,800, Sam's Pay \$300/)).toBeInTheDocument();
  });

  it("turns Relocation's split between the salaries off and on (12.56)", async () => {
    signIn();
    const salaries = [{ id: "sam", name: "Sam's Pay" }, { id: "alex", name: "Alex's Pay" }];
    const result = (rule: string) => ({ ...split("blocks"), blocks: [{ key: "reloc", name: "Relocation", monthly: 500, rule, salaries,
      paid_by: rule === "shared" ? [{ ...salaries[0], monthly: 300, share: 60 }, { ...salaries[1], monthly: 200, share: 40 }] : [{ ...salaries[0], monthly: 500, share: 100 }] }] });
    const calls = mockFetch({
      "/api/v1/budget/split/preview": (_u, init) => jsonResponse(result(JSON.parse(String(init?.body)).blocks?.reloc ?? "shared")),
      "/api/v1/budget/split": () => jsonResponse({ saved: null, now: result("shared"), stale: false, changes: [], settings: { sources: [], method: "blocks", personal: {}, blocks: {} } }),
    });
    const user = userEvent.setup();
    render(<SplitCard savedAt={0} />);
    const toggle = await screen.findByRole("switch", { name: "Split Relocation between salaries" });
    expect(toggle).toBeChecked();
    expect(screen.getByText("Split Relocation between Sam's Pay and Alex's Pay")).toBeInTheDocument();
    expect(screen.queryByRole("combobox", { name: "Who pays Relocation" })).toBeNull();
    await user.click(toggle);
    await waitFor(() => expect(screen.getByRole("switch", { name: "Split Relocation between salaries" })).not.toBeChecked());
    expect(JSON.parse(String(calls.filter((c) => c.url.endsWith("/split/preview")).at(-1)?.init.body)).blocks).toEqual({ reloc: "auto" });
    expect(screen.getByRole("combobox", { name: "Who pays Relocation" })).toHaveValue("auto");
    await user.click(screen.getByRole("switch", { name: "Split Relocation between salaries" }));
    await waitFor(() => expect(screen.getByRole("switch", { name: "Split Relocation between salaries" })).toBeChecked());
  });
});
