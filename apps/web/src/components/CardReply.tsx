import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { ArrowUp } from "lucide-react";
import { assistant } from "../api/hub";
import { keep, unreachable } from "../api/outbox";
import type { CardContext, ChatEvent, InboxItem, PendingToolCall } from "../api/types";

/** What SirisAI needs to know which card this is. One of its own goes by its number; the words are there for the rest. */
export function cardContext(item: InboxItem): CardContext {
  const id = /^ai:(\d+)$/.exec(item.id)?.[1];
  return { ...(id ? { id: Number(id) } : {}), title: item.title.slice(0, 300), body: item.body.slice(0, 2000), app: item.app.slice(0, 80) };
}

/**
 * 12.72: a reply to SirisAI on the card itself. The card goes with it, so "Hostplus, high growth" is enough. The answer
 * shows here, and another reply carries the conversation on. `onReply` hears the finished answer: answering the day's
 * question closes its card, and the answer would go with it.
 */
export function CardReply({ item, onReply }: { item: InboxItem; onReply?: (text: string) => void }) {
  const [text, setText] = useState("");
  const [asked, setAsked] = useState<string | null>(null);
  const [answer, setAnswer] = useState("");
  const [status, setStatus] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState<{ call: PendingToolCall; planner: boolean } | null>(null);
  const [conversation, setConversation] = useState<string | null>(null);
  const here = useRef(true);
  useEffect(() => { here.current = true; return () => { here.current = false; }; }, []);
  const busy = status !== null;

  // It carries on if you leave the page: SirisAI finishes the turn either way, and what you typed isn't lost.
  async function run(events: AsyncGenerator<ChatEvent>): Promise<void> {
    setStatus("Sending");
    setError(null);
    setAnswer("");
    setPending(null);
    let said = "";
    let done = false;
    for await (const e of events) {
      if (e.type === "content") { said += e.delta; setAnswer(said); }
      else if (e.type === "status") setStatus(e.message);
      else if (e.type === "tool_start") { said = ""; setAnswer(""); setStatus("Working on it"); }
      else if (e.type === "error") throw new Error(e.detail || "SirisAI couldn't answer that.");
      else if (e.type === "final") {
        done = true;
        said = e.response.response ?? said;
        setConversation(e.response.conversation_id);
        setPending(e.response.confirmation_required ? { call: e.response.confirmation_required, planner: e.response.used_planner } : null);
        setAnswer(said || (e.response.confirmation_required ? "" : "Done."));
        if (said) onReply?.(said);
      }
    }
    if (!done) throw new Error("The connection dropped before SirisAI finished. Open the chat to see its answer.");
  }

  async function send(e: FormEvent) {
    e.preventDefault();
    const said = text.trim();
    if (!said || busy) return;
    setAsked(said);
    setText("");
    const card = cardContext(item);
    try {
      await run(assistant.chat(said, conversation, undefined, card));
    } catch (err) {
      // No connection: it waits on this phone like any other question, with the card in words.
      if (unreachable(err) && keep({ kind: "ask", prompt: `${said}\n\n(My reply to SirisOS's card: ${card.title}${card.body ? `. ${card.body}` : ""})`, conversationId: conversation })) {
        setAnswer("You're offline, so I've kept your reply. It goes to SirisAI as soon as SirisOS can be reached.");
      } else {
        setError(err instanceof Error ? err.message : "SirisAI is unavailable.");
        setText((now) => now || said);
      }
    } finally {
      if (here.current) setStatus(null);
    }
  }

  async function approve() {
    if (!pending || !conversation) return;
    try {
      await run(assistant.confirm(conversation, pending.call, pending.planner));
    } catch (err) {
      setError(err instanceof Error ? err.message : "SirisAI is unavailable.");
    } finally {
      setStatus(null);
    }
  }

  return (
    <div className="card-reply">
      <form className="card-reply__form" onSubmit={send}>
        <input className="field" value={text} onChange={(e) => setText(e.target.value)} maxLength={4000} enterKeyHint="send" autoComplete="off"
          placeholder="Reply to SirisAI" aria-label={`Reply to SirisAI about ${item.title}`} />
        <button type="submit" className="button button--small button--primary card-reply__send" disabled={busy || !text.trim()} aria-label="Send"><ArrowUp size={16} aria-hidden="true" /></button>
      </form>
      {asked && <p className="card-reply__asked">You: {asked}</p>}
      {(busy || answer) && <p className="card-reply__answer" role="status">{answer || `${status}…`}</p>}
      {error && <p className="inbox-row__error" role="alert">{error}</p>}
      {pending && !busy && (
        <div className="inbox-row__actions" role="group" aria-label="Confirm">
          <span className="inbox-row__ask">SirisAI wants to run {pending.call.name.replace(/_/g, " ")}.</span>
          <pre className="confirm__args">{JSON.stringify(pending.call.arguments, null, 2)}</pre>
          <button type="button" className="button button--small button--primary" onClick={approve}>Run it</button>
          <button type="button" className="button button--small" onClick={() => { setPending(null); setAnswer("Okay, it wasn't run."); }}>Don't</button>
        </div>
      )}
      {conversation && !busy && <Link className="card-reply__open" to={`/assistant?c=${encodeURIComponent(conversation)}`}>Carry on in chat</Link>}
    </div>
  );
}
