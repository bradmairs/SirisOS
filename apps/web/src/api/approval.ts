/** NEXT_VERSION: SirisAI can stop and ask for something typed before it goes on: its approval PIN ("pin_required"), or a server's
 * sudo password ("sudo_required"). `withApproval` asks for it (components/SecretPrompt.tsx) and sends the same request again.
 *
 * What's typed is only ever in memory, for that one request: never stored, never in the offline queue, never in an address. */
export interface Secrets { pin?: string; sudo_password?: string }
export interface Asking { kind: "pin" | "password"; title: string; note: string; hint: string; wrong: boolean }
type Host = (asking: Asking) => Promise<string | null>;

let host: Host | null = null;
/** The prompt registers itself here while it's on the page. */
export function setPromptHost(fn: Host | null): void { host = fn; }

/** What SirisAI is asking for, read from an error's words, or null when it's an ordinary error. */
export function askingFor(message: string): Asking | null {
  const text = message.replace(/^SirisAI: /, "");
  const sudo = text.match(/^sudo_(required|rejected): ([^\n]*)\n?([^]*)$/);
  if (sudo) return { kind: "password", title: "Server password", note: sudo[2], hint: sudo[3].trim(), wrong: sudo[1] === "rejected" };
  if (text.startsWith("pin_required")) return { kind: "pin", title: "SirisAI's PIN", note: "This needs your SirisAI approval PIN.", hint: "", wrong: false };
  if (text.startsWith("Wrong PIN")) return { kind: "pin", title: "SirisAI's PIN", note: text, hint: "", wrong: true };
  return null;
}

/** An error in plain words, without the marks SirisAI puts on it. */
export const plainly = (message: string) => message.replace(/^(SirisAI: )?(sudo_(required|rejected|locked): )?/, "").split("\n")[0];

const text = (e: unknown) => (e instanceof Error ? e.message : String(e));

/** Asks for what `message` wants and adds it to `secrets`. Throws `error` in plain words when it isn't asking for anything, or can't be asked here. */
export async function answer(message: string, secrets: Secrets, error: unknown = new Error(message)): Promise<void> {
  const asking = askingFor(message);
  if (!asking || !host) {
    if (/^(SirisAI: )?sudo_/.test(message)) throw new Error(plainly(message));
    throw error;
  }
  const typed = await host(asking);
  if (!typed) throw new Error(asking.kind === "pin" ? "Not done: it needs the PIN." : "Not done: it needs the server's password.");
  if (asking.kind === "pin") secrets.pin = typed;
  else secrets.sudo_password = typed;
}

export async function withApproval<T>(send: (secrets: Secrets) => Promise<T>): Promise<T> {
  const secrets: Secrets = {};
  for (;;) {
    try { return await send({ ...secrets }); } catch (e) { await answer(text(e), secrets, e); }
  }
}
