import { describe, expect, it } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { BodyCard } from "./GymProgress";
import { PhoneSettingsCard } from "./GymSettings";

describe("12.71: what My SETSTRA and SirisOS both keep", () => {
  it("shows the app's settings and saves a change straight away", async () => {
    signIn();
    let settings: Record<string, unknown> = { unit: "kg", today: ["workout", "week"], rest_mode: "time" };
    const calls = mockFetch({ "/api/v1/gym/setstra/app": (_u: string, init?: RequestInit) => {
      if (init?.method === "PUT") settings = { ...settings, ...JSON.parse(String(init.body)) };
      return jsonResponse({ settings });
    } });
    const user = userEvent.setup();
    render(<PhoneSettingsCard />);
    await user.selectOptions(await screen.findByLabelText("Weights in"), "lb");
    await waitFor(() => expect(screen.getByLabelText("Weights in")).toHaveValue("lb"));
    await user.click(screen.getByRole("button", { name: "Move This week up" }));
    await waitFor(() => expect(settings.today).toEqual(["week", "workout"]));
    expect(calls.length).toBeGreaterThan(2);
  });

  it("isn't there until the app has sent them", async () => {
    signIn();
    const calls = mockFetch({ "/api/v1/gym/setstra/app": () => jsonResponse({ settings: {} }) });
    const { container } = render(<PhoneSettingsCard />);
    await waitFor(() => expect(calls.length).toBe(1));
    expect(container).toBeEmptyDOMElement();
  });

  it("shows a weight and body fat typed in", async () => {
    signIn();
    mockFetch({ "/api/v1/gym/body": () => jsonResponse({ photos: [], measurements: [{ id: "m", date: "2026-12-20", weight: 82.4, body_fat: 17.5 }],
      weight: [{ date: "2026-12-20", kg: 82.4, trend: null, typed: true }] }) });
    render(<BodyCard />);
    expect(await screen.findByText("Body fat: 17.5 %")).toBeInTheDocument();
    expect(screen.getByText(/typed in/)).toBeInTheDocument();
  });
});
