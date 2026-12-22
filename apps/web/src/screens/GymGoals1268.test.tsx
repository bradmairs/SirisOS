import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { Exercise } from "../api/gym";
import { clearResources } from "../api/resource";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { GymSmartCards } from "./GymSmart";

afterEach(() => { clearResources(); vi.restoreAllMocks(); });

const goal = (exercise: string, name: string, target: number, reps?: number) => ({ exercise, name, target, by: "2027-06-30", ...(reps ? { reps } : {}),
  now: null, projected: null, per_week_needed: null, state: "no data", text: `${name}: ${target} kg by 30 Jun.` });
const smart = (goals: unknown[]) => ({ plateaus: { offers: [], finished: [],
  trying: [{ exercise: "bench-press", name: "Bench Press", until: "2027-01-10", change: { text: "5s: 4 to 6 reps a set, heavier" } }] },
  weak_spots: [], goals, running: null, missed: null, soreness: null, sore_prone: {} });
const EXERCISES = [{ id: "bench-press", name: "Bench Press", kind: "weight" }, { id: "deadlift", name: "Deadlift", kind: "weight" }] as unknown as Exercise[];

/** The page saw one goal; My SETSTRA has added a second since. */
function serve() {
  const puts: unknown[] = [];
  let asked = 0;
  mockFetch({
    "/api/v1/gym/lift-goals": (_u, init) => { puts.push(JSON.parse(String(init.body))); return jsonResponse({ goals: [] }); },
    "/api/v1/gym/smart": () => jsonResponse(smart(asked++ === 0 ? [goal("back-squat", "Back Squat", 140, 5)]
      : [goal("back-squat", "Back Squat", 140, 5), goal("barbell-row", "Barbell Row", 90)])),
  });
  return puts;
}

describe("Lift goals shared with My SETSTRA (12.68)", () => {
  it("shows My SETSTRA's goals, and adding one keeps those the app has added since", async () => {
    signIn();
    const puts = serve();
    render(<GymSmartCards exercises={EXERCISES} part="insights" />);
    expect(await screen.findByText("Back Squat: 140 kg by 30 Jun.")).toBeInTheDocument();
    expect(screen.getByText(/Plateau breaker for Bench Press, until/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "+ A lift goal" }));
    await userEvent.selectOptions(screen.getByLabelText("Lift"), "deadlift");
    await userEvent.type(screen.getByLabelText("Goal (kg)"), "180");
    await userEvent.selectOptions(screen.getByLabelText("Measured by"), "5");
    await userEvent.type(screen.getByLabelText("By"), "2027-09-01");
    await userEvent.click(screen.getByRole("button", { name: "Add" }));
    await vi.waitFor(() => expect(puts).toHaveLength(1));
    expect(puts[0]).toEqual([{ exercise: "back-squat", target: 140, by: "2027-06-30", reps: 5 }, { exercise: "barbell-row", target: 90, by: "2027-06-30", reps: null },
      { exercise: "deadlift", target: 180, by: "2027-09-01", reps: 5 }]);
  });

  it("takes only the one removed off the list", async () => {
    signIn();
    const puts = serve();
    render(<GymSmartCards exercises={EXERCISES} part="insights" />);
    await userEvent.click(await screen.findByRole("button", { name: "Remove the Back Squat goal" }));
    await vi.waitFor(() => expect(puts).toEqual([[{ exercise: "barbell-row", target: 90, by: "2027-06-30", reps: null }]]));
  });
});
