import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { HardHat } from "lucide-react";
import { siteVisit } from "../api/everyday";
import { useResource } from "../api/resource";
import { Glass } from "./Glass";

function Thumb({ visit, id }: { visit: string; id: string }) {
  const [src, setSrc] = useState<string | null>(null);
  useEffect(() => {
    let url: string | null = null;
    siteVisit.photoUrl(visit, id).then((u) => { url = u; setSrc(u); }).catch(() => undefined);
    return () => { if (url) URL.revokeObjectURL(url); };
  }, [visit, id]);
  return src ? <img src={src} alt="Site photo" /> : <div className="skeleton" style={{ aspectRatio: "1", borderRadius: 10 }} />;
}

/** 12.18: a project's site visits, with their photos. */
export function ProjectVisits({ project }: { project: string }) {
  const res = useResource(`site-visits:${project}`, () => siteVisit.forProject(project), { staleMs: 60_000 });
  const visits = res.data?.visits ?? [];
  if (!visits.length) return null;
  return (
    <Glass as="section" className="widget" style={{ minHeight: 0, marginTop: 16 }} aria-label="Site visits">
      <header className="widget__head"><HardHat aria-hidden="true" /><span>Site visits</span><Link to="/site-visit" className="widget__source">New</Link></header>
      {visits.map((v) => (
        <div key={v.id} className="stack" style={{ gap: 6 }}>
          <strong>{new Date(v.started).toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short", year: "numeric" })}{v.where ? ` · ${v.where}` : ""}</strong>
          {v.filed && <span className="muted" style={{ fontSize: 13 }}>In Siris: {v.filed}</span>}
          {v.photos.length > 0 && <div className="site-photos">{v.photos.map((p) => <Thumb key={p.id} visit={v.id} id={p.id} />)}</div>}
        </div>
      ))}
    </Glass>
  );
}
