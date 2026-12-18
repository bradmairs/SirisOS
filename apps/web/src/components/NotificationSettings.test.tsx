import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ChannelSettings, NotificationSettings } from "./NotificationSettings";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";

function stubPush() {
  const subscription = {
    endpoint: "https://push.example.com/abc",
    toJSON: () => ({ endpoint: "https://push.example.com/abc", keys: { p256dh: "p".repeat(20), auth: "a".repeat(12) } }),
    unsubscribe: vi.fn(async () => true),
  };
  let current: typeof subscription | null = null;
  const pushManager = { getSubscription: vi.fn(async () => current), subscribe: vi.fn(async () => (current = subscription)) };
  const registration = { pushManager };
  vi.stubGlobal("PushManager", function PushManager() {});
  vi.stubGlobal("Notification", { requestPermission: vi.fn(async () => "granted") });
  Object.defineProperty(navigator, "serviceWorker", {
    configurable: true,
    value: { getRegistration: vi.fn(async () => registration), register: vi.fn(async () => registration), ready: Promise.resolve(registration) },
  });
  return { pushManager, subscription };
}

afterEach(() => {
  vi.unstubAllGlobals();
  // jsdom has no service worker; take ours away again.
  delete (navigator as unknown as Record<string, unknown>).serviceWorker;
});

describe("<NotificationSettings />", () => {
  it("explains Add to Home Screen on an iPhone browser tab", async () => {
    vi.spyOn(navigator, "userAgent", "get").mockReturnValue("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X)");
    render(<NotificationSettings />);
    expect(await screen.findByText(/add SirisOS to your Home Screen first/)).toBeInTheDocument();
  });

  it("turns notifications on with the chosen topics, sends a test and turns off", async () => {
    signIn();
    const { pushManager, subscription } = stubPush();
    const calls = mockFetch({
      "/api/v1/push/key": () => jsonResponse({ public_key: "BKz0", topics: ["apps", "inbox", "brief", "career", "home"] }),
      "/api/v1/push/subscriptions": () => jsonResponse({ subscriptions: [] }),
      "/api/v1/push/subscribe": (_u, init) => {
        const body = JSON.parse(String(init?.body));
        return jsonResponse({ endpoint: body.endpoint, label: body.label, topics: body.topics, created_at: "" });
      },
      "/api/v1/push/test": () => jsonResponse({ sent: true }),
      "/api/v1/push/unsubscribe": () => jsonResponse({ removed: true }),
    });
    const user = userEvent.setup();
    render(<NotificationSettings />);
    await user.click(await screen.findByLabelText("Your daily brief is ready"));
    await user.click(screen.getByRole("button", { name: /Turn on notifications/ }));
    expect(await screen.findByRole("button", { name: /Send a test/ })).toBeInTheDocument();
    expect(pushManager.subscribe).toHaveBeenCalledWith(expect.objectContaining({ userVisibleOnly: true }));
    const sent = JSON.parse(String(calls.find((c) => c.url.endsWith("/subscribe"))!.init.body));
    expect(sent.topics).toEqual(["apps", "inbox", "career", "home", "nudges", "gym"]);
    expect(sent.keys.auth).toBe("a".repeat(12));

    await user.click(screen.getByRole("button", { name: /Send a test/ }));
    expect(await screen.findByText(/Sent\./)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Turn off/ }));
    expect(await screen.findByRole("button", { name: /Turn on notifications/ })).toBeInTheDocument();
    expect(subscription.unsubscribe).toHaveBeenCalled();
  });

  it("switches web push and the iPhone app separately (12.45)", async () => {
    signIn();
    let channels = { web: true, app: true };
    const calls = mockFetch({
      "/api/v1/push/smart/channels": (_u, init) => {
        channels = { ...channels, ...JSON.parse(String(init.body)) };
        return jsonResponse({ on: true, cap: 8, channels, kinds: [], week: {}, using_now: false, devices: 1, waiting: 0 });
      },
      "/api/v1/push/smart": () => jsonResponse({ on: true, cap: 8, channels, kinds: [], week: {}, using_now: false, devices: 1, waiting: 0 }),
    });
    const user = userEvent.setup();
    render(<ChannelSettings />);
    expect(await screen.findByText(/the iPhone gets them through the app only/)).toBeInTheDocument();
    await user.click(screen.getByLabelText(/Web push/));
    expect(await screen.findByText(/Only the iPhone app\./)).toBeInTheDocument();
    expect(JSON.parse(String(calls.find((c) => c.url.endsWith("/channels"))!.init.body))).toEqual({ web: false });
    expect(screen.getByLabelText(/The SirisOS iPhone app/)).toBeChecked();
  });
});
