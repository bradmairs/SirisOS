import { useEffect, useRef, useState, type FormEvent } from "react";
import { KeyRound } from "lucide-react";
import { setPromptHost, type Asking } from "../api/approval";
import { Sheet } from "./Sheet";

/** NEXT_VERSION: asks for SirisAI's PIN or a server's sudo password when something needs it (api/approval.ts). One on the page,
 * over whatever asked. What's typed goes straight to the request that asked and is cleared; the browser isn't asked to save it. */
export function SecretPrompt() {
  const [asking, setAsking] = useState<Asking | null>(null);
  const [typed, setTyped] = useState("");
  const settle = useRef<((value: string | null) => void) | null>(null);
  const finish = (value: string | null) => {
    const done = settle.current;
    settle.current = null;
    setTyped("");
    setAsking(null);
    done?.(value);
  };
  useEffect(() => {
    setPromptHost((next) => new Promise((resolve) => {
      settle.current?.(null);  // only one at a time
      settle.current = resolve;
      setTyped("");
      setAsking(next);
    }));
    return () => { setPromptHost(null); settle.current?.(null); settle.current = null; };
  }, []);
  if (!asking) return null;
  const password = asking.kind === "password";
  const submit = (e: FormEvent) => { e.preventDefault(); if (typed) finish(password ? typed : typed.trim()); };
  return (
    <Sheet label={asking.title} onClose={() => finish(null)}>
      <form onSubmit={submit} className="stack" style={{ gap: 12 }} autoComplete="off">
        <h2 className="sheet__title"><KeyRound size={18} aria-hidden="true" style={{ verticalAlign: "-3px" }} /> {asking.title}</h2>
        <p className={asking.wrong ? "tone-warning" : "muted"} role={asking.wrong ? "alert" : undefined} style={{ margin: 0, fontSize: 14 }}>{asking.note}</p>
        <label className="protocol__field"><span>{password ? "Password" : "PIN"}</span>
          <input className="field" type="password" inputMode={password ? "text" : "numeric"} autoComplete="off" autoCapitalize="off" autoCorrect="off" spellCheck={false}
            autoFocus maxLength={password ? 256 : 32} value={typed} onChange={(e) => setTyped(e.target.value)} />
          {password && <small>It's the one you use to sign in to that server. Used once, and never kept.</small>}</label>
        {password && !window.isSecureContext && <p className="tone-warning" style={{ margin: 0, fontSize: 13 }}>This page isn't encrypted, so the password would cross your network as plain text. Open SirisOS at its https address instead.</p>}
        {asking.hint && <details><summary style={{ fontSize: 13 }}>Stop it asking</summary><p className="muted" style={{ margin: "4px 0 0", fontSize: 12, overflowWrap: "anywhere" }}>{asking.hint}</p></details>}
        <div className="row" style={{ justifyContent: "flex-end", gap: 6 }}>
          <button type="button" className="button button--small" onClick={() => finish(null)}>Cancel</button>
          <button type="submit" className="button button--small button--primary" disabled={!typed}>Continue</button>
        </div>
      </form>
    </Sheet>
  );
}
