import { SirisBrain } from "../components/SirisBrain";
import { SirisStar } from "../components/SirisStar";
import { List } from "../components/List";
import { memo, useCallback, useEffect, useRef, useState, type FormEvent, type MouseEvent as ReactMouseEvent } from "react";
import { keep, unreachable } from "../api/outbox";
const OFFLINE_ASK = "You're offline, so I've kept your question. I'll ask SirisAI as soon as SirisOS can reach it, and the answer will come as a notification.";
import { takeHandoff, withContext } from "../api/pageContext";
import { Link, useSearchParams } from "react-router-dom";
import { Activity, ArrowUp, BookmarkPlus, Check, Cpu, History, Mic, Plus, Square, ThumbsDown, Wrench, X } from "lucide-react";
import { assistant, brain } from "../api/hub";
import type { ChatEvent, ChatResponse, ConversationSummary, PendingToolCall } from "../api/types";
import { ReplyPlayer, micContext, micUnavailableReason, resetMicContext, startRecording, type Recording } from "../api/voice";
import { Glass } from "../components/Glass";
import { Sheet } from "../components/Sheet";
import { SirisOrb, type OrbState } from "../components/SirisOrb";
import { Ring, useHud } from "./HudWidgets";

export interface Message {
  role: "user" | "assistant";
  text: string;
  tools?: { name: string; status?: string }[];
  status?: string;
  pending?: PendingToolCall;
  usedPlanner?: boolean;
  error?: string;
  streaming?: boolean;
  /** Spoken rather than typed. */
  voice?: boolean;
  /** Saved to Siris' inbox from this screen. */
  saved?: boolean;
  /** 10.01: "Not right" was sent (SirisAI learns from it). */
  wrong?: "sent" | "failed";
}

/** Folds one stream event into the assistant message being written. */
export function applyEvent(message: Message, event: ChatEvent): Message {
  switch (event.type) {
    case "status":
      return { ...message, status: event.message };
    case "thinking":
      return { ...message, status: "Thinking" };
    case "content":
      return { ...message, text: message.text + event.delta, status: undefined };
    case "tool_start":
      // Provisional text before a tool call is replaced by the post-tool answer.
      return { ...message, text: "", status: `Using ${event.name}`, tools: [...(message.tools ?? []), { name: event.name }] };
    case "tool_end":
      return {
        ...message,
        tools: (message.tools ?? []).map((t, i, all) => (i === all.length - 1 && t.name === event.name ? { ...t, status: event.status } : t)),
      };
    case "final":
      return finalise(message, event.response);
    case "error":
      return { ...message, streaming: false, status: undefined, error: event.detail || `Error ${event.status}` };
  }
}

function finalise(message: Message, response: ChatResponse): Message {
  let text = response.response ?? message.text;
  if (!text && response.tool_call) text = `Ran ${response.tool_call.name}.`;
  return {
    ...message,
    text,
    streaming: false,
    status: undefined,
    pending: response.confirmation_required ?? undefined,
    usedPlanner: response.used_planner,
  };
}

export function Assistant() {
  const [params, setParams] = useSearchParams();
  const [messages, setMessages] = useState<Message[]>([]);
  const [conversationId, setConversationId] = useState<string | null>(null);
  // The latest conversation, for a voice follow-up that starts inside the
  // previous turn's call (where conversationId is still that render's value).
  const conversationRef = useRef<string | null>(null);
  useEffect(() => {
    conversationRef.current = conversationId;
  }, [conversationId]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [history, setHistory] = useState<ConversationSummary[] | null>(null);
  const [historyQuery, setHistoryQuery] = useState("");
  const [historySince, setHistorySince] = useState("");
  const abort = useRef<AbortController | null>(null);
  // 10.01: bumped when a tap cuts a reply off, so the old turn doesn't reset the orb under the new one.
  const turn = useRef(0);
  const endRef = useRef<HTMLDivElement>(null);

  // Voice, as on SirisAI's HUD.
  const [orb, setOrb] = useState<OrbState>("idle");
  const [hint, setHint] = useState("Tap to talk");
  const [voice, setVoice] = useState<{ stt: boolean; tts: boolean } | null>(null);
  const [recording, setRecording] = useState<Recording | null>(null);
  const player = useRef<ReplyPlayer | null>(null);
  if (player.current === null) player.current = new ReplyPlayer();
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);

  // What Siris picked up today, refreshed after each turn.
  const [learned, setLearned] = useState<{ title: string; action: string }[] | null>(null);
  const refreshLearned = useCallback(() => {
    brain.today().then((r) => setLearned(r.items)).catch(() => setLearned(null));
  }, []);
  const { hud } = useHud();

  useEffect(() => {
    assistant.voice().then(setVoice).catch(() => setVoice({ stt: false, tts: false }));
    refreshLearned();
    const p = player.current!;
    p.onSpeaking = (speaking) => speaking && setOrb("speaking");
    return () => p.stop();
  }, [refreshLearned]);

  // 12.40: keep the newest words in view, and only while you're at the bottom: scrolling up to read stops it following
  // until you come back down or send something.
  // 12.40.1: it scrolls only as far as the newest words need, just clear of the composer, never to the page's very
  // end: the chat's bottom padding made a short chat scroll too, tucking the orb's top under the bar. And it glides:
  // each frame closes part of the gap to the end, so a streaming reply is followed smoothly instead of in jumps.
  // 12.57: only a finger, a wheel or a key stops it. Any scroll event used to be taken for you scrolling, but an iPhone
  // sends them by itself while its keyboard is up, and the reply ended hidden behind the composer. A bubble emptied for
  // a lookup could also pull the page up; the chat now keeps its height until the answer is in.
  const stick = useRef(true);
  const gliding = useRef(false);
  const lastY = useRef(0);
  const touched = useRef(0);
  const logRef = useRef<HTMLDivElement>(null);
  /** How far below the composer's top edge the end of the chat is (0 or less: it's in view). */
  const behind = useCallback(() => {
    const end = endRef.current?.getBoundingClientRect().bottom;
    if (end === undefined) return 0;
    const composer = document.querySelector(".siris .composer")?.getBoundingClientRect();
    const floor = composer && composer.top > 0 && composer.top < window.innerHeight ? composer.top - 16 : window.innerHeight - 16;
    return end - floor;
  }, []);
  useEffect(() => {
    const byHand = () => { touched.current = Date.now(); };
    const byKey = (e: KeyboardEvent) => { if (["PageUp", "PageDown", "Home", "End", "ArrowUp", "ArrowDown"].includes(e.key)) byHand(); };
    const onBar = (e: PointerEvent) => { if (e.target === document.documentElement) byHand(); };   // the scrollbar itself
    const onScroll = () => {
      const up = window.scrollY < lastY.current - 1;
      lastY.current = window.scrollY;
      // A flick keeps scrolling after the finger lifts: each scroll event soon after the last still counts as yours.
      if (Date.now() - touched.current > 400) return;
      if (!gliding.current) byHand();
      if (up) { stick.current = false; gliding.current = false; }
      if (!up && behind() < 160) stick.current = true;
    };
    const passive = { passive: true } as const;
    window.addEventListener("scroll", onScroll, passive);
    window.addEventListener("wheel", byHand, passive);
    window.addEventListener("touchmove", byHand, passive);
    window.addEventListener("pointerdown", onBar, passive);
    window.addEventListener("keydown", byKey);
    return () => {
      window.removeEventListener("scroll", onScroll);
      window.removeEventListener("wheel", byHand);
      window.removeEventListener("touchmove", byHand);
      window.removeEventListener("pointerdown", onBar);
      window.removeEventListener("keydown", byKey);
    };
  }, [behind]);
  const toEnd = useCallback(() => {
    if (gliding.current || typeof window.scrollTo !== "function") return;
    const reduce = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    let before = Infinity;
    let stuck = 0;
    const step = () => {
      const gap = behind();
      if (!stick.current || gap <= 0.5) { gliding.current = false; return; }
      // Not getting closer for a few frames: the page is at its end, or the phone is holding the scroll. Go straight
      // there once, then leave it; the next words start it again.
      stuck = gap >= before - 0.2 ? stuck + 1 : 0;
      before = gap;
      window.scrollTo({ top: window.scrollY + (reduce || stuck > 5 ? gap : Math.min(90, Math.max(1.5, gap * 0.2))), behavior: "auto" });
      if (stuck > 5) { gliding.current = false; return; }
      requestAnimationFrame(step);
    };
    gliding.current = true;
    requestAnimationFrame(step);
  }, [behind]);
  useEffect(() => {
    if (!stick.current || !messages.length) return;
    toEnd();
  }, [messages, toEnd]);
  // A reply can still grow after its last word (buttons to confirm, a "saved" line, the orb shrinking), and the space
  // for it changes when the keyboard opens or closes.
  useEffect(() => {
    const log = logRef.current;
    if (!log) return;
    const follow = () => { if (stick.current && log.querySelector(".bubble-row")) toEnd(); };
    const watch = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(follow);
    watch?.observe(log);
    window.visualViewport?.addEventListener("resize", follow);
    return () => {
      watch?.disconnect();
      window.visualViewport?.removeEventListener("resize", follow);
    };
  }, [toEnd]);
  // 12.57: with a phone's keyboard up, the composer sits just above it (it kept the dock's room, so it floated up the screen).
  useEffect(() => {
    const vv = window.visualViewport;
    const root = logRef.current?.closest<HTMLElement>(".siris");
    if (!vv || !root) return;
    const place = () => {
      const under = document.documentElement.clientHeight - (vv.offsetTop + vv.height);
      const up = vv.scale <= 1.05 && document.documentElement.clientHeight - vv.height > 150;
      const closed = !up && root.classList.contains("siris--typing");
      root.classList.toggle("siris--typing", up);
      // Keyboard away: the composer drops back down, so bring the last words down to it.
      if (closed && stick.current) window.setTimeout(() => {
        const gap = behind();
        if (stick.current && gap < -1 && root.querySelector(".bubble-row")) window.scrollTo({ top: Math.max(0, window.scrollY + gap), behavior: "smooth" });
      }, 350);
      root.style.setProperty("--keyboard", `${Math.max(0, Math.round(under))}px`);
    };
    place();
    vv.addEventListener("resize", place);
    vv.addEventListener("scroll", place);
    return () => {
      vv.removeEventListener("resize", place);
      vv.removeEventListener("scroll", place);
    };
  }, [behind]);
  // While a reply is being written the chat never gets shorter (its text is cleared while a tool runs), so the page
  // isn't pulled up and back down.
  useEffect(() => {
    const log = logRef.current;
    if (!log) return;
    if (!busy) { log.style.minHeight = ""; return; }
    log.style.minHeight = `${log.offsetHeight}px`;
  }, [busy, messages]);

  const run = useCallback(async (events: (signal: AbortSignal) => AsyncGenerator<ChatEvent>, prompt?: string) => {
    const controller = new AbortController();
    abort.current = controller;
    stick.current = true;   // what you just asked, and its answer, come into view
    setBusy(true);
    setMessages((m) => [...m, { role: "assistant", text: "", streaming: true, status: "Connecting" }]);
    const update = (fn: (m: Message) => Message) =>
      setMessages((all) => [...all.slice(0, -1), fn(all[all.length - 1])]);
    // Fold stream events into the message at most once per frame: a fast
    // model emits many tokens per frame, and rendering each one is wasted work.
    let queue: ChatEvent[] = [];
    let frame = 0;
    const flush = () => {
      frame = 0;
      const batch = queue;
      queue = [];
      if (batch.length) update((m) => batch.reduce(applyEvent, m));
    };
    try {
      for await (const event of events(controller.signal)) {
        if (event.type === "final") setConversationId(event.response.conversation_id);
        queue.push(event);
        if (!frame) frame = nextFrame(flush);
      }
      cancelFrame(frame);
      flush();
      update((m) => (m.streaming ? { ...m, streaming: false, status: undefined } : m));
    } catch (err) {
      cancelFrame(frame);
      flush();
      const aborted = controller.signal.aborted;
      // 11.4: no connection: the question waits on this phone and the answer comes as a notification once you're back.
      if (!aborted && prompt && unreachable(err) && keep({ kind: "ask", prompt, conversationId })) {
        update((m) => (m.text ? { ...m, streaming: false, status: undefined } : { ...m, streaming: false, status: undefined, text: OFFLINE_ASK }));
        return;
      }
      update((m) => ({ ...m, streaming: false, status: undefined, error: aborted ? undefined : err instanceof Error ? err.message : "SirisAI is unavailable." }));
    } finally {
      setBusy(false);
      abort.current = null;
      refreshLearned();
    }
  }, [refreshLearned]);

  const send = useCallback(
    (prompt: string, full?: string) => {
      if (!prompt.trim() || busy) return;
      setMessages((m) => [...m, { role: "user", text: prompt.trim() }]);
      setInput("");
      if (typeof navigator !== "undefined" && navigator.onLine === false && keep({ kind: "ask", prompt: (full ?? prompt).trim(), conversationId })) {
        setMessages((m) => [...m, { role: "assistant", text: OFFLINE_ASK }]);
        return;
      }
      run((signal) => assistant.chat((full ?? prompt).trim(), conversationId, signal), (full ?? prompt).trim());
    },
    [busy, conversationId, run],
  );

  // Home's "Ask SirisAI" bar hands off with ?q=.
  useEffect(() => {
    const q = params.get("q");
    if (q) {
      // 7.5: "Ask about this page" sends what's on the page with the question; the chat shows just the question.
      const about = params.get("about") === "1" ? takeHandoff() : null;
      setParams({}, { replace: true });
      send(q, about ? withContext(q, about) : undefined);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Search everything opens a past conversation with ?c=.
  useEffect(() => {
    const c = params.get("c");
    if (c) {
      setParams({}, { replace: true });
      resume(c).catch(() => undefined);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [params]);

  // Stable callbacks for the memoised bubbles, always calling the latest handlers.
  const handlers = useRef({ saveToBrain: (_i: number) => {}, confirm: (_i: number, _a: boolean) => {}, markWrong: (_i: number) => {} });
  const onSave = useCallback((i: number) => handlers.current.saveToBrain(i), []);
  const onConfirm = useCallback((i: number, approve: boolean) => handlers.current.confirm(i, approve), []);
  const onWrong = useCallback((i: number) => handlers.current.markWrong(i), []);

  /** 10.01: "Not right" on the latest answer: SirisAI records it and keeps testing that request. */
  async function markWrong(index: number) {
    const id = conversationRef.current;
    if (!id) return;
    let outcome: Message["wrong"] = "sent";
    try {
      await assistant.feedback(id);
    } catch {
      outcome = "failed";
    }
    setMessages((all) => all.map((m, j) => (j === index ? { ...m, wrong: outcome } : m)));
  }

  function confirm(index: number, approve: boolean) {
    const message = messages[index];
    if (!message.pending || !conversationId) return;
    const call = message.pending;
    setMessages((all) => all.map((m, i) => (i === index ? { ...m, pending: undefined } : m)));
    if (approve) run((signal) => assistant.confirm(conversationId, call, !!message.usedPlanner, signal));
    else setMessages((all) => [...all, { role: "assistant", text: `Okay, I won't run ${call.name}.` }]);
  }

  const voiceBlocked = micUnavailableReason() ?? (voice && !voice.stt ? "SirisAI's speech-to-text isn't set up (SIRISAI_STT_PROVIDER), so SirisAI can't hear yet. You can still type." : null);

  async function talk() {
    const p = player.current!;
    if (recording) {
      recording.stop();
      return;
    }
    if (orb === "speaking") {
      // 10.01: cut it off and listen straight away, like interrupting a person.
      turn.current += 1;
      p.stop();
      abort.current?.abort();
      if (voiceBlocked) {
        setOrb("idle");
        setHint("Tap to talk");
        return;
      }
      micContext();
      await listen(false);
      return;
    }
    if (busy) return;
    if (voiceBlocked) {
      setHint(voiceBlocked);
      return;
    }
    p.unlock();
    micContext();
    await listen(false);
  }

  /**
   * Records one turn and sends it. followUp: this starts by itself after an answer, because SirisAI has just asked
   * something ("answer") or the conversation carries on ("more", 12.46); if nothing is said within 8 s it stops
   * quietly instead of sending silence.
   */
  async function listen(followUp: false | "answer" | "more") {
    let rec: Recording;
    try {
      rec = await startRecording(followUp ? { waitSeconds: 8 } : {});
    } catch (err) {
      setHint(followUp ? "Tap to answer" : `Microphone unavailable: ${err instanceof Error ? err.message : "permission denied"}`);
      return;
    }
    setRecording(rec);
    setOrb("listening");
    setHint(followUp === "answer" ? "Listening for your answer…" : followUp ? "Still listening… say “thanks” when you're done" : "Listening…");
    const wav = await rec.done;
    setRecording(null);
    if (!alive.current) return;
    if (followUp && !rec.heard()) {
      setOrb("idle");
      setHint("Tap to talk");
      return;
    }
    if (rec.captured && !rec.captured()) {
      // 9.42: the phone gave no sound at all (its audio was asleep). Don't send silence; the next tap starts fresh.
      resetMicContext();
      setOrb("idle");
      setHint("The microphone didn't pick anything up. Tap to try again");
      return;
    }
    await converse(wav);
  }

  async function converse(wav: Blob) {
    const p = player.current!;
    const myTurn = ++turn.current;
    const controller = new AbortController();
    abort.current = controller;
    stick.current = true;   // what you just asked, and its answer, come into view
    setBusy(true);
    setOrb("thinking");
    setHint("Thinking…");
    let expectsReply = false;
    let carryOn = false;   // 12.46: the conversation isn't over, so listen again without a tap
    let started = false;
    const update = (fn: (m: Message) => Message) => setMessages((all) => [...all.slice(0, -1), fn(all[all.length - 1])]);
    try {
      for await (const event of assistant.converse({ audio: wav }, conversationRef.current, controller.signal)) {
        if (event.type === "transcript") {
          if (!event.text) {
            setHint("I didn't catch that. Tap to try again");
            break;
          }
          started = true;
          setMessages((m) => [...m, { role: "user", text: event.text, voice: true }, { role: "assistant", text: "", streaming: true, status: "Thinking", voice: true }]);
        } else if (event.type === "sentence" && started) {
          // 10.01: "One moment, sir." while a tool is slow is heard, not written into the answer.
          if (!event.filler) update((m) => ({ ...m, text: m.text ? `${m.text} ${event.text}` : event.text, status: undefined }));
          if (event.audio) p.play(event.audio);
        } else if ((event.type === "tool_start" || event.type === "tool_end") && started) {
          update((m) => applyEvent(m, event.type === "tool_start" ? { type: "tool_start", name: event.name, arguments: {} } : { type: "tool_end", name: event.name, status: (event.status as "ok") ?? "ok" }));
        } else if (event.type === "final") {
          if (event.conversation_id) {
            conversationRef.current = event.conversation_id;
            setConversationId(event.conversation_id);
          }
          expectsReply = !!event.expects_reply;
          carryOn = event.ends_conversation === false && !event.stopped && !event.error;
          if (event.stopped && started) {
            // 10.01: "stop" / "never mind": nothing to answer.
            setMessages((all) => (all[all.length - 1]?.role === "assistant" && !all[all.length - 1].text ? all.slice(0, -1) : all));
            started = false;
          } else if (started) update((m) => ({ ...m, text: m.text || event.response || "", streaming: false, status: undefined }));
        } else if (event.type === "error") {
          if (started) update((m) => ({ ...m, streaming: false, status: undefined, error: event.detail }));
          else setHint(event.detail);
        }
      }
    } catch (err) {
      if (!controller.signal.aborted) setHint(err instanceof Error ? err.message : "SirisAI is unavailable.");
    } finally {
      if (started) update((m) => (m.streaming ? { ...m, streaming: false, status: undefined } : m));
      setBusy(false);
      abort.current = null;
      refreshLearned();
    }
    await p.finished();
    if (turn.current !== myTurn) return;   // cut off by a tap: the new turn owns the orb now
    setOrb("idle");
    setHint((h) => (h === "Thinking…" ? (expectsReply ? "Tap to answer" : "Tap to talk") : h));
    if ((expectsReply || carryOn) && !controller.signal.aborted && alive.current) await listen(expectsReply ? "answer" : "more");
  }

  /** Files a reply (and what was asked) into Siris' inbox. */
  async function saveToBrain(index: number) {
    const answer = messages[index];
    const asked = [...messages.slice(0, index)].reverse().find((m) => m.role === "user")?.text ?? "";
    try {
      await brain.capture({
        title: `SirisAI: ${(asked || answer.text).slice(0, 70)}`,
        text: asked ? `**Asked:** ${asked}\n\n${answer.text}` : answer.text,
        tags: ["siris", "sirisos"],
      });
      setMessages((all) => all.map((m, i) => (i === index ? { ...m, saved: true } : m)));
      refreshLearned();
    } catch (err) {
      setMessages((all) => all.map((m, i) => (i === index ? { ...m, error: err instanceof Error ? err.message : "Couldn't save to Siris." } : m)));
    }
  }

  async function searchHistory(e: FormEvent) {
    e.preventDefault();
    try {
      setHistory(historyQuery.trim() || historySince ? await assistant.searchConversations(historyQuery.trim(), historySince) : await assistant.conversations());
    } catch {
      setHistory([]);
    }
  }

  async function openHistory() {
    setHistory([]);
    try {
      setHistory(await assistant.conversations());
    } catch {
      setHistory([]);
    }
  }

  async function resume(id: string) {
    setHistory(null);
    const rows = await assistant.conversation(id);
    stick.current = true;   // opens at its newest message
    setConversationId(id);
    setMessages(
      rows
        .filter((r) => (r.role === "user" || r.role === "assistant") && r.content)
        .map((r) => ({ role: r.role as Message["role"], text: r.content ?? "" })),
    );
  }

  function submit(e: FormEvent) {
    e.preventDefault();
    send(input);
  }

  handlers.current = { saveToBrain, confirm, markWrong: (i: number) => void markWrong(i) };

  return (
    <div className="siris">
    <div className="chat siris__main">
      <header className="page-head">
        <div>
          <p className="page-head__eyebrow">Assistant</p>
          <h1 className="page-head__title siris__name"><SirisStar size={30} aria-hidden="true" /> SirisAI</h1>
        </div>
        <div className="row">
          <Glass as="button" shape="pill" interactive className="button button--icon" onClick={openHistory} aria-label="Conversation history">
            <History aria-hidden="true" />
          </Glass>
          <Glass
            as="button"
            shape="pill"
            interactive
            className="button button--icon"
            onClick={() => {
              abort.current?.abort();
              setMessages([]);
              setConversationId(null);
            }}
            aria-label="New conversation"
          >
            <Plus aria-hidden="true" />
          </Glass>
        </div>
      </header>

      <section className={`siris__stage ${messages.length ? "siris__stage--compact" : ""}`} aria-label="Voice">
        <SirisOrb
          state={orb === "idle" && busy ? "thinking" : orb}
          analyser={recording?.analyser}
          size={messages.length ? 104 : 210}
          onClick={talk}
          label={recording ? "Stop listening" : orb === "speaking" ? "Stop speaking" : "Talk to SirisAI"}
        />
        <div className="siris__status">
          <p className="siris__hint" role="status">{hint}</p>
          <Link to="/brain" className="brain-chip">
            <SirisBrain size={14} aria-hidden="true" />
            {learned ? `${learned.length} learned today` : "Siris"} · grows from every chat
          </Link>
        </div>
      </section>

      <div className="chat__log" aria-live="polite" ref={logRef}>
        {messages.length === 0 && (
          <div className="chat__empty siris__empty">
            <p className="muted">Talk or type. Ask about your day, your home, your projects or anything in Siris.</p>
            <div className="row" style={{ flexWrap: "wrap", justifyContent: "center" }}>
              {["What's on today?", "Brief me", "What did I learn this week?"].map((s) => (
                <Glass key={s} as="button" shape="pill" interactive className="button button--small" onClick={() => send(s)}>
                  {s}
                </Glass>
              ))}
            </div>
          </div>
        )}
        {messages.map((m, i) => (
          <Bubble key={i} m={m} index={i} onSave={onSave} onConfirm={onConfirm} onWrong={i === messages.length - 1 ? onWrong : undefined} />
        ))}
        <div ref={endRef} />
      </div>

      {/* 12.57: a tap on a button here leaves the message box focused. Losing it closed the phone's keyboard and moved Send
          out from under the finger, so the message wasn't sent. */}
      <Glass as="form" shape="pill" className="composer" onSubmit={submit}
        onMouseDown={(e: ReactMouseEvent) => { if ((e.target as HTMLElement).closest("button")) e.preventDefault(); }}>
        <textarea
          className="composer__input"
          rows={1}
          placeholder="Message SirisAI"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              send(input);
            }
          }}
          aria-label="Message SirisAI"
        />
        <button
          type="button"
          className={`icon-link composer__mic ${recording ? "composer__mic--on" : ""}`}
          onClick={talk}
          aria-label={recording ? "Stop listening" : "Talk to SirisAI"}
          title={voiceBlocked ?? "Talk to SirisAI"}
        >
          <Mic size={18} aria-hidden="true" />
        </button>
        {busy ? (
          <Glass as="button" type="button" variant="tint" shape="pill" interactive className="button button--icon button--small" onClick={() => abort.current?.abort()} aria-label="Stop">
            <Square aria-hidden="true" />
          </Glass>
        ) : (
          <Glass as="button" type="submit" variant="tint" shape="pill" interactive className="button button--icon button--small" disabled={!input.trim()} aria-label="Send">
            <ArrowUp size={18} strokeWidth={2.5} aria-hidden="true" />
          </Glass>
        )}
      </Glass>

      {history && (
        <Sheet label="Conversations" onClose={() => setHistory(null)}>
          <h2 className="app-sheet__name" style={{ marginBottom: 12 }}>Conversations</h2>
          <form className="row" style={{ gap: 8, marginBottom: 12, flexWrap: "wrap" }} onSubmit={searchHistory} aria-label="Search conversations">
            <input className="field" style={{ flex: "1 1 160px" }} type="search" value={historyQuery} onChange={(e) => setHistoryQuery(e.target.value)}
              placeholder="What did we talk about?" aria-label="Search words" />
            <input className="field" type="date" value={historySince} onChange={(e) => setHistorySince(e.target.value)} aria-label="Since" />
            <button type="submit" className="button button--small">Search</button>
          </form>
          {history.length === 0 ? (
            <p className="muted">{historyQuery || historySince ? "Nothing found." : "No conversations yet."}</p>
          ) : (
            <List className="items">
              {history.map((c) => (
                <li key={c.conversation_id}>
                  <button className="item item--button" onClick={() => resume(c.conversation_id)}>
                    <span className="item__text">
                      <div className="item__title">{c.started_with || "Conversation"}</div>
                      {c.summary && <div className="item__subtitle">{c.summary}</div>}
                      <div className="item__subtitle">{new Date(c.last_at).toLocaleString()}</div>
                    </span>
                  </button>
                </li>
              ))}
            </List>
          )}
        </Sheet>
      )}
    </div>

    <aside className="siris__rail" aria-label="SirisAI status">
      <Glass as="section" className="widget" aria-label="Siris today">
        <header className="widget__head">
          <SirisBrain aria-hidden="true" />
          <span>Siris</span>
          <Link className="widget__source" to="/brain">Open</Link>
        </header>
        {learned === null ? (
          <p className="muted">Siris isn't reachable.</p>
        ) : learned.length === 0 ? (
          <p className="muted">Nothing new yet today. Tonight SirisAI turns today's conversations into notes.</p>
        ) : (
          <List className="items">
            {learned.slice(0, 6).map((item) => (
              <li key={item.title} className="item">
                <span className="item__dot" style={{ background: "#a78bfa" }} aria-hidden="true" />
                <span className="item__text">
                  <div className="item__title">{item.title}</div>
                  <div className="item__subtitle">{item.action}</div>
                </span>
              </li>
            ))}
          </List>
        )}
      </Glass>
      {hud?.system && (
        <Glass as="section" className="widget" aria-label="Systems">
          <header className="widget__head">
            <Cpu aria-hidden="true" />
            <span>Systems</span>
          </header>
          <div className="rings">
            <Ring label="CPU" percent={hud.system.cpu_percent} />
            {hud.system.memory && <Ring label="Memory" percent={hud.system.memory.percent_used} />}
            {hud.system.disk?.["/"] && <Ring label="Disk" percent={hud.system.disk["/"].percent_used} />}
          </div>
        </Glass>
      )}
      {hud?.autonomy && hud.autonomy.length > 0 && (
        <Glass as="section" className="widget" aria-label="Recent activity">
          <header className="widget__head">
            <Activity aria-hidden="true" />
            <span>Recent activity</span>
          </header>
          <List className="items hud-log">
            {hud.autonomy.slice(-4).reverse().map((e, i) => (
              <li key={`${e.time}-${i}`} className="item">
                <span className="hud-log__time">{e.local_time}</span>
                <span className="item__text">
                  <div className="item__title">{e.what}</div>
                  <div className="item__subtitle">{e.outcome}</div>
                </span>
              </li>
            ))}
          </List>
        </Glass>
      )}
    </aside>
    </div>
  );
}

/** One chat bubble. Memoised: typing in the composer or streaming the latest
 * reply re-renders only the bubble that changed, not the whole conversation. */
const Bubble = memo(function Bubble({
  m,
  index,
  onSave,
  onConfirm,
  onWrong,
}: {
  m: Message;
  index: number;
  onSave: (index: number) => void;
  onConfirm: (index: number, approve: boolean) => void;
  /** Only on the latest answer: SirisAI's feedback is about the last turn. */
  onWrong?: (index: number) => void;
}) {
  return (
        <div className={`bubble-row bubble-row--${m.role}`}>
          <Glass variant={m.role === "user" ? "tint" : "regular"} shape="md" className={`bubble bubble--${m.role}`}>
            {m.tools && m.tools.length > 0 && (
              <div className="row" style={{ flexWrap: "wrap", gap: 6, marginBottom: m.text ? 8 : 0 }}>
                {m.tools.map((t, j) => (
                  <span key={j} className="chip">
                    <Wrench size={12} aria-hidden="true" /> {t.name}
                    {t.status === "error" && <span className="tone-critical">failed</span>}
                  </span>
                ))}
              </div>
            )}
            {m.voice && m.role === "user" && <Mic size={13} className="bubble__voice" aria-label="Spoken" />}
            {m.text && <div className="bubble__text">{m.text}</div>}
            {m.streaming && m.status && <div className="bubble__status">{m.status}…</div>}
            {m.error && <div className="tone-critical bubble__status">{m.error}</div>}
            {m.role === "assistant" && !m.streaming && m.text && (
              <div className="bubble__actions">
                {m.saved ? (
                  <span className="tone-good bubble__saved">
                    <Check size={13} aria-hidden="true" /> Saved to Siris
                  </span>
                ) : (
                  <button type="button" className="icon-link" onClick={() => onSave(index)} aria-label="Save to Siris" title="Save to Siris">
                    <BookmarkPlus size={15} aria-hidden="true" />
                  </button>
                )}
                {m.wrong === "sent" ? (
                  <span className="bubble__saved">Noted, I'll learn from it</span>
                ) : m.wrong === "failed" ? (
                  <span className="tone-critical bubble__saved">Couldn't send that</span>
                ) : (
                  onWrong && (
                    <button type="button" className="icon-link" onClick={() => onWrong(index)} aria-label="That answer was wrong" title="Not right">
                      <ThumbsDown size={15} aria-hidden="true" />
                    </button>
                  )
                )}
              </div>
            )}
            {m.pending && (
              <div className="confirm">
                <p style={{ margin: "0 0 8px" }}>
                  Siris wants to run <strong>{m.pending.name}</strong>
                </p>
                <pre className="confirm__args">{JSON.stringify(m.pending.arguments, null, 2)}</pre>
                <div className="row">
                  <Glass as="button" variant="tint" shape="pill" interactive className="button button--small" onClick={() => onConfirm(index, true)}>
                    <Check aria-hidden="true" /> Allow
                  </Glass>
                  <Glass as="button" shape="pill" interactive className="button button--small" onClick={() => onConfirm(index, false)}>
                    <X aria-hidden="true" /> Cancel
                  </Glass>
                </div>
              </div>
            )}
          </Glass>
        </div>
  );
});

const nextFrame = (fn: () => void): number =>
  typeof requestAnimationFrame === "function" ? requestAnimationFrame(fn) : window.setTimeout(fn, 16);
const cancelFrame = (id: number) => {
  if (!id) return;
  if (typeof cancelAnimationFrame === "function") cancelAnimationFrame(id);
  window.clearTimeout(id);
};
