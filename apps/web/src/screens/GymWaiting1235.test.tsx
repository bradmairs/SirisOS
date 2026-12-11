import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { clearResources } from "../api/resource";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { WaitingForSirisAICard } from "./GymCards";
import { setsOf } from "./GymShared";

afterEach(() => { clearResources(); vi.restoreAllMocks(); });

describe("Workouts waiting for SirisAI (12.35)", () => {
  it("shows nothing when SirisAI has everything", () => {
    const { container } = render(<WaitingForSirisAICard waiting={{ count: 0, oldest: null, every_minutes: 5 }} onChange={() => undefined} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("says how many are waiting and sends them now", async () => {
    signIn();
    const calls = mockFetch({ "/api/v1/gym/sirisai/send": () => jsonResponse({ sent: 2, count: 0, oldest: null, every_minutes: 5 }) });
    const onChange = vi.fn();
    render(<WaitingForSirisAICard waiting={{ count: 2, oldest: "2026-12-09", every_minutes: 5 }} onChange={onChange} />);
    expect(screen.getByText(/2 workouts saved here haven't reached SirisAI yet/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Send now" }));
    expect(await screen.findByText("Sent: SirisAI has all your workouts.")).toBeInTheDocument();
    expect(calls.some((c) => c.url.includes("/api/v1/gym/sirisai/send") && c.init?.method === "POST")).toBe(true);
    expect(onChange).toHaveBeenCalled();
  });
});

describe("Counting sets (12.35)", () => {
  it("says 1 set, not 1 sets", () => {
    expect(setsOf(1)).toBe("1 set");
    expect(setsOf(3)).toBe("3 sets");
    expect(setsOf(0)).toBe("0 sets");
  });
});
