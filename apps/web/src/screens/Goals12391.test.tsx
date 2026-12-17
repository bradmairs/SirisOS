import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { clearResources } from "../api/resource";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { GoalsCard } from "./Goals";

afterEach(() => { clearResources(); vi.restoreAllMocks(); });

const year = (y: number, later: object[] = [], goals: object[] = []) => () => jsonResponse({ year: y, today: "2026-12-17", through_year: 96, set_them: false,
  goals, categories: [], later });

describe("SirisOS 12.39.1: SETSTRA goals due in a later year", () => {
  it("lists them under this year's goals, and the arrows reach their year", async () => {
    signIn();
    mockFetch({
      "/api/v1/goals?year=2026": year(2026, [{ year: 2027, id: "b", title: "Bench Press 110 kg", by: "2027-06-30" },
        { year: 2028, id: "s", title: "Squat 140 kg × 5", by: "2028-03-01" }]),
      "/api/v1/goals?year=2027": year(2027, [{ year: 2028, id: "s", title: "Squat 140 kg × 5", by: "2028-03-01" }]),
      "/api/v1/goals?year=2028": year(2028),
    });
    const user = userEvent.setup();
    render(<GoalsCard thisYear={2026} />);
    expect(await screen.findByText("Bench Press 110 kg")).toBeInTheDocument();
    expect(screen.getByText(/by 30 Jun.* 2027/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Open the 2027 goals" }));
    expect(await screen.findByRole("region", { name: "2027 goals" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Next year" }));  // 2028 has a SETSTRA goal: reachable now
    expect(await screen.findByRole("region", { name: "2028 goals" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Next year" })).toBeDisabled();
  });
});
