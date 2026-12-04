import { Link } from "react-router-dom";
import { ExternalLink, LayoutGrid } from "lucide-react";
import { links as api, type LinkStatus, type LinksDocument } from "../api/links";
import { useResource } from "../api/resource";
import { Glass } from "./Glass";

/** 12.15: your Links at the top of Home on a desktop: each group a row of its links, with whether each is up. */
export function LinksStrip() {
  const docRes = useResource<LinksDocument>("links:doc", () => api.get(), { staleMs: 30_000 });
  const statusRes = useResource<Record<string, LinkStatus>>("links:status", () => api.status(), { refreshMs: 120_000 });
  const groups = (Array.isArray(docRes.data?.groups) ? docRes.data!.groups : []).filter((g) => Array.isArray(g.links) && g.links.length > 0);
  if (!groups.length) return null;
  const status = statusRes.data ?? {};
  return (
    <Glass as="section" className="links-strip" aria-label="Links">
      <header className="widget__head">
        <LayoutGrid aria-hidden="true" /><span>Links</span>
        <Link to="/links" className="widget__more">Edit</Link>
      </header>
      <div className="links-strip__groups">
        {groups.map((g) => (
          <div key={g.id} className="links-strip__group">
            <span className="links-strip__name">{g.name}</span>
            <div className="links-strip__links">
              {g.links.map((l) => {
                const s = status[l.id];
                return (
                  <a key={l.id} href={l.url} target="_blank" rel="noreferrer" className="chip chip--button links-strip__link" title={l.note || l.url}>
                    {s && <span className={`links-strip__dot ${s.up ? "links-strip__dot--up" : "links-strip__dot--down"}`} aria-label={s.up ? "up" : "down"} />}
                    {l.name}
                    <ExternalLink size={11} aria-hidden="true" />
                  </a>
                );
              })}
            </div>
          </div>
        ))}
      </div>
    </Glass>
  );
}
