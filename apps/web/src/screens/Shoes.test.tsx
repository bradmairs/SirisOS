import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { clearResources } from "../api/resource";
import type { Shoe, Shoes } from "../api/shoes";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { ShoesScreen } from "./Shoes";

const pair = (more: Partial<Shoe>): Shoe => ({ id: "a", name: "Pegasus", worn_for: ["run"], start_km: 0, limit_km: 700, since: "2026-06-01", retired_on: null, km: 610, share: 0.871, left_km: 90, workouts: 80, last_on: "2026-12-24", state: "nearly", ...more });
const page = (shoes: Shoe[]): Shoes => ({ shoes, worn_km: { run: 700, walk: 800, hike: 1000 }, recent: [{ key: "k1", date: "2026-12-24", name: "Outdoor Run", kind: "run", km: 8.2, shoe: "a" }] });
const body = (c: { init: RequestInit }) => JSON.parse(String(c.init.body));

describe("Shoes", () => {
  beforeEach(signIn);
  afterEach(() => { clearResources(); localStorage.clear(); });

  it("shows how far each pair has gone and lets a run move to another", async () => {
    const calls = mockFetch({ "/api/v1/shoes/worn": () => jsonResponse(page([pair({})])), "/api/v1/shoes": () => jsonResponse(page([pair({}), pair({ id: "b", name: "Boots", worn_for: ["hike"], km: 40, limit_km: 1000, share: 0.04, left_km: 960, state: "ok" })])) });
    render(<MemoryRouter><ShoesScreen /></MemoryRouter>);
    expect(await screen.findByText("Running · 610 km of 700 km · 90 km left")).toBeTruthy();
    expect(screen.getByRole("img", { name: "87% worn" })).toBeTruthy();
    fireEvent.change(screen.getByLabelText(/Shoes for Outdoor Run/), { target: { value: "b" } });
    await waitFor(() => expect(calls.some((c) => c.url === "/api/v1/shoes/worn" && body(c).shoe === "b" && body(c).key === "k1")).toBe(true));
  });

  it("adds a pair, with a distance that suits what it's for until you choose one", async () => {
    const calls = mockFetch({ "/api/v1/shoes": () => jsonResponse(page([])) });
    render(<MemoryRouter><ShoesScreen /></MemoryRouter>);
    expect(await screen.findByText("No shoes yet")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Add a pair" }));
    const sheet = within(screen.getByRole("dialog"));
    fireEvent.change(sheet.getByLabelText("Name"), { target: { value: "Boots" } });
    fireEvent.click(sheet.getByLabelText("Hiking"));
    fireEvent.click(sheet.getByLabelText("Running"));
    expect((sheet.getByLabelText("Worn out at (km)") as HTMLInputElement).value).toBe("1000");
    fireEvent.click(sheet.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(body(calls.find((c) => c.init.method === "POST")!)).toMatchObject({ name: "Boots", worn_for: ["hike"], limit_km: 1000, start_km: 0 });
  });
});
