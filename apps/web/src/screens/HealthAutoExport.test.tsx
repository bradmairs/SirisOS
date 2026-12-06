import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";
import { clearResources } from "../api/resource";
import { HealthSyncCard } from "./HealthSync";

// 12.24 hides Health Auto Export's setup but keeps it: turned back on, the key still works.
vi.mock("../features", () => ({ SHOW_HEALTH_AUTO_EXPORT: true, HEALTH_SENDER: "Health Auto Export" }));

describe("Health Auto Export, kept for later (12.24)", () => {
  it("makes a key when it's switched back on", async () => {
    const user = userEvent.setup();
    signIn();
    clearResources();
    mockFetch({
      "/api/v1/health/import/key": () => jsonResponse({ key: "hk_secret123", path: "/api/v1/health/import" }),
      "/api/v1/health/import/status": () => jsonResponse({ has_key: false, key_hint: null, made: null, path: "/api/v1/health/import", last: null, last_ok: null }),
    });
    render(<MemoryRouter><HealthSyncCard health={false} /></MemoryRouter>);
    expect(screen.queryByText(/sends Apple Health and Fitness here/)).not.toBeInTheDocument();
    await user.click(await screen.findByRole("button", { name: "Make a key" }));
    expect(await screen.findByText("hk_secret123")).toBeInTheDocument();
  });
});
