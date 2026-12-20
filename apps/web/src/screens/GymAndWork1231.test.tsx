import { describe, expect, it } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { GymAndWork } from "./HomeTimes";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";

describe("Gym and work zones (12.31)", () => {
  const base = { zones: ["Head Office", "Snap Shepp"], gym: [] as string[], work: ["Head Office"], zone: "Snap Shepp", place: "out", available: true, problem: null,
    person: "person.alex", people: [{ id: "person.alex", name: "Alex" }, { id: "person.brad", name: "Brad" }] };

  it("lists Home Assistant's zones, saves the one picked as the gym and says you're there", async () => {
    signIn();
    let state = base;
    const calls = mockFetch({
      "/api/v1/home/where": (_u, init) => {
        if (init.method === "PUT") { const b = JSON.parse(String(init.body)); state = { ...state, ...b, place: b.gym.includes("Snap Shepp") ? "gym" : "out" }; }
        return jsonResponse(state);
      },
    });
    const user = userEvent.setup();
    render(<GymAndWork />);
    expect(await screen.findByText("Out")).toBeInTheDocument();
    expect(screen.getByLabelText("Head Office is")).toHaveValue("work");
    await user.selectOptions(screen.getByLabelText("Snap Shepp is"), "gym");
    expect(await screen.findByText("At the gym")).toBeInTheDocument();
    expect(JSON.parse(String(calls.find((c) => c.init.method === "PUT")!.init.body))).toEqual({ gym: ["Snap Shepp"], work: ["Head Office"] });
    expect(screen.getByLabelText("Snap Shepp is")).toHaveValue("gym");
    await user.selectOptions(screen.getByLabelText("Which Home Assistant person is you"), "person.brad");  // 12.55
    await waitFor(() => expect(screen.getByLabelText("Which Home Assistant person is you")).toHaveValue("person.brad"));
    expect(JSON.parse(String(calls.filter((c) => c.init.method === "PUT")[1].init.body))).toEqual({ gym: ["Snap Shepp"], work: ["Head Office"], person: "person.brad" });
  });

  it("says what stops it, rather than showing nothing (12.55)", async () => {
    signIn();
    mockFetch({ "/api/v1/home/where": () => jsonResponse({ zones: [], gym: [], work: [], zone: null, place: null, available: false, problem: "SirisAI isn't connected to Home Assistant." }) });
    render(<GymAndWork />);
    expect(await screen.findByRole("status")).toHaveTextContent("isn't connected to Home Assistant");
  });
});
