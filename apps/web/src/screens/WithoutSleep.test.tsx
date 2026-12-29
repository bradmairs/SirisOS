import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it } from "vitest";
import type { Readiness } from "../api/health";
import { ReadinessRing, WithoutSleep } from "./Health";

const r: Readiness = { date: "2026-12-29", score: 53, band: "Steady", advice: "Train as planned.", early: false, contributors: [], summary: "" };
const label = { label: "Without last night's sleep", text: "No sleep was recorded last night, so readiness is worked out without it.", waiting: false };

it("labels a score worked out without last night's sleep, and no other", () => {
  const { rerender, container } = render(<MemoryRouter><WithoutSleep r={r} /><ReadinessRing r={r} /></MemoryRouter>);
  expect(container.textContent).not.toMatch(/sleep/);
  rerender(<MemoryRouter><WithoutSleep r={{ ...r, without_sleep: label }} /><ReadinessRing r={{ ...r, without_sleep: label }} /></MemoryRouter>);
  expect(screen.getByText("Without last night's sleep")).toBeTruthy();
  expect(screen.getByText(label.text)).toBeTruthy();
  expect(screen.getByRole("img", { name: "Readiness 53 out of 100, Steady, without last night's sleep" })).toBeTruthy();
});
