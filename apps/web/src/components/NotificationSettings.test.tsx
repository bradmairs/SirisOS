import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { NotificationSettings } from "./NotificationSettings";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";

afterEach(() => vi.restoreAllMocks());

const phone = { device: "d1", label: "Brad's iPhone", topics: ["inbox"], instant: true, token: true, last_ok: new Date().toISOString(), last_error: null };
const on = { key: { on: true, missing: [] }, phones: [phone], browsers: 2 };
const off = { key: { on: false, missing: ["the Key ID"] }, phones: [{ ...phone, instant: false, last_ok: null }], browsers: 0 };

describe("<NotificationSettings /> (12.55: the iPhone app's)", () => {
  it("lists the iPhones, tests one for real and says how it went", async () => {
    signIn();
    const failed = { ...on, phones: [{ ...phone, last_error: "Apple turned down the key" }], sent: false, instant: false, detail: "Apple turned down the key: check the Key ID." };
    const calls = mockFetch({ "/api/v1/push/phones/d1/test": () => jsonResponse(failed), "/api/v1/push/phones": () => jsonResponse(on) });
    render(<NotificationSettings />);
    const list = await screen.findByRole("list", { name: "iPhones getting notifications" });
    expect(within(list).getByText(/Instant, through Apple/)).toBeInTheDocument();
    expect(screen.queryByText(/Web push|this browser/i)).not.toBeInTheDocument();
    expect(screen.queryByLabelText("The .p8 file")).not.toBeInTheDocument();  // the key's there already
    await userEvent.click(screen.getByRole("button", { name: "Send a test to Brad's iPhone" }));
    expect(await screen.findByRole("status")).toHaveTextContent("check the Key ID");
    expect(calls.some((c) => c.url.endsWith("/d1/test") && c.init.method === "POST")).toBe(true);
  });

  it("takes Apple's key, with the Key ID from the file's name", async () => {
    signIn();
    let state: unknown = off;
    const calls = mockFetch({ "/api/v1/push/phones/key": () => { state = on; return jsonResponse(on); }, "/api/v1/push/phones": () => jsonResponse(state) });
    render(<NotificationSettings />);
    const file = new File(["-----BEGIN PRIVATE KEY-----"], "AuthKey_ABC1234567.p8");
    if (!file.text) Object.defineProperty(file, "text", { value: async () => "-----BEGIN PRIVATE KEY-----" });
    expect(await screen.findByLabelText("The .p8 file")).not.toHaveAttribute("accept");  // a filter greys .p8 out
    await userEvent.upload(screen.getByLabelText("The .p8 file"), file);
    expect(await screen.findByDisplayValue("ABC1234567")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Save the key" })).toBeDisabled();
    await userEvent.type(screen.getByLabelText("Team ID"), "TEAM123456");
    await userEvent.click(screen.getByRole("button", { name: "Save the key" }));
    expect(await screen.findByText(/Send a test to check it/)).toBeInTheDocument();
    expect(JSON.parse(String(calls.find((c) => c.url.endsWith("/key"))!.init.body))).toEqual({ p8: "-----BEGIN PRIVATE KEY-----", key_id: "ABC1234567", team_id: "TEAM123456" });
    expect(screen.queryByLabelText("The .p8 file")).not.toBeInTheDocument();
  });

  it("says when the file chosen isn't a key, or couldn't be read", async () => {
    signIn();
    mockFetch({ "/api/v1/push/phones": () => jsonResponse(off) });
    render(<NotificationSettings />);
    const pick = async (name: string, text: string) => {
      const file = new File([text], name);
      Object.defineProperty(file, "text", { value: async () => text });
      await userEvent.upload(await screen.findByLabelText("The .p8 file"), file);
    };
    await pick("notes.txt", "hello");
    expect(await screen.findByRole("alert")).toHaveTextContent("notes.txt isn't an Apple .p8 key file");
    await pick("AuthKey_ABC1234567.p8", "");
    expect(await screen.findByText(/download it first/)).toBeInTheDocument();
    expect(screen.getByText("Choose the .p8 file")).toBeInTheDocument();
  });

  it("says where to turn them on when no iPhone has", async () => {
    signIn();
    mockFetch({ "/api/v1/push/phones": () => jsonResponse({ ...on, phones: [] }) });
    render(<NotificationSettings />);
    expect(await screen.findByText(/Open this page in the SirisOS app/)).toHaveTextContent("the browsers you set up before still get them");
    expect(screen.queryByRole("button", { name: "This iPhone's settings" })).not.toBeInTheDocument();
  });

  it("opens the app's settings from inside the app, and says how in an older one", async () => {
    signIn();
    mockFetch({ "/api/v1/push/phones": () => jsonResponse(on) });
    const postMessage = vi.fn().mockResolvedValueOnce(true).mockResolvedValueOnce(null);
    vi.stubGlobal("webkit", { messageHandlers: { sirisos: { postMessage } } });
    try {
      render(<NotificationSettings />);
      const button = await screen.findByRole("button", { name: "This iPhone's settings" });
      await userEvent.click(button);
      expect(postMessage).toHaveBeenCalledWith({ type: "settings" });
      expect(screen.queryByRole("status")).not.toBeInTheDocument();
      await userEvent.click(button);
      expect(await screen.findByRole("status")).toHaveTextContent("Hold the SirisOS icon");
    } finally { vi.unstubAllGlobals(); }
  });
});
