import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { clearResources } from "../api/resource";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { ReadLaterCard, SaveForLater } from "../components/ReadLater";
import { ReturnsCard } from "../components/ReturnsCard";
import { BreachCard } from "../components/BreachCard";
import { SiteVisitScreen } from "./SiteVisit";
import { GiftsScreen } from "./Gifts";

vi.mock("leaflet", () => {
  const chain = () => ({ addTo: () => chain(), bindPopup: () => chain(), remove: () => undefined, extend: () => undefined });
  const L = {
    map: () => ({ fitBounds: () => undefined, setView: () => undefined, remove: () => undefined }),
    tileLayer: () => chain(), layerGroup: () => chain(), circleMarker: () => chain(), latLng: (a: number, b: number) => [a, b],
    latLngBounds: () => ({ extend: () => undefined, isValid: () => true, pad: () => ({}) }),
  };
  return { default: L };
});
vi.mock("leaflet/dist/leaflet.css", () => ({}));

afterEach(() => { clearResources(); vi.restoreAllMocks(); vi.unstubAllGlobals(); localStorage.clear(); });

const body = (init: RequestInit) => JSON.parse(String(init.body));

describe("SirisOS 12.18", () => {
  it("saves a brief story for later and reads the saved ones aloud", async () => {
    signIn();
    let items: unknown[] = [];
    const calls = mockFetch({
      "/api/v1/read-later": (_u, init) => {
        if (init.method === "POST") {
          items = [{ id: "a1b2c3d4e5f6", url: "https://abc.net.au/1", title: "Bridge approved", source: "ABC", topic: "Local", added: "2026-12-05T00:00:00+00:00",
            summary: "The council approved the bridge.\nIt took two years.\nWork starts in March.", clears_in_days: 14 }];
          return jsonResponse(items[0]);
        }
        return jsonResponse({ items, unread: items.length });
      },
    });
    const spoken: string[] = [];
    vi.stubGlobal("speechSynthesis", { speak: (u: { text: string }) => spoken.push(u.text), cancel: () => undefined });
    vi.stubGlobal("SpeechSynthesisUtterance", class { text: string; onend?: () => void; constructor(t: string) { this.text = t; } });
    render(<MemoryRouter><SaveForLater story={{ url: "https://abc.net.au/1", title: "Bridge approved", source: "ABC", topic: "Local" }} /><ReadLaterCard /></MemoryRouter>);
    await userEvent.click(await screen.findByRole("button", { name: "Read later: Bridge approved" }));
    expect(body(calls.find((c) => c.init.method === "POST")!.init)).toMatchObject({ url: "https://abc.net.au/1", title: "Bridge approved" });
    expect(await screen.findByText("Work starts in March.")).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "Saved for later: Bridge approved" })).toHaveAttribute("aria-pressed", "true");
    await userEvent.click(screen.getByRole("button", { name: /Read aloud/ }));
    expect(spoken[0]).toBe("Read later: 1 story.");
    expect(spoken[1]).toContain("Bridge approved, from ABC. The council approved the bridge.");
  });

  it("shows return windows and keeps one", async () => {
    signIn();
    const calls = mockFetch({
      "/api/v1/returns/1": () => jsonResponse({ state: "keeping" }),
      "/api/v1/returns": () => jsonResponse({ windows: [{ id: "1", shop: "JB Hi-Fi", title: "Sony headphones", bought: "2026-11-23", by: "2026-12-07",
        days_left: 2, from: "usual", state: null, amount: 349, open: true }] }),
    });
    render(<MemoryRouter><ReturnsCard /></MemoryRouter>);
    expect(await screen.findByText("2 days left")).toBeInTheDocument();
    expect(screen.getByText(/Sony headphones \(\$349.00\)/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Keeping it" }));
    await waitFor(() => expect(calls.some((c) => c.url.endsWith("/api/v1/returns/1") && body(c.init).state === "keeping")).toBe(true));
  });

  it("runs a site visit: start from the calendar, a note, then the drafted note saved", async () => {
    signIn();
    const visit = { id: "aaaaaaaaaaaa", project: "Tatura Pump Station", started: "2026-12-05T00:00:00+00:00", where: "Tatura", lat: null, lon: null,
      notes: [] as { id: string; at: string; text: string }[], photos: [], memos: [] } as Record<string, unknown>;
    let active: Record<string, unknown> | null = null;
    const calls = mockFetch({
      "/api/v1/site-visit/start": () => { active = visit; return jsonResponse(visit); },
      "/api/v1/site-visit/note": (_u, init) => { (visit.notes as unknown[]).push({ id: "n1", at: "2026-12-05T00:10:00+00:00", text: body(init).text }); return jsonResponse(visit); },
      "/api/v1/site-visit/finish": () => { visit.draft = { note: "Summary: pump 2 noisy.", actions: ["Order 150 mm pipe"] }; return jsonResponse(visit); },
      "/api/v1/site-visit/save": () => { active = null; return jsonResponse({ text: "Filed in Siris; 1 task added.", tasks: 1, filed: "x" }); },
      "/api/v1/site-visit": () => jsonResponse({ active, recent: [], suggest: active ? null : { project: "Site visit - Tatura", where: "Tatura", event: "x" } }),
      "/api/v1/projects": () => jsonResponse({ projects: [], available: true }),
    });
    vi.stubGlobal("alert", vi.fn());
    render(<MemoryRouter><SiteVisitScreen /></MemoryRouter>);
    await userEvent.click(await screen.findByRole("button", { name: "Start it" }));
    expect(body(calls.find((c) => c.url.endsWith("/start"))!.init)).toMatchObject({ project: "Site visit - Tatura", where: "Tatura" });
    await userEvent.type(await screen.findByLabelText("Site note"), "Pump 2 bearing noisy");
    await userEvent.click(screen.getByRole("button", { name: "Add note" }));
    expect(await screen.findByText("Pump 2 bearing noisy")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Leaving: draft the note" }));
    expect(await screen.findByDisplayValue("Summary: pump 2 noisy.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Save to Siris and add the tasks" }));
    await waitFor(() => expect(calls.some((c) => c.url.endsWith("/save"))).toBe(true));
    expect(body(calls.find((c) => c.url.endsWith("/save"))!.init)).toEqual({ note: "Summary: pump 2 noisy.", actions: ["Order 150 mm pipe"], due: null });
  });

  it("keeps gift ideas on a person and shows the birthday", async () => {
    signIn();
    let people = [{ name: "Sam", birthday: "12-19", next_birthday: "2026-12-19", days: 14, ideas: [{ id: "i1", text: "Lego Technic", added: "x", source: "chat", given: null }] }];
    const calls = mockFetch({
      "/api/v1/gifts/ideas": (_u, init) => { people = [{ ...people[0], ideas: [...people[0].ideas, { id: "i2", text: body(init).idea, added: "x", source: "by hand", given: null }] }]; return jsonResponse({ people }); },
      "/api/v1/gifts": () => jsonResponse({ people }),
    });
    render(<MemoryRouter><GiftsScreen /></MemoryRouter>);
    expect(await screen.findByText("Birthday 19 Dec, in 14 days", { exact: false })).toBeInTheDocument();
    expect(screen.getByText("Lego Technic")).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("An idea for Sam"), "Mario Kart World");
    await userEvent.click(screen.getAllByRole("button", { name: "Add" })[0]);
    expect(await screen.findByText("Mario Kart World")).toBeInTheDocument();
    expect(body(calls.find((c) => c.url.endsWith("/gifts/ideas"))!.init)).toEqual({ person: "Sam", idea: "Mario Kart World" });
  });

  it("finds when you last went somewhere", async () => {
    signIn();
    mockFetch({
      "/api/v1/places/last": () => jsonResponse({ found: { day: "2026-11-28", what: "Sushi Train", how: "1 time on the card, $24.50", kind: "spend" } }),
      "/api/v1/places": () => jsonResponse({ places: [{ id: "p1", name: "Saint Bob's Cafe", kind: null, lat: -36.38, lon: 145.4, visits: 3, last: "2026-12-05", first: "2026-11-01", named_by: "you" }],
        spends: [{ name: "Sushi Train", count: 1, spent: 24.5, last: "2026-11-28", first: "2026-11-28" }], trips: [], osm: false, tracking: true }),
    });
    const { PlacesScreen } = await import("./Places");
    render(<MemoryRouter><PlacesScreen /></MemoryRouter>);
    expect(await screen.findByText("Saint Bob's Cafe")).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("When did I last go to"), "sushi train");
    await userEvent.click(screen.getByRole("button", { name: "Find" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Sushi Train (1 time on the card, $24.50)");
  });

  it("watches an address for breaches and says what to change", async () => {
    signIn();
    let emails: unknown[] = [];
    const calls = mockFetch({
      "/api/v1/breach-watch/emails": (_u, init) => {
        emails = [{ email: body(init).email, from_settings: false, error: null, checked: true, breaches: [{ name: "Canva", domain: "canva.com", date: "2019-05-24",
          leaked: ["Email addresses", "Passwords"], records: null, advice: ["Change your password there, and anywhere you used the same one."], seen: "x" }] }];
        return jsonResponse({ emails, checked: null, service: "XposedOrNot" });
      },
      "/api/v1/breach-watch/check": () => jsonResponse({ emails, checked: "x", service: "XposedOrNot", new: 0 }),
      "/api/v1/breach-watch": () => jsonResponse({ emails, checked: null, service: "XposedOrNot" }),
    });
    render(<MemoryRouter><BreachCard /></MemoryRouter>);
    await userEvent.type(await screen.findByLabelText("An email address to watch"), "me@example.com");
    await userEvent.click(screen.getByRole("button", { name: "Watch" }));
    expect(await screen.findByText("Leaked: email addresses, passwords")).toBeInTheDocument();
    expect(screen.getByText("Change your password there, and anywhere you used the same one.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Check now" }));
    expect(await screen.findByText("Checked: nothing new.")).toBeInTheDocument();
    expect(calls.some((c) => c.url.endsWith("/check"))).toBe(true);
  });
});
