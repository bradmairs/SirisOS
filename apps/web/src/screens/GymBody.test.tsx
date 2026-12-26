import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { BodyCard, bySide } from "./GymProgress";

describe("12.77.0: My SETSTRA's Body tab, in SirisOS too", () => {
  it("shows left and right, each at its latest, and body goals", async () => {
    signIn();
    mockFetch({ "/api/v1/gym/body": () => jsonResponse({ photos: [], weight: [], goals: { waist: { target: 80, set: "2026-12-01" }, left_arm: { target: 40, set: "2026-12-01" } },
      measurements: [{ id: "a", date: "2026-12-01", arm: 37, left_arm: 37, right_arm: 37.846, waist: 86, shoulders: 124, forearm: 32 }, { id: "b", date: "2026-12-10", left_arm: 37.5 }, { id: "c", date: "2026-12-20", weight: 82 }] }) });
    render(<BodyCard />);
    expect(await screen.findByText("Left arm: 37.5 cm")).toBeInTheDocument();
    expect(screen.getByText("Right arm: 37.8 cm")).toBeInTheDocument();
    expect(screen.getByText("Waist: 86 cm")).toBeInTheDocument();   // the last day had only a weight
    expect(screen.getByText("Arm: 37 cm")).toBeInTheDocument();
    expect(screen.getByText("Shoulders: 124 cm")).toBeInTheDocument();
    expect(screen.getByText("Left forearm: 32 cm")).toBeInTheDocument();   // one figure for both goes in each
    expect(screen.getByText("Right forearm: 32 cm")).toBeInTheDocument();
    expect(screen.queryByText("Forearm: 32 cm")).toBeNull();
    expect(screen.getByText("Goal: waist 80 cm")).toBeInTheDocument();
    await userEvent.setup().click(screen.getByRole("button", { name: /Measure/ }));
    expect(screen.getByLabelText("Left thigh (cm)")).toBeInTheDocument();
    expect(screen.getByLabelText("Left forearm (cm)")).toBeInTheDocument();
    expect(screen.queryByLabelText("Forearm (cm)")).toBeNull();
    expect(screen.queryByLabelText("Arm (cm)")).toBeNull();
  });

  it("puts one figure in left and right, and keeps a side measured itself", () => {
    const day = { date: "2026-12-01", arm: 36, left_arm: 37.5, thigh: 60, calf: 42, left_calf: 41, right_calf: 41.5 };
    expect(bySide(day)).toEqual({ ...day, arm: null, right_arm: 36, thigh: null, left_thigh: 60, right_thigh: 60 });
    expect(day.arm).toBe(36);
  });
});
