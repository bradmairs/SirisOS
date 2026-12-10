import { describe, expect, it } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { GymAndWork } from "./HomeTimes";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";

describe("Gym and work zones (12.31)", () => {
  it("lists Home Assistant's zones and saves the one picked as the gym", async () => {
    signIn();
    const calls = mockFetch({
      "/api/v1/home/where": (_u, init) => jsonResponse(init.method === "PUT"
        ? JSON.parse(String(init.body))
        : { zones: ["Head Office", "Snap Shepp"], gym: [], work: ["Head Office"], zone: "Snap Shepp", place: "out", available: true }),
    });
    const user = userEvent.setup();
    render(<GymAndWork />);
    expect(await screen.findByText(/You're in Snap Shepp now/)).toBeInTheDocument();
    expect(screen.getByLabelText("Head Office is")).toHaveValue("work");
    await user.selectOptions(screen.getByLabelText("Snap Shepp is"), "gym");
    await waitFor(() => expect(calls.some((c) => c.init.method === "PUT")).toBe(true));
    expect(JSON.parse(String(calls.find((c) => c.init.method === "PUT")!.init.body))).toEqual({ gym: ["Snap Shepp"], work: ["Head Office"] });
    expect(screen.getByLabelText("Snap Shepp is")).toHaveValue("gym");
  });

  it("shows nothing without zones (an older SirisAI)", async () => {
    signIn();
    mockFetch({ "/api/v1/home/where": () => jsonResponse({ zones: [], gym: [], work: [], zone: null, place: null, available: false }) });
    const { container } = render(<GymAndWork />);
    await new Promise((r) => setTimeout(r, 20));
    expect(container).toBeEmptyDOMElement();
  });
});
