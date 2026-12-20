import { Trash2 } from "lucide-react";
import { undoable } from "./Undo";

/** 12.60: the bin on a Life Admin row. It goes at once, with Undo for a few seconds, and only then is it deleted. */
export function RowDelete({ name, what, run, hide, restore }: {
  name: string; what?: string; run: () => Promise<unknown>; hide: () => void; restore: () => void;
}) {
  return (
    <button type="button" className="icon-link row-delete" aria-label={`Delete ${name}`}
      onClick={() => undoable({ text: what ?? `Deleted ${name}`, run, hide, restore })}>
      <Trash2 size={15} aria-hidden="true" />
    </button>
  );
}

/** Hidden ids, waiting on Undo, for a list. */
export function without<T>(items: T[] | undefined, gone: Set<string | number>, id: (t: T) => string | number): T[] {
  return (items ?? []).filter((t) => !gone.has(id(t)));
}
