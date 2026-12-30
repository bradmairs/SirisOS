import { useEffect, useRef, useState } from "react";
import { brain } from "../api/hub";
import { Sheet } from "./Sheet";

const PICTURE = /\.(jpe?g|png|webp|gif|heic|heif)$/i;
const parts = (embed: string) => { const [target, size] = embed.split("|"); return { target: target.split("#")[0].trim(), size: Number(/^\d+/.exec(size?.trim() ?? "")?.[0]) || null }; };

/** An embed (`photo.jpg|260`) that's a picture, not a PDF or another note. */
export const isPicture = (embed: string) => PICTURE.test(parts(embed).target);

// Kept for the session, so opening a note again doesn't fetch its pictures again. The oldest go past KEEP.
const KEEP = 80;
const cache = new Map<string, Promise<string>>();
function load(name: string): Promise<string> {
  let p = cache.get(name);
  if (!p) {
    p = brain.picture(name);
    p.catch(() => cache.delete(name));
    cache.set(name, p);
    if (cache.size > KEEP) {
      const [oldest, url] = cache.entries().next().value!;
      cache.delete(oldest);
      void url.then((u) => URL.revokeObjectURL(u)).catch(() => undefined);
    }
  }
  return p;
}

/** A picture on its own, as large as the screen allows. */
export function PictureSheet({ src, name, onClose }: { src: string; name: string; onClose: () => void }) {
  return (
    <Sheet label={name} onClose={onClose}>
      <div className="row" style={{ gap: 8, justifyContent: "space-between", marginBottom: 8 }}>
        <strong style={{ minWidth: 0, overflowWrap: "anywhere" }}>{name}</strong>
        <button type="button" className="button button--small" style={{ flex: "none" }} onClick={onClose}>Close</button>
      </div>
      <img className="picture-view" src={src} alt={name} />
    </Sheet>
  );
}

/** A picture in a note, fetched as it nears the screen (a note can have dozens). Its name shows if it can't load. */
export function NotePicture({ embed }: { embed: string }) {
  const { target, size } = parts(embed);
  const file = target.split("/").pop()!;
  const name = file.replace(PICTURE, "");
  const ref = useRef<HTMLButtonElement>(null);
  const [near, setNear] = useState(typeof IntersectionObserver === "undefined");
  const [src, setSrc] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  const [big, setBig] = useState(false);
  useEffect(() => {
    if (near || !ref.current) return;
    const io = new IntersectionObserver((es) => { if (es.some((e) => e.isIntersecting)) setNear(true); }, { rootMargin: "600px" });
    io.observe(ref.current);
    return () => io.disconnect();
  }, [near]);
  useEffect(() => {
    if (!near) return;
    let off = false;
    setFailed(false);
    load(target).then((u) => { if (!off) setSrc(u); }).catch(() => { if (!off) setFailed(true); });
    return () => { off = true; };
  }, [near, target]);
  if (failed) return <span className="muted">📎 {file} (couldn't be loaded)</span>;
  return (
    <>
      <button ref={ref} type="button" className="note__picture" style={size ? { ["--w" as string]: `${size}px` } : undefined} disabled={!src}
        aria-label={`Open larger: ${name}`} onClick={() => setBig(true)}>
        {src ? <img src={src} alt={name} onError={() => setFailed(true)} /> : <span className="skeleton" style={{ display: "block", aspectRatio: "9 / 16" }} />}
      </button>
      {big && src && <PictureSheet src={src} name={name} onClose={() => setBig(false)} />}
    </>
  );
}
