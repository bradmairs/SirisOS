import { afterEach, describe, expect, it, vi } from "vitest";
import { api, session } from "./client";
import { inNativeApp, nativeFaceId, nativeSession } from "./nativeApp";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";

type W = { webkit?: unknown };

function inApp(reply: (message: unknown) => unknown) {
  const postMessage = vi.fn(async (message: unknown) => reply(message));
  (window as unknown as W).webkit = { messageHandlers: { sirisos: { postMessage } } };
  return postMessage;
}

afterEach(() => {
  delete (window as unknown as W).webkit;
  session.clear();
  vi.unstubAllGlobals();
});

describe("inside the iPhone app (12.23)", () => {
  it("is off in a browser", async () => {
    expect(inNativeApp()).toBe(false);
    expect(await nativeSession()).toBeNull();
  });

  it("asks the app for its session", async () => {
    const post = inApp(() => ({ token: "device-token", user: "brad" }));
    expect(inNativeApp()).toBe(true);
    expect(await nativeSession()).toEqual({ token: "device-token", user: "brad" });
    expect(post).toHaveBeenCalledWith({ type: "session" });
  });

  it("gets a fresh session from the app when the old one runs out, and tries once more", async () => {
    signIn();
    inApp(() => ({ token: "fresh-token", user: "brad" }));
    const calls = mockFetch({
      "/api/v1/tasks": (_url, init) =>
        new Headers(init.headers).get("Authorization") === "Bearer fresh-token" ? jsonResponse({ tasks: [] }) : jsonResponse({ detail: "expired" }, 401),
    });
    expect(await api("/api/v1/tasks")).toEqual({ tasks: [] });
    expect(calls).toHaveLength(2);
    expect(session.token()).toBe("fresh-token");
  });

  it("signs out when the app has nothing new (the device was unpaired)", async () => {
    signIn();
    inApp(() => ({ token: "test-token", user: "brad" }));
    const calls = mockFetch({ "/api/v1/tasks": () => jsonResponse({ detail: "unpaired" }, 401) });
    await expect(api("/api/v1/tasks")).rejects.toThrow("unpaired");
    expect(calls).toHaveLength(1);
    expect(session.token()).toBeNull();
  });
});

describe("Face ID through the app (12.29)", () => {
  it("returns the app's unlock token, says why it failed, and is null for an older app or a browser", async () => {
    expect(await nativeFaceId()).toBeNull();
    const post = inApp(() => ({ token: "unlock-token", seconds: 300 }));
    expect(await nativeFaceId()).toEqual({ token: "unlock-token", seconds: 300 });
    expect(post).toHaveBeenCalledWith({ type: "faceid" });
    inApp(() => ({ error: "Face ID was cancelled." }));
    await expect(nativeFaceId()).rejects.toThrow("Face ID was cancelled.");
    inApp(() => null);
    expect(await nativeFaceId()).toBeNull();
  });
});
