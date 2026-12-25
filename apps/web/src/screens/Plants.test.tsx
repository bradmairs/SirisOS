import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { cycleText, dueText, type Plant, type Plants } from "../api/plants";
import { clearResources } from "../api/resource";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { PlantsHomeCard, PlantsScreen } from "./Plants";

vi.mock("../lib/photoPrep", () => ({ shrinkTo: vi.fn(async () => new Blob(["small"], { type: "image/jpeg" })) }));

const year = (summer: number, winter: number) => ({ summer, autumn: summer + 1, winter, spring: summer + 1 });
const plant = (more: Partial<Plant>): Plant => ({ id: "p1", name: "Monstera", species: "", place: "inside", thirst: "medium", every_days: null, rain: true, light: "", notes: "",
  last_watered: "2026-12-17", photo: null, snoozed_until: null, every: 7, recommended: 7, due_on: "2026-12-24", days: 0, state: "due", why: "", ...more });
const page = (plants: Plant[]): Plants => ({ today: "2026-12-24", season: "summer", plants, due: plants.filter((p) => p.state === "due").map((p) => p.id), settings: { on: true, at: "08:00" },
  cycles: { dry: { inside: year(14, 30), outside: year(10, 28) }, low: { inside: year(12, 24), outside: year(5, 14) }, medium: { inside: year(7, 12), outside: year(3, 9) }, high: { inside: year(4, 7), outside: year(1, 4) } } });
const SCAN = { name: "Peace lily", species: "Spathiphyllum", sure: "medium", others: ["Snake plant"], thirst: "high", light: "Medium", tip: "It droops when dry." };
const body = (c: { init: RequestInit }) => JSON.parse(String(c.init.body));
const photo = () => new File(["x"], "IMG_1.jpg", { type: "image/jpeg" });
const show = (node: React.ReactNode) => render(<MemoryRouter>{node}</MemoryRouter>);

describe("Plants", () => {
  beforeEach(() => { signIn(); URL.createObjectURL = vi.fn(() => "blob:plant"); URL.revokeObjectURL = vi.fn(); });
  afterEach(() => { clearResources(); localStorage.clear(); });

  it("scans a plant, asks inside or outside, recommends a cycle and saves it with its photo", async () => {
    const calls = mockFetch({
      "/api/v1/plants/scan": () => jsonResponse(SCAN),
      "/api/v1/plants/new1/photo": () => jsonResponse(page([plant({ id: "new1", name: "Peace lily" })])),
      "/api/v1/plants": (_u, init) => jsonResponse(init.method === "POST" ? { ...page([plant({ id: "new1", name: "Peace lily" })]), added: "new1" } : page([])),
    });
    show(<PlantsScreen />);
    expect(await screen.findByText("No plants yet")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Add a plant" }));
    expect(screen.getByLabelText("Photograph the plant").getAttribute("capture")).toBe("environment");
    fireEvent.change(screen.getByLabelText("Photograph the plant"), { target: { files: [photo()] } });
    expect(await screen.findByText(/fairly sure/)).toBeTruthy();
    expect((screen.getByLabelText("Name") as HTMLInputElement).value).toBe("Peace lily");
    expect((screen.getByLabelText("How thirsty is it?") as HTMLSelectElement).value).toBe("high");
    expect((screen.getByRole("button", { name: "Save" }) as HTMLButtonElement).disabled).toBe(true);  // not until inside or outside is said
    fireEvent.click(screen.getByRole("radio", { name: "Outside" }));
    expect(screen.getByText("Water every day in summer, every 4 in winter.")).toBeTruthy();
    expect(screen.getByLabelText("Rain reaches it")).toBeTruthy();
    fireEvent.click(screen.getByRole("radio", { name: "Inside" }));
    expect(screen.getByText("Water every 4 days in summer, every 7 in winter.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    const added = calls.find((c) => c.url === "/api/v1/plants" && c.init.method === "POST")!;
    expect(body(added)).toMatchObject({ name: "Peace lily", species: "Spathiphyllum", place: "inside", thirst: "high", every_days: null, notes: "It droops when dry." });
    expect(calls.some((c) => c.url === "/api/v1/plants/new1/photo")).toBe(true);
    expect(await screen.findByText("Water today")).toBeTruthy();
  });

  it("another guess can be picked instead", async () => {
    mockFetch({ "/api/v1/plants/scan": () => jsonResponse(SCAN), "/api/v1/plants/lookup": () => jsonResponse({ found: { thirst: "low", light: "Low" } }), "/api/v1/plants": () => jsonResponse(page([])) });
    show(<PlantsScreen />);
    await screen.findByText("No plants yet");
    fireEvent.click(screen.getByRole("button", { name: "Add a plant" }));
    fireEvent.change(screen.getByLabelText("Choose a photo of the plant"), { target: { files: [photo()] } });
    fireEvent.click(await screen.findByRole("button", { name: "Snake plant" }));
    await waitFor(() => expect((screen.getByLabelText("How thirsty is it?") as HTMLSelectElement).value).toBe("low"));
    expect((screen.getByLabelText("Name") as HTMLInputElement).value).toBe("Snake plant");
    expect((screen.getByLabelText("Notes") as HTMLTextAreaElement).value).toBe("");
  });

  it("a scan that fails says why, and the plant can still be filled in", async () => {
    mockFetch({ "/api/v1/plants/scan": () => jsonResponse({ detail: "SirisAI couldn't be reached to look at the photo. Fill it in below." }, 502), "/api/v1/plants": () => jsonResponse(page([])) });
    show(<PlantsScreen />);
    await screen.findByText("No plants yet");
    fireEvent.click(screen.getByRole("button", { name: "Add a plant" }));
    fireEvent.change(screen.getByLabelText("Photograph the plant"), { target: { files: [photo()] } });
    expect((await screen.findByRole("alert")).textContent).toMatch(/Fill it in below/);
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Fern" } });
    fireEvent.click(screen.getByRole("radio", { name: "Inside" }));
    expect((screen.getByRole("button", { name: "Save" }) as HTMLButtonElement).disabled).toBe(false);
  });

  it("a photo that didn't save doesn't add the plant twice", async () => {
    let tries = 0;
    const calls = mockFetch({
      "/api/v1/plants/scan": () => jsonResponse(SCAN),
      "/api/v1/plants/new1/photo": () => (++tries === 1 ? jsonResponse({ detail: "No room" }, 500) : jsonResponse(page([plant({ id: "new1" })]))),
      "/api/v1/plants": (_u, init) => jsonResponse(init.method === "POST" ? { ...page([]), added: "new1" } : page([])),
    });
    show(<PlantsScreen />);
    await screen.findByText("No plants yet");
    fireEvent.click(screen.getByRole("button", { name: "Add a plant" }));
    fireEvent.change(screen.getByLabelText("Photograph the plant"), { target: { files: [photo()] } });
    await screen.findByText(/fairly sure/);
    fireEvent.click(screen.getByRole("radio", { name: "Inside" }));
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("No room")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(calls.filter((c) => c.url === "/api/v1/plants" && c.init.method === "POST")).toHaveLength(1);
  });

  it("Home shows only what needs water today, and Watered clears it", async () => {
    const two = [plant({}), plant({ id: "p2", name: "Rose", place: "outside", state: "rain", why: "Rain's coming (9 mm in the next two days)." })];
    const calls = mockFetch({ "/api/v1/plants/watered": () => jsonResponse(page([plant({ state: "ok", days: 7 })])), "/api/v1/plants": () => jsonResponse(page(two)) });
    const { container } = show(<PlantsHomeCard />);
    const card = await screen.findByLabelText("Water the plants");
    expect(within(card).getByText("Inside · every 7 days · water today")).toBeTruthy();
    expect(within(card).queryByText("Rose")).toBeNull();
    fireEvent.click(within(card).getByRole("button", { name: "Watered Monstera" }));
    await waitFor(() => expect(container.textContent).toBe(""));
    expect(body(calls.find((c) => c.url.endsWith("/watered"))!)).toEqual({ ids: ["p1"] });
  });

  it("your own number of days replaces the recommendation", async () => {
    const calls = mockFetch({ "/api/v1/plants/p1": () => jsonResponse(page([])), "/api/v1/plants": () => jsonResponse(page([plant({})])) });
    show(<PlantsScreen />);
    fireEvent.click(await screen.findByRole("button", { name: "Edit Monstera" }));
    fireEvent.click(screen.getByLabelText("Use my own number of days"));
    fireEvent.change(screen.getByLabelText("Days between waterings"), { target: { value: "10" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(calls.some((c) => c.init.method === "PATCH" && body(c).every_days === 10)).toBe(true));
  });

  it("removing asks once more first", async () => {
    const calls = mockFetch({ "/api/v1/plants/p1": () => jsonResponse(page([])), "/api/v1/plants": () => jsonResponse(page([plant({})])) });
    show(<PlantsScreen />);
    fireEvent.click(await screen.findByRole("button", { name: "Edit Monstera" }));
    fireEvent.click(screen.getByRole("button", { name: "Remove" }));
    expect(calls.some((c) => c.init.method === "DELETE")).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Tap again to remove" }));
    expect(await screen.findByText("No plants yet")).toBeTruthy();
  });

  it("says when in plain words", () => {
    expect([-3, -1, 0, 1, 5].map((days) => dueText({ days, state: "ok" }))).toEqual(["due 3 days ago", "due yesterday", "water today", "tomorrow", "in 5 days"]);
    expect(dueText({ days: 0, state: "rain" })).toBe("waiting for rain");
    expect(cycleText(year(4, 7), "winter")).toBe("Water every 7 days in winter, every 4 in summer.");
  });

  const CHECK = { on: "2026-12-24", looks: "unwell" as const, seen: "Yellow lower leaves.", water: "less" as const, every_days: 10, again_on: "2027-01-07",
    problems: [{ what: "Too much water", why: "The soil is wet", do: "Let it dry out first.", sure: "medium" }] };

  it("checks an unwell plant from a photo and changes its watering when you say so", async () => {
    let now = plant({ days: 3, state: "ok" });
    const calls = mockFetch({
      "/api/v1/plants/p1/check-up": () => { now = { ...now, check: CHECK }; return jsonResponse(page([now])); },
      "/api/v1/plants/p1": () => { now = { ...now, every: 10, every_days: 10, check: { ...CHECK, every_days: null } }; return jsonResponse(page([now])); },
      "/api/v1/plants": () => jsonResponse(page([now])),
    });
    show(<PlantsScreen />);
    fireEvent.click(await screen.findByRole("button", { name: "Edit Monstera" }));
    fireEvent.change(screen.getByLabelText("Photograph it for a check-up"), { target: { files: [photo()] } });
    expect(await screen.findByText("Looks unwell")).toBeTruthy();
    expect(screen.getByText("Let it dry out first.")).toBeTruthy();
    expect(screen.getByText(/Water it less: every 10 days, not every 7 days\?/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Change it" }));
    await waitFor(() => expect((screen.getByLabelText("Days between waterings") as HTMLInputElement).value).toBe("10"));  // so Save doesn't put 7 back
    expect(body(calls.find((c) => c.init.method === "PATCH")!)).toEqual({ every_days: 10, check: "taken" });
    expect(screen.queryByRole("button", { name: "Change it" })).toBeNull();
  });

  it("keeps every photo, and compares one with the first", async () => {
    const photos = [{ id: "aaaaaaaaaaaa", on: "2026-06-01" }, { id: "bbbbbbbbbbbb", on: "2026-12-24" }];
    const calls = mockFetch({ "/api/v1/plants/photos/": () => new Response(new Blob(["x"])), "/api/v1/plants/p1/photos/": () => jsonResponse(page([plant({})])), "/api/v1/plants": () => jsonResponse(page([plant({ days: 3, state: "ok", photo: "bbbbbbbbbbbb", photos })])) });
    show(<PlantsScreen />);
    fireEvent.click(await screen.findByRole("button", { name: "Edit Monstera" }));
    fireEvent.click(screen.getByRole("button", { name: /Photo from .*Dec/ }));
    const both = within(await screen.findByRole("dialog", { name: /Monstera, / }));
    expect((await both.findAllByRole("img")).length).toBe(2);
    fireEvent.click(both.getByRole("button", { name: "Remove this photo" }));
    await waitFor(() => expect(calls.some((c) => c.init.method === "DELETE" && c.url.endsWith("/p1/photos/bbbbbbbbbbbb"))).toBe(true));
  });
});
