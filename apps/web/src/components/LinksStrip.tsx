import { useState } from "react";
import { Link } from "react-router-dom";
import { ChevronDown, LayoutGrid } from "lucide-react";
import { links as api, type LinkStatus, type LinksDocument } from "../api/links";
import { useResource } from "../api/resource";
import { Glass } from "./Glass";

const OPEN_KEY = "sirisos.home.links.open";
const FIRST = 10;

function opened(): boolean {
  try { return localStorage.getItem(OPEN_KEY) === "1"; } catch { return false; }
}

/** 12.15, compact in 12.15.2: your Links at the top of Home on a desktop. One row of small chips (with a red dot when
 *  one is down); "All links" shows every group. Down ones always show, so one that's broken is never hidden. */
export function LinksStrip() {
  const docRes = useResource<LinksDocument>("links:doc", () => api.get(), { staleMs: 30_000 });
  const statusRes = useResource<Record<string, LinkStatus>>("links:status", () => api.status(), { refreshMs: 120_000 });
  const [open, setOpen] = useState(opened);
  const groups = (Array.isArray(docRes.data?.groups) ? docRes.data!.groups : []).filter((g) => Array.isArray(g.links) && g.links.length > 0);
  if (!groups.length) return null;
  const status = statusRes.data ?? {};
  const all = groups.flatMap((g) => g.links);
  const down = all.filter((l) => status[l.id] && !status[l.id].up);
  const first = [...down, ...all.filter((l) => !down.includes(l))].slice(0, Math.max(FIRST, down.length));
  const toggle = () => { setOpen(!open); try { localStorage.setItem(OPEN_KEY, open ? "0" : "1"); } catch { /* fine */ } };
  const chip = (l: (typeof all)[number]) => {
    const s = status[l.id];
    return (
      <a key={l.id} href={l.url} target="_blank" rel="noreferrer" className={`links-chip ${s && !s.up ? "links-chip--down" : ""}`} title={`${l.name}${s ? (s.up ? " · up" : " · down") : ""}${l.note ? ` · ${l.note}` : ""}`}>
        {s && <span className={`links-strip__dot ${s.up ? "links-strip__dot--up" : "links-strip__dot--down"}`} aria-label={s.up ? "up" : "down"} />}
        {l.name}
      </a>
    );
  };
  return (
    <Glass as="section" className="links-strip" aria-label="Links">
      <div className="links-strip__row">
        <Link to="/links" className="links-strip__title" title="Edit your links"><LayoutGrid size={14} aria-hidden="true" /> Links</Link>
        {!open && <div className="links-strip__links">{first.map(chip)}</div>}
        {open && <span className="links-strip__spacer" />}
        {all.length > first.length || open ? (
          <button type="button" className="links-strip__more" aria-expanded={open} onClick={toggle}>
            {open ? "Less" : `All ${all.length}`} <ChevronDown size={13} aria-hidden="true" style={{ transform: open ? "rotate(180deg)" : undefined }} />
          </button>
        ) : null}
      </div>
      {open && (
        <div className="links-strip__groups">
          {groups.map((g) => (
            <div key={g.id} className="links-strip__group">
              <span className="links-strip__name">{g.name}</span>
              <div className="links-strip__links">{g.links.map(chip)}</div>
            </div>
          ))}
        </div>
      )}
    </Glass>
  );
}
