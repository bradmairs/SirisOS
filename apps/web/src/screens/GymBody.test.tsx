import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { BodyCard } from "./GymProgress";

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
    expect(screen.getByText("Forearm: 32 cm")).toBeInTheDocument();
    expect(screen.getByText("Goal: waist 80 cm")).toBeInTheDocument();
    await userEvent.setup().click(screen.getByRole("button", { name: /Measure/ }));
    expect(screen.getByLabelText("Left thigh (cm)")).toBeInTheDocument();
    expect(screen.getByLabelText("Left forearm (cm)")).toBeInTheDocument();
    expect(screen.queryByLabelText("Forearm (cm)")).toBeNull();
    expect(screen.queryByLabelText("Arm (cm)")).toBeNull();
  });
});
