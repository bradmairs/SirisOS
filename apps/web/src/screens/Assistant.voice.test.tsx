import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { jsonResponse, mockFetch, signIn } from "../test/helpers";

const recordings: { maxSeconds?: number; waitSeconds?: number }[] = [];
/** What each recording in turn picks up: speech or nothing. */
let heardPlan: boolean[] = [];
/** Whether each recording got any sound at all (9.42: false when the phone's audio was asleep). */
let capturedPlan: boolean[] = [];

vi.mock("../api/voice", async (importOriginal) => {
  const real = await importOriginal<typeof import("../api/voice")>();
  class FakePlayer {
    onSpeaking: ((speaking: boolean) => void) | null = null;
    unlock() {}
    play() {}
    stop() {}
    async finished() {}
  }
  return {
    ...real,
    ReplyPlayer: FakePlayer,
    micUnavailableReason: () => null,
    micContext: () => ({}),
    startRecording: async (options: { maxSeconds?: number; waitSeconds?: number } = {}) => {
      recordings.push(options);
      const heard = heardPlan.shift() ?? false;
      const captured = capturedPlan.shift() ?? true;
      return { analyser: {}, done: Promise.resolve(new Blob(["wav"])), stop: () => {}, heard: () => heard, captured: () => captured };
    },
  };
});

const { Assistant } = await import("./Assistant");

function ndjson(events: unknown[]): Response {
  return new Response(events.map((e) => JSON.stringify(e)).join("\n") + "\n", { headers: { "content-type": "application/x-ndjson" } });
}

describe("<Assistant /> voice", () => {
  beforeEach(() => {
    recordings.length = 0;
    heardPlan = [];
    capturedPlan = [];
  });

  it("listens again by itself when SirisAI asks something, in the same conversation", async () => {
    signIn();
    heardPlan = [true, true];
    let turn = 0;
    const calls = mockFetch({
      "/api/v1/assistant/voice/converse": () =>
        ++turn === 1
          ? ndjson([
              { type: "transcript", text: "turn the lights off" },
              { type: "sentence", text: "Which room, the lounge or the office?", audio: null },
              { type: "final", conversation_id: "c3", response: "Which room, the lounge or the office?", expects_reply: true },
            ])
          : ndjson([
              { type: "transcript", text: "the lounge" },
              { type: "sentence", text: "Done.", audio: null },
              { type: "final", conversation_id: "c3", response: "Done.", expects_reply: false },
            ]),
      "/api/v1/assistant/voice": () => jsonResponse({ stt: true, tts: true }),   // after converse: routes match by prefix
    });
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <Assistant />
      </MemoryRouter>,
    );
    await user.click((await screen.findAllByRole("button", { name: "Talk to SirisAI" }))[0]);

    expect(await screen.findByText("Done.")).toBeInTheDocument();
    expect(recordings).toEqual([{}, { waitSeconds: 8 }]);          // the second one started without a tap
    const converse = calls.filter((c) => c.url.endsWith("/voice/converse"));
    expect(converse).toHaveLength(2);
    expect((converse[1].init.body as FormData).get("conversation_id")).toBe("c3");
    await waitFor(() => expect(recordings).toHaveLength(2));       // and it doesn't keep going after a plain answer
  });

  it("keeps listening while the conversation carries on, and stops when it ends (12.46)", async () => {
    signIn();
    heardPlan = [true, true, true];
    let turn = 0;
    const calls = mockFetch({
      "/api/v1/assistant/voice/converse": () => {
        turn += 1;
        if (turn === 1)
          return ndjson([
            { type: "transcript", text: "what's the weather" },
            { type: "sentence", text: "Sunny and 24.", audio: null },
            { type: "final", conversation_id: "c5", response: "Sunny and 24.", expects_reply: false, ends_conversation: false },
          ]);
        if (turn === 2)
          return ndjson([
            { type: "transcript", text: "and tomorrow" },
            { type: "sentence", text: "Rain from midday.", audio: null },
            { type: "final", conversation_id: "c5", response: "Rain from midday.", expects_reply: false, ends_conversation: false },
          ]);
        return ndjson([
          { type: "transcript", text: "thanks" },
          { type: "sentence", text: "You're welcome, sir.", audio: null },
          { type: "final", conversation_id: "c5", response: "You're welcome, sir.", expects_reply: false, ends_conversation: true },
        ]);
      },
      "/api/v1/assistant/voice": () => jsonResponse({ stt: true, tts: true }),
    });
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <Assistant />
      </MemoryRouter>,
    );
    await user.click((await screen.findAllByRole("button", { name: "Talk to SirisAI" }))[0]);

    expect(await screen.findByText("You're welcome, sir.")).toBeInTheDocument();
    expect(recordings).toEqual([{}, { waitSeconds: 8 }, { waitSeconds: 8 }]);   // two follow-ups without a tap
    const converse = calls.filter((c) => c.url.endsWith("/voice/converse"));
    expect(converse).toHaveLength(3);
    expect((converse[2].init.body as FormData).get("conversation_id")).toBe("c5");
    await waitFor(() => expect(recordings).toHaveLength(3));                     // "thanks" ended it
    expect(await screen.findByText("Tap to talk")).toBeInTheDocument();
  });

  it("stops listening when you go quiet in a conversation (12.46)", async () => {
    signIn();
    heardPlan = [true, false];
    const calls = mockFetch({
      "/api/v1/assistant/voice/converse": () =>
        ndjson([
          { type: "transcript", text: "what's on today" },
          { type: "final", conversation_id: "c6", response: "Nothing until 3.", expects_reply: false, ends_conversation: false },
        ]),
      "/api/v1/assistant/voice": () => jsonResponse({ stt: true, tts: true }),
    });
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <Assistant />
      </MemoryRouter>,
    );
    await user.click((await screen.findAllByRole("button", { name: "Talk to SirisAI" }))[0]);
    await waitFor(() => expect(recordings).toHaveLength(2));
    expect(await screen.findByText("Tap to talk")).toBeInTheDocument();
    expect(calls.filter((c) => c.url.endsWith("/voice/converse"))).toHaveLength(1);
  });

  it("stops quietly when nothing is said after a question", async () => {
    signIn();
    const calls = mockFetch({
      "/api/v1/assistant/voice/converse": () =>
        ndjson([
          { type: "transcript", text: "lights off" },
          { type: "final", conversation_id: "c4", response: "Which room?", expects_reply: true },
        ]),
      "/api/v1/assistant/voice": () => jsonResponse({ stt: true, tts: true }),
    });
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <Assistant />
      </MemoryRouter>,
    );
    heardPlan = [true, false];                                       // the follow-up hears nothing
    const [orb] = await screen.findAllByRole("button", { name: "Talk to SirisAI" });
    await user.click(orb);
    await waitFor(() => expect(recordings).toHaveLength(2));
    expect(await screen.findByText("Tap to talk")).toBeInTheDocument();
    expect(calls.filter((c) => c.url.endsWith("/voice/converse"))).toHaveLength(1);
  });

  it("doesn't send silence when the phone's microphone gave nothing (9.42)", async () => {
    signIn();
    const calls = mockFetch({
      "/api/v1/assistant/voice/converse": () => ndjson([{ type: "transcript", text: "" }]),
      "/api/v1/assistant/voice": () => jsonResponse({ stt: true, tts: true }),
    });
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <Assistant />
      </MemoryRouter>,
    );
    heardPlan = [false];
    capturedPlan = [false];
    const [orb] = await screen.findAllByRole("button", { name: "Talk to SirisAI" });
    await user.click(orb);
    expect(await screen.findByText("The microphone didn't pick anything up. Tap to try again")).toBeInTheDocument();
    expect(calls.filter((c) => c.url.endsWith("/voice/converse"))).toHaveLength(0);
  });

  it("hears 'one moment' without writing it, and learns from 'not right' (10.01)", async () => {
    signIn();
    heardPlan = [true];
    const calls = mockFetch({
      "/api/v1/assistant/voice/converse": () =>
        ndjson([
          { type: "transcript", text: "what have I watched?" },
          { type: "sentence", text: "One moment, sir.", audio: null, filler: true },
          { type: "sentence", text: "Dune, sir.", audio: null },
          { type: "final", conversation_id: "c9", response: "Dune, sir.", expects_reply: false },
        ]),
      "/api/v1/assistant/feedback": () => jsonResponse({ request: "what have I watched?", case: { avoid: ["plex_now_playing"] } }),
      "/api/v1/assistant/voice": () => jsonResponse({ stt: true, tts: true }),
    });
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <Assistant />
      </MemoryRouter>,
    );
    await user.click((await screen.findAllByRole("button", { name: "Talk to SirisAI" }))[0]);
    expect(await screen.findByText("Dune, sir.")).toBeInTheDocument();
    expect(screen.queryByText(/One moment/)).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "That answer was wrong" }));
    expect(await screen.findByText("Noted, I'll learn from it")).toBeInTheDocument();
    const sent = calls.find((c) => c.url.endsWith("/assistant/feedback"));
    expect(JSON.parse(sent!.init.body as string)).toEqual({ conversation_id: "c9", note: "" });
  });

  it("'never mind' leaves no empty answer behind (10.01)", async () => {
    signIn();
    heardPlan = [true];
    mockFetch({
      "/api/v1/assistant/voice/converse": () =>
        ndjson([
          { type: "transcript", text: "never mind" },
          { type: "final", conversation_id: null, response: null, stopped: true, expects_reply: false },
        ]),
      "/api/v1/assistant/voice": () => jsonResponse({ stt: true, tts: true }),
    });
    const user = userEvent.setup();
    const { container } = render(
      <MemoryRouter>
        <Assistant />
      </MemoryRouter>,
    );
    await user.click((await screen.findAllByRole("button", { name: "Talk to SirisAI" }))[0]);
    expect(await screen.findByText("never mind")).toBeInTheDocument();
    await waitFor(() => expect(container.querySelectorAll(".bubble--assistant")).toHaveLength(0));
  });
});
