import { Gift } from "lucide-react";
import { useResource } from "../api/resource";
import { whatsNew, type WhatsNew } from "../api/updates";
import { Glass } from "../components/Glass";
import { List } from "../components/List";

export function useWhatsNew() {
  return useResource<WhatsNew>("updates:new", () => whatsNew.get(), { staleMs: 60 * 60_000 });
}

export const hasNews = (n: WhatsNew | undefined | null) => Array.isArray(n?.items) && n.items.length > 0;

/** Home, after an update (NEXT_VERSION): what arrived since you last looked, in a few lines, until "Got it". */
export function WhatsNewCard() {
  const res = useWhatsNew();
  const n = res.data;
  if (!n || !hasNews(n)) return null;
  const one = n.items.length === 1;
  return (
    <Glass as="section" data-feature-skip className="widget" aria-label="What's new">
      <header className="widget__head"><Gift aria-hidden="true" /><span>What's new</span><span className="widget__source">SirisOS {n.version}</span></header>
      <List className="stack" style={{ gap: 8, margin: 0, padding: 0, listStyle: "none", fontSize: 14 }}>
        {n.items.map((v) => (
          <li key={v.version}>
            {v.points.length ? (
              <details open={one}>
                <summary>{v.headline}</summary>
                <ul style={{ margin: "6px 0 0", paddingLeft: 18 }}>{v.points.map((p) => <li key={p}>{p}</li>)}</ul>
              </details>
            ) : v.headline}
          </li>
        ))}
      </List>
      <button type="button" className="button button--small" style={{ alignSelf: "flex-start" }} onClick={() => {
        res.mutate({ ...n, items: [] });
        void whatsNew.seen().catch(() => res.mutate(n));
      }}>Got it</button>
    </Glass>
  );
}
