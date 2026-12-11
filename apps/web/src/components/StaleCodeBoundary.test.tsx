import { afterEach, describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { clearResources, useResource } from "../api/resource";
import { setItem } from "../api/store";
import { StaleCodeBoundary } from "./StaleCodeBoundary";

afterEach(() => clearResources());

function Items() {
  const res = useResource<{ items: string[] }>("probe-items", async () => ({ items: ["fresh"] }));
  if (!res.data) return <p>Loading</p>;
  return <p>{res.data.items.map((i) => i).join(",")}</p>;  // the old copy has no `items`: this throws
}

describe("12.34.2: a screen broken by data an older SirisOS saved", () => {
  it("drops the saved copy and shows fresh data", async () => {
    setItem("sirisos.cache.probe-items", JSON.stringify({ data: { things: ["old"] }, updatedAt: Date.now() }));
    render(<StaleCodeBoundary resetKey="/probe"><Items /></StaleCodeBoundary>);
    expect(await screen.findByText("fresh")).toBeInTheDocument();
    expect(screen.queryByText("This screen didn't load.")).toBeNull();
  });

  it("says what went wrong when fresh data doesn't help", async () => {
    function Broken(): JSX.Element { throw new Error("Something specific"); }
    render(<StaleCodeBoundary resetKey="/probe"><Broken /></StaleCodeBoundary>);
    expect(await screen.findByText("This screen didn't load.")).toBeInTheDocument();
    expect(screen.getByText("Something specific")).toBeInTheDocument();
  });
});
