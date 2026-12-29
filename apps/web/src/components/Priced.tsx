import type { ReactNode } from "react";

/** A list row's title with its price at the end (NEXT_VERSION). A long name takes two lines; the price is never cut off. */
export function Priced({ name, price, quiet = false }: { name: ReactNode; price: ReactNode; quiet?: boolean }) {
  return (
    <div className="item__title item__title--priced">
      <span className="item__name">{name}</span>
      <span className={`item__price${quiet ? " muted" : ""}`}>{price}</span>
    </div>
  );
}

/** Said in place of a price when there really is none: SirisAI looked in the receipt, or it's for something sent back. */
export const noPrice = (why?: string | null) => (why === "returned" ? "Return" : "No price");
