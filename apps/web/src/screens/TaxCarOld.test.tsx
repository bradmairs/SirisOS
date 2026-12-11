import { afterEach, describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { clearResources } from "../api/resource";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { TaxCarScreen } from "./TaxCar";

// The car logbook as 12.33.0 sent it: none of 12.33.1's or 12.34's fields.
const OLD = {
  fy: 2027, label: "2026-27", total_km: 1000, work_km: 400, private_km: 600, work_pct: 40, trips: 2, spent: 502.4, deduction: 200.96,
  opening_km: 50000, opening_from: "set", opening_set: 50000, latest_km: 51000, work_days: 2, first_trip: "2026-08-04", last_trip: "2026-08-11",
  by_kind: [], expenses: [], trip_list: [], no_amount: [], checks: [], years: [2027],
  defaults: { destination: "Shepparton", purpose: "Work" }, history: [], kinds: [], email_problem: null, from_email_now: 0,
};

afterEach(() => clearResources());

describe("12.34.2: a car logbook saved by an older SirisOS", () => {
  it("still shows, with the missing figures filled in", async () => {
    signIn();
    mockFetch({ "/api/v1/tax/car": () => jsonResponse(OLD) });
    render(<MemoryRouter><TaxCarScreen /></MemoryRouter>);
    expect(await screen.findByLabelText("Work use")).toHaveTextContent("40%");
    expect(screen.getByLabelText("Likely tax back")).toHaveTextContent("$64.31");  // 32% of the deduction
  });
});
