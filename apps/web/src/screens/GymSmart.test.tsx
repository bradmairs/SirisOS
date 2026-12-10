import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { clearResources } from "../api/resource";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { GymSmartCards } from "./GymSmart";
import { allWorkingDone, newRepRecord } from "./GymWorkout";
import { LinksStrip, byUse } from "../components/LinksStrip";
import { LearnedInterests } from "./Brief";

afterEach(() => { clearResources(); vi.restoreAllMocks(); });
const body = (init: RequestInit) => JSON.parse(String(init.body));

const SMART = {
  plateaus: { offers: [{ exercise: "bench-press", name: "Bench Press", best: 102, recent: 101, change: { kind: "reps", text: "5s: 4 to 6 reps a set, heavier" },
    text: "Bench Press hasn't moved in 3 workouts (best estimated 1RM 101 against 102 before). For 3 weeks: 5s: 4 to 6 reps a set, heavier." }], trying: [], finished: [] },
  weak_spots: [{ id: "push-pull", text: "Pushing outweighs pulling: 84 sets to 12 in eight weeks.", fix: "Barbell Row", why: "" }],
  goals: [], running: null,
  missed: { date: "2026-12-03", day_index: 0, name: "Push", text: "Push on Thursday didn't happen.", impact: "Skipping it means this week misses 9 sets of chest." },
  soreness: { date: "2026-12-03", session: "s1", muscles: ["chest", "triceps"] }, sore_prone: {},
};

describe("SirisGym 12.15", () => {
  it("celebrates a new best at a rep count, and knows when an exercise's working sets are done", () => {
    expect(newRepRecord({ "5": 85, "8": 80 }, 82.5, 8)).toEqual({ reps: 8 });
    expect(newRepRecord({ "5": 85, "8": 80 }, 80, 8)).toBeNull();
    expect(newRepRecord({ "5": 85 }, 90, 3)).toBeNull();   // no record at 3 yet: nothing to beat
    expect(allWorkingDone([{ done: false, type: "warmup" }, { done: true, type: "normal" }])).toBe(true);
    expect(allWorkingDone([{ done: true, type: "normal" }, { done: false, type: "normal" }])).toBe(false);
  });

  it("offers a missed workout, soreness, a plateau change and weak spots", async () => {
    signIn();
    const posts: { url: string; body: unknown }[] = [];
    mockFetch({
      "/api/v1/gym/missed": (u, init) => { posts.push({ url: u, body: body(init) }); return jsonResponse({ text: "Push is today's workout." }); },
      "/api/v1/gym/soreness": (u, init) => { posts.push({ url: u, body: body(init) }); return jsonResponse({ prone: {} }); },
      "/api/v1/gym/plateaus/": (u, init) => { posts.push({ url: u, body: body(init) }); return jsonResponse({}); },
      "/api/v1/gym/smart": () => jsonResponse(SMART),
    });
    render(<GymSmartCards exercises={[]} />);
    await userEvent.click(await screen.findByRole("button", { name: "Do it today" }));
    expect(await screen.findByText("Push is today's workout.")).toBeInTheDocument();
    const sore = screen.getByRole("region", { name: "How sore are you today?" });
    await userEvent.click(within(within(sore).getByRole("group", { name: "chest soreness" })).getByRole("button", { name: "Very" }));
    await userEvent.click(within(sore).getByRole("button", { name: "Save" }));
    await userEvent.click(screen.getByRole("button", { name: "Try it" }));
    expect(posts.map((p) => p.body)).toEqual([{ action: "today" }, { levels: { chest: "very" } }, { decline: false }]);
    expect(screen.getByText(/Add Barbell Row to close the gap/)).toBeInTheDocument();
  });

  it("puts your links at the top of Home on a desktop", async () => {
    signIn();
    mockFetch({
      "/api/v1/links/status": () => jsonResponse({ a: { up: true, status: 200, ms: 20 }, b: { up: false, status: null, ms: null } }),
      "/api/v1/links": () => jsonResponse({ groups: [{ id: "g", name: "Media", links: [{ id: "a", name: "Plex", url: "https://plex.local" }, { id: "b", name: "Sonarr", url: "https://sonarr.local" }] }] }),
    });
    render(<MemoryRouter><LinksStrip /></MemoryRouter>);
    expect(await screen.findByRole("link", { name: /Plex/ })).toHaveAttribute("href", "https://plex.local");
    expect(await screen.findByLabelText("down")).toBeInTheDocument();
  });

  it("puts the links you open most first (12.28)", () => {
    const l = [{ id: "a" }, { id: "b" }, { id: "c" }];
    expect(byUse(l, { c: 5, b: 2 }).map((x) => x.id)).toEqual(["c", "b", "a"]);
    expect(byUse(l, {}).map((x) => x.id)).toEqual(["a", "b", "c"]);
  });

  it("shows what the brief has learned, and forgets one", async () => {
    signIn();
    mockFetch({
      "/api/v1/brief/news/forget": () => jsonResponse({ opened: 6, interests: ["proxmox"] }),
      "/api/v1/brief/news/learned": () => jsonResponse({ opened: 6, interests: ["marvel rivals", "proxmox"] }),
    });
    render(<LearnedInterests />);
    expect(await screen.findByText(/Learned from the 6 stories you've opened/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Forget marvel rivals" }));
    expect(await screen.findByRole("button", { name: "Forget proxmox" })).toBeInTheDocument();
    expect(screen.queryByText("marvel rivals")).not.toBeInTheDocument();
  });
});
