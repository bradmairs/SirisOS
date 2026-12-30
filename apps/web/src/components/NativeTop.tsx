import { useEffect, useState, type RefObject } from "react";
import { useLocation } from "react-router-dom";
import { nativeTopBar, onNativeTop, sendTop, type NativeButton } from "../api/nativeApp";
import { COVERS, useCovered } from "./Dock";

/** The SF Symbol for each of the top bar's buttons (`data-top`). */
const SYMBOLS: Record<string, string> = { menu: "line.3.horizontal", ask: "sparkles", talk: "mic", capture: "square.and.pencil", search: "magnifyingglass" };

/** What's drawn over the top of the page: as for the tab bar, and a notification, the full-screen map and the photos. */
const OVER = `${COVERS}, .inapp__banner, .brain-map--full, .trail-viewer`;

/** NEXT_VERSION: in the iPhone app the top bar's buttons are Apple's own Liquid Glass, drawn by the app over the page. The page's
 *  buttons stay where they are, unseen, and a tap on the app's presses the page's: what they do, and which there are, stays here. */
export function NativeTop({ bar }: { bar: RefObject<HTMLElement> }) {
  return nativeTopBar() ? <Buttons bar={bar} /> : null;
}

function Buttons({ bar }: { bar: RefObject<HTMLElement> }) {
  const covered = useCovered(OVER);
  const { pathname } = useLocation();
  const [size, setSize] = useState(0);
  useEffect(() => {
    document.documentElement.classList.add("native-top");
    const resized = () => setSize((n) => n + 1);
    window.addEventListener("resize", resized);
    return () => { document.documentElement.classList.remove("native-top"); window.removeEventListener("resize", resized); };
  }, []);
  useEffect(() => {
    const found = [...(bar.current?.querySelectorAll<HTMLElement>("[data-top]") ?? [])];
    const buttons: NativeButton[] = found.map((b) => {
      const id = b.dataset.top!;
      return { id, label: b.getAttribute("aria-label") ?? id, symbol: SYMBOLS[id] ?? "circle", ...(id === "menu" ? { leading: true } : {}) };
    });
    const box = found[0]?.getBoundingClientRect();   // no size: a wide screen, where the sidebar has them
    sendTop(buttons, box ? Math.round(box.top + box.height / 2) : 0, box ? Math.round(box.left) : 0, covered || !box?.height);
  }, [bar, covered, pathname, size]);
  useEffect(() => () => sendTop([], 0, 0, true), []);   // signed out
  useEffect(() => onNativeTop((id) => {
    [...(bar.current?.querySelectorAll<HTMLElement>("[data-top]") ?? [])].find((b) => b.dataset.top === id)?.click();
  }), [bar]);
  return null;
}
