import { useLayoutEffect, useRef, useState, type ComponentPropsWithoutRef, type RefObject } from "react";
import { ShowMoreToggle } from "./ShowMore";

/** 12.55: how many rows a list shows before it folds. */
export const FOLD = 5;

/** Counts the rows really on the page (a row that draws nothing doesn't count) and keeps whether they're all shown. */
function useFold(ref: RefObject<HTMLElement>, limit: number, startOpen: boolean, openOnAdd: boolean) {
  const [open, setOpen] = useState(startOpen);
  const [count, setCount] = useState(0);
  const last = useRef(0);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const look = () => {
      const n = el.childElementCount;
      if (openOnAdd && last.current > 0 && n === last.current + 1) setOpen(true);
      last.current = n;
      setCount(n);
    };
    look();
    if (typeof MutationObserver === "undefined") return;
    const watch = new MutationObserver(look);
    watch.observe(el, { childList: true });
    return () => watch.disconnect();
  }, [ref, openOnAdd]);
  const toggle = () => {
    // folding a long list from its foot: stay at the list, not wherever the page ends up
    if (open) window.requestAnimationFrame(() => ref.current?.scrollIntoView?.({ block: "nearest" }));
    setOpen(!open);
  };
  return { folded: !open && count > limit, more: count > limit, button: <ShowMoreToggle open={open} hidden={count - limit} onToggle={toggle} /> };
}

const fold = (className: string | undefined, folded: boolean) => [className, folded && "is-folded"].filter(Boolean).join(" ") || undefined;

type ListProps = ComponentPropsWithoutRef<"ul"> & {
  as?: "ul" | "ol";
  /** Start with every row showing (a link to one row, which might be out of sight). */
  startOpen?: boolean;
  /** Open when a row is added by hand, so the new one isn't hidden (lists you type into). */
  openOnAdd?: boolean;
};

/** A list that shows its first five rows and a button at its foot to open and close the rest. Use it for every list of
 * things; a plain <ul> only for menus, chart legends, steps to follow, and lists that must be seen whole. The rest of
 * the rows are hidden with CSS, so what's typed or opened in them is kept, and printing shows them all. */
export function List({ as = "ul", className, startOpen = false, openOnAdd = false, children, ...rest }: ListProps) {
  const ref = useRef<HTMLUListElement & HTMLOListElement>(null);
  const { folded, button } = useFold(ref, FOLD, startOpen, openOnAdd);
  const Tag = as as "ul";
  return (
    <>
      <Tag ref={ref} className={fold(className, folded)} {...rest}>{children}</Tag>
      {button}
    </>
  );
}

/** The same for a table's rows: use it in place of <tbody>. The button is the table's last row. */
export function Rows({ columns, children }: { columns: number; children: ComponentPropsWithoutRef<"tbody">["children"] }) {
  const ref = useRef<HTMLTableSectionElement>(null);
  const { folded, more, button } = useFold(ref, FOLD, false, false);
  return (
    <>
      <tbody ref={ref} className={fold(undefined, folded)}>{children}</tbody>
      {more && <tbody className="rows-more"><tr><td colSpan={columns}>{button}</td></tr></tbody>}
    </>
  );
}
