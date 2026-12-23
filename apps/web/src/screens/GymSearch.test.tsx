import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { clearResources } from "../api/resource";
import type { Exercise, Gym } from "../api/gym";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { ExercisePicker, ExercisesView } from "./GymExercises";

const EX = (id: string, name: string, primary: string, equipment: string): Exercise => ({ id, name, primary, secondary: [], equipment, kind: "weight", custom: false });
const EXERCISES = [EX("bench-press", "Bench Press", "chest", "barbell"), EX("my-row", "Cable Back Row", "back", "cable"), EX("back-squat", "Back Squat", "quads", "barbell")];

afterEach(() => { clearResources(); vi.restoreAllMocks(); });

describe("SETSTRA NEXT_VERSION: exercise search takes any words in any order", () => {
  it("in the picker for a workout or routine", async () => {
    const user = userEvent.setup(), onPick = vi.fn();
    render(<ExercisePicker exercises={EXERCISES} onPick={onPick} onClose={() => undefined} />);
    await user.type(screen.getByRole("textbox", { name: "Search exercises" }), "row cable");
    expect(screen.queryByRole("button", { name: /Bench Press/ })).toBeNull();
    await user.click(screen.getByRole("button", { name: /Cable Back Row/ }));
    expect(onPick).toHaveBeenCalledWith(EXERCISES[1]);
  });

  it("in the Exercises tab, and says what the muscle picked is hiding", async () => {
    signIn();
    mockFetch({ "/api/v1/gym": () => jsonResponse({}) });
    const user = userEvent.setup();
    render(<ExercisesView g={{ exercises: EXERCISES, settings: { unit: "kg" } } as unknown as Gym} onChange={() => undefined} />);
    const card = within(screen.getByRole("region", { name: "Exercises" }));
    await user.click(card.getByRole("button", { name: "chest" }));
    expect(card.queryByRole("button", { name: /outside/ })).toBeNull();   // no search: the muscle is just a filter
    await user.type(card.getByRole("textbox", { name: "Search exercises" }), "row");
    expect(card.getByRole("status")).toHaveTextContent("Nothing under chest.");
    await user.click(card.getByRole("button", { name: "Show 1 more outside chest" }));
    expect(card.getByRole("button", { name: /Cable Back Row/ })).toBeInTheDocument();
    await user.clear(card.getByRole("textbox", { name: "Search exercises" }));
    await user.type(card.getByRole("textbox", { name: "Search exercises" }), "zzz");
    expect(card.getByRole("status")).toHaveTextContent("No exercises found.");
  });
});
