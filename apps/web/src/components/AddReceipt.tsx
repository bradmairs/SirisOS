import { useRef, useState } from "react";
import { Receipt } from "lucide-react";
import { fileData, keep, unreachable } from "../api/outbox";
import { refreshResource } from "../api/resource";
import { life, type AddedReceipt } from "../api/life";

/** 12.53: what adding a receipt did, in a sentence. */
export function receiptText(r: AddedReceipt): string {
  const names = r.things.map((t) => t.name);
  const kept = `Kept the receipt${r.sender ? ` from ${r.sender}` : ""}.`;
  if (r.problem) return `${kept} ${r.problem}`;
  const added = names.length ? ` Added to Things: ${names.join(", ")}.` : r.already ? "" : " Nothing on it to keep track of in Things (food and consumables are left out).";
  const already = r.already ? ` ${r.already === 1 ? "One thing on it was" : `${r.already} things on it were`} in Things already.` : "";
  const linked = r.linked?.length ? ` Added this receipt to ${r.linked.map((t) => t.name).join(", ")}, which had none.` : "";
  return kept + added + already + linked;
}

/** 12.53: add a receipt by hand: a photo of a paper one, or a PDF. SirisAI keeps it, and what was bought that's worth
 *  keeping track of goes into Things with its warranty and return date. Offline, it waits on the phone. */
export function AddReceipt({ onAdded, label = "Add a receipt" }: { onAdded?: (r: AddedReceipt | null) => void; label?: string }) {
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<{ tone: "good" | "critical"; text: string } | null>(null);
  const picker = useRef<HTMLInputElement>(null);
  async function add(file: File) {
    setBusy(true);
    setNote(null);
    try {
      let r: AddedReceipt;
      try { r = await life.addReceipt(file); } catch (e) {
        if (unreachable(e) && keep({ kind: "document", name: file.name, type: file.type, data: await fileData(file), receipt: true })) {
          setNote({ tone: "good", text: `Saved "${file.name}" on this phone: it's read when SirisOS is back.` });
          onAdded?.(null);
          return;
        }
        throw e;
      }
      setNote({ tone: "good", text: receiptText(r) });
      refreshResource("life:receipts:");
      refreshResource("things:");
      onAdded?.(r);
    } catch (e) {
      setNote({ tone: "critical", text: e instanceof Error ? e.message.replace(/^SirisAI: /, "") : String(e) });
    } finally {
      setBusy(false);
      if (picker.current) picker.current.value = "";
    }
  }
  return (
    <>
      <button type="button" className="button button--small" disabled={busy} onClick={() => picker.current?.click()}>
        <Receipt size={14} aria-hidden="true" /> {busy ? "Reading…" : label}
      </button>
      <input ref={picker} type="file" hidden accept="application/pdf,image/*" aria-label="Choose a receipt"
        onChange={(e) => { const f = e.target.files?.[0]; if (f) void add(f); }} />
      {note && <p className={`tone-${note.tone} add-receipt__note`} role={note.tone === "critical" ? "alert" : "status"}>{note.text}</p>}
    </>
  );
}

