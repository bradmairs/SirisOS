import { useEffect, useState } from "react";
import { Gift } from "lucide-react";
import { useResource } from "../api/resource";
import { whatsNew, type WhatsNew } from "../api/updates";
import { Glass } from "../components/Glass";
import { List } from "../components/List";
import { PictureSheet } from "../components/NotePicture";

export function useWhatsNew() {
  return useResource<WhatsNew>("updates:new", () => whatsNew.get(), { staleMs: 60 * 60_000 });
}

export const hasNews = (n: WhatsNew | undefined | null) => Array.isArray(n?.items) && n.items.length > 0;

/** 12.80.0: a screenshot from the release note, with what it shows. Left out if it can't load. */
function Picture({ name, alt }: { name: string; alt: string }) {
  const [src, setSrc] = useState<string | null>(null);
  const [gone, setGone] = useState(false);
  const [big, setBig] = useState(false);
  useEffect(() => {
    let url: string | null = null;
    let off = false;
    whatsNew.picture(name).then((u) => { if (off) URL.revokeObjectURL(u); else { url = u; setSrc(u); } }).catch(() => { if (!off) setGone(true); });
    return () => { off = true; if (url) URL.revokeObjectURL(url); };
  }, [name]);
  if (gone) return null;
  return (
    <figure className="news-picture">
      {src ? <button type="button" aria-label={`Open larger: ${alt || "picture"}`} onClick={() => setBig(true)}><img src={src} alt={alt} onError={() => setGone(true)} /></button> : <div className="skeleton" style={{ height: 160, borderRadius: 14 }} />}
      {alt && <figcaption aria-hidden="true">{alt}</figcaption>}
      {big && src && <PictureSheet src={src} name={alt || "Picture"} onClose={() => setBig(false)} />}
    </figure>
  );
}

/** One version: its headline, and its points and pictures once it's open (so only those load). */
function Version({ v, start }: { v: WhatsNew["items"][number]; start: boolean }) {
  const [open, setOpen] = useState(start);
  const pictures = v.pictures ?? [];
  if (!v.points.length && !pictures.length) return <>{v.headline}</>;
  return (
    <details open={open} onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>{v.headline}</summary>
      {v.points.length > 0 && <ul style={{ margin: "6px 0 0", paddingLeft: 18 }}>{v.points.map((p) => <li key={p}>{p}</li>)}</ul>}
      {open && pictures.map((p) => <Picture key={p.name} name={p.name} alt={p.alt} />)}
    </details>
  );
}

/** Home, after an update (12.75.0): what arrived since you last looked, until "Got it". The newest with a picture is
 * open (12.80.0); the rest open with a tap. */
export function WhatsNewCard() {
  const res = useWhatsNew();
  const n = res.data;
  if (!n || !hasNews(n)) return null;
  const first = (n.items.find((v) => v.pictures?.length) ?? (n.items.length === 1 ? n.items[0] : undefined))?.version;
  return (
    <Glass as="section" data-feature-skip className="widget" aria-label="What's new">
      <header className="widget__head"><Gift aria-hidden="true" /><span>What's new</span><span className="widget__source">SirisOS {n.version}</span></header>
      <List className="stack" style={{ gap: 8, margin: 0, padding: 0, listStyle: "none", fontSize: 14 }}>
        {n.items.map((v) => (
          <li key={v.version}><Version v={v} start={v.version === first} /></li>
        ))}
      </List>
      <button type="button" className="button button--small" style={{ alignSelf: "flex-start" }} onClick={() => {
        res.mutate({ ...n, items: [] });
        void whatsNew.seen().catch(() => res.mutate(n));
      }}>Got it</button>
    </Glass>
  );
}
