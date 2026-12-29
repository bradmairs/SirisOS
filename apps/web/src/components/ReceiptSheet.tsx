import { Pencil } from "lucide-react";
import { ReceiptView } from "../screens/ReceiptView";
import { Sheet } from "./Sheet";

/** A kept receipt, opened by tapping its row (NEXT_VERSION). `onEdit`: a button to change what was saved from it. */
export function ReceiptSheet({ id, name, onClose, onEdit }: { id: number; name: string; onClose: () => void; onEdit?: () => void }) {
  return (
    <Sheet label={`Receipt: ${name}`} onClose={onClose}>
      <div className="row" style={{ gap: 8, justifyContent: "space-between", marginBottom: 8 }}>
        <strong style={{ minWidth: 0, overflowWrap: "anywhere" }}>{name}</strong>
        <span className="row" style={{ gap: 6, flex: "none" }}>
          {onEdit && <button type="button" className="button button--small" onClick={onEdit}><Pencil size={14} aria-hidden="true" /> Edit details</button>}
          <button type="button" className="button button--small" onClick={onClose}>Close</button>
        </span>
      </div>
      <ReceiptView id={id} />
    </Sheet>
  );
}
