import { useEffect, useState } from "react";
import { BellOff, BellRing, KeyRound, Send } from "lucide-react";
import { push, smart, type Digest, type KindMode, type Phones, type Smart, type SmartKind } from "../api/push";
import { inNativeApp, openAppSettings } from "../api/nativeApp";
import { Glass } from "./Glass";
import { List } from "./List";

const ago = (iso: string) => {
  const mins = Math.round((Date.now() - new Date(iso).getTime()) / 60_000);
  return mins < 60 ? `${Math.max(mins, 1)} min ago` : mins < 48 * 60 ? `${Math.round(mins / 60)} h ago` : `${Math.round(mins / 1440)} days ago`;
};
const says = (e: unknown) => (e instanceof Error ? e.message : String(e));

/** 12.55: notifications come from the SirisOS iPhone app. Which phones have them on, whether they're instant, a real test,
 * and Apple's push key. (Web push is archived; what's sent and when, below, is the same as before.) */
export function NotificationSettings() {
  const [d, setD] = useState<Phones | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [note, setNote] = useState<{ ok: boolean; text: string } | null>(null);
  const [keying, setKeying] = useState(false);
  useEffect(() => { push.phones().then(setD).catch((e) => setNote({ ok: false, text: says(e) })); }, []);
  const ready = !!d && Array.isArray(d.phones);

  async function test(device: string) {
    setBusy(device);
    setNote(null);
    try {
      const r = await push.test(device);
      setD(r);
      setNote({ ok: r.sent, text: r.detail });
    } catch (e) { setNote({ ok: false, text: says(e) }); } finally { setBusy(null); }
  }

  return (
    <Glass as="section" className="widget notify" aria-label="Notifications">
      <header className="widget__head">
        {ready && d.phones.length ? <BellRing aria-hidden="true" /> : <BellOff aria-hidden="true" />}
        <span>Notifications on your iPhone</span>
      </header>
      {!ready && !note && <p className="muted" style={{ margin: 0 }}>Checking…</p>}
      {ready && d.phones.length === 0 && (
        <p style={{ margin: 0 }}>
          No iPhone has them on. {inNativeApp() ? "Turn them on in this app's settings." : "Open this page in the SirisOS app on your iPhone to turn them on."}
          {d.browsers > 0 && " Until then, the browsers you set up before still get them."}
        </p>
      )}
      {ready && d.phones.length > 0 && (
        <List className="items" aria-label="iPhones getting notifications">
          {d.phones.map((p) => (
            <li key={p.device} className="item">
              <span className={`item__dot ${p.last_error ? "dot-critical" : p.instant ? "dot-good" : "dot-warning"}`} aria-hidden="true" />
              <span className="item__text">
                <span className="item__title">{p.label}</span>
                <span className="item__subtitle career-wrap">
                  {p.last_error ?? (p.instant ? `Instant, through Apple${p.last_ok ? ` · last one ${ago(p.last_ok)}` : ""}`
                    : d.key.on ? "Open the SirisOS app on it once, so they can come through Apple"
                    : `When the app checks${p.last_collected ? ` · last checked ${ago(p.last_collected)}` : ""}`)}
                </span>
              </span>
              <button type="button" className="button button--small" disabled={busy !== null} onClick={() => void test(p.device)} aria-label={`Send a test to ${p.label}`}>
                <Send size={15} aria-hidden="true" /> {busy === p.device ? "Sending…" : "Test"}</button>
            </li>
          ))}
        </List>
      )}
      {ready && inNativeApp() && (
        <button type="button" className="button button--small" style={{ alignSelf: "flex-start" }} onClick={() => void openAppSettings().then((ok) => {
          if (!ok) setNote({ ok: false, text: "Hold the SirisOS icon on your Home Screen, tap SETSTRA and settings, then Settings. (Update the app to open them from here.)" });
        })}>This iPhone's settings</button>
      )}
      {note && <p className={note.ok ? "tone-good" : "tone-critical"} role="status" style={{ margin: 0, fontSize: 14 }}>{note.text}</p>}
      {ready && (d.key.on && !keying
        ? <button type="button" className="show-more" onClick={() => setKeying(true)}>Change Apple's push key</button>
        : <AppleKey on={d.key.on} onSaved={(next) => { setD(next); setKeying(false); setNote({ ok: true, text: "Key saved. Send a test to check it." }); }} />)}
      <DigestSettings />
      <SmartSettings />
    </Glass>
  );
}

/** Apple's push key, so notifications arrive the moment SirisOS sends them. */
function AppleKey({ on, onSaved }: { on: boolean; onSaved: (d: Phones) => void }) {
  const [p8, setP8] = useState("");
  const [file, setFile] = useState("");
  const [keyId, setKeyId] = useState("");
  const [team, setTeam] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function pick(f: File | undefined) {
    if (!f) return;
    setError(null);
    const text = await f.text().catch(() => "");
    if (!text.includes("BEGIN PRIVATE KEY")) {
      setP8("");
      setFile("");
      setError(text ? `${f.name} isn't an Apple .p8 key file.` : `${f.name} couldn't be read. If it's in iCloud, download it first.`);
      return;
    }
    setP8(text);
    setFile(f.name);
    const id = /AuthKey_([A-Z0-9]{10})/i.exec(f.name)?.[1];  // Apple names the file after the key
    if (id) setKeyId(id.toUpperCase());
  }
  async function save() {
    setBusy(true);
    setError(null);
    try { onSaved(await push.saveKey(p8, keyId, team)); } catch (e) { setError(says(e)); } finally { setBusy(false); }
  }
  return (
    <section aria-label="Apple's push key" className="stack" style={{ gap: 8 }}>
      <h3 className="maint__h" style={{ margin: "6px 0 0" }}><KeyRound size={15} aria-hidden="true" /> {on ? "Change Apple's push key" : "Make them instant"}</h3>
      <p className="muted" style={{ margin: 0, fontSize: 13 }}>
        {on ? "" : "Without a key, the app collects notifications when iOS lets it, often an hour late. "}
        At <a href="https://developer.apple.com/account/resources/authkeys/list" target="_blank" rel="noreferrer">developer.apple.com → Keys</a>, add a key with
        Apple Push Notifications service ticked (Sandbox &amp; Production) and download its .p8 file. The Team ID is under Membership details.
        The key stays on your server.
      </p>
      <label className="button button--small" style={{ alignSelf: "flex-start" }}>
        {file || "Choose the .p8 file"}
        {/* No accept: Macs and iPhones have no type for .p8, so a filter greys the key out (12.72.2). */}
        <input type="file" className="sr-only" aria-label="The .p8 file" onChange={(e) => void pick(e.target.files?.[0])} />
      </label>
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        <input className="field" style={{ width: 150 }} value={keyId} onChange={(e) => setKeyId(e.target.value)} placeholder="Key ID" aria-label="Key ID" autoCapitalize="characters" autoCorrect="off" maxLength={12} />
        <input className="field" style={{ width: 150 }} value={team} onChange={(e) => setTeam(e.target.value)} placeholder="Team ID" aria-label="Team ID" autoCapitalize="characters" autoCorrect="off" maxLength={12} />
        <button type="button" className="button button--small button--primary" disabled={busy || !p8 || !keyId.trim() || !team.trim()} onClick={() => void save()}>{busy ? "Saving…" : "Save the key"}</button>
      </div>
      {error && <p className="tone-critical" role="alert" style={{ margin: 0, fontSize: 14 }}>{error}</p>}
    </section>
  );
}

/** 10.2: what can wait comes together in a morning and evening roundup. */
function DigestSettings() {
  const [d, setD] = useState<Digest | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { push.digest().then(setD).catch(() => setD(null)); }, []);
  if (!d || !Array.isArray(d.times)) return null;
  const save = async (c: { on?: boolean; times?: string[] }) => {
    setError(null);
    try { setD(await push.setDigest(c)); } catch (e) { setError(e instanceof Error ? e.message : String(e)); }
  };
  return (
    <section aria-label="Roundup" className="stack" style={{ gap: 6 }}>
      <label className="notify__topic">
        <input type="checkbox" checked={d.on} onChange={() => void save({ on: !d.on })} />
        <span>Bundle what can wait into a morning and evening roundup</span>
      </label>
      {d.on && (
        <>
          <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
            {d.times.map((t, i) => (
              <input key={i} type="time" className="field" aria-label={`Roundup ${i + 1}`} defaultValue={t} style={{ width: "auto" }}
                onBlur={(e) => { if (e.target.value && e.target.value !== t) void save({ times: d.times.map((x, j) => (j === i ? e.target.value : x)) }); }} />
            ))}
          </div>
          <p className="muted" style={{ margin: 0, fontSize: 13 }}>
            Urgent alerts, tasks at their time, money getting tight and bedtime still come straight away.
            {d.waiting ? ` ${d.waiting} waiting for the next roundup.` : ""}
          </p>
        </>
      )}
      {error && <p className="tone-warning" role="status" style={{ margin: 0, fontSize: 13 }}>{error}</p>}
    </section>
  );
}

const MODE_LABEL: Record<KindMode, string> = { auto: "Automatic", normal: "Always", roundup: "Roundup only", off: "Off" };

/** 10.6: what was sent this week, by kind, and a choice for each. */
export function SmartSettings() {
  const [d, setD] = useState<Smart | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { smart.get().then(setD).catch(() => setD(null)); }, []);
  if (!d || !Array.isArray(d.kinds)) return null;
  const save = async (job: () => Promise<Smart>) => {
    setError(null);
    try { setD(await job()); } catch (e) { setError(e instanceof Error ? e.message : String(e)); }
  };
  const setMode = (kind: string, mode: KindMode) => void save(() => smart.setKind(kind, mode));
  const used = (k: SmartKind) => k.pushed + k.opened + k.ignored + k.spared > 0 || k.demoted;
  const week = d.kinds.filter(used);
  const rest = d.kinds.filter((k) => !used(k));
  const groups = d.groups ?? [...new Set(rest.map((k) => k.group ?? OTHER))];
  return (
    <section aria-label="Smarter notifications" className="stack" style={{ gap: 8 }}>
      <label className="notify__topic">
        <input type="checkbox" checked={d.on} onChange={() => void save(() => smart.set({ on: !d.on }))} />
        <span>Smarter notifications</span>
      </label>
      {d.on && (
        <>
          <p className="muted" style={{ margin: 0, fontSize: 13 }}>
            Nothing you've already seen here. While you're using SirisOS, a banner instead of a buzz. One device, the one you used last.
            Quiet while you're asleep or in a meeting, and home things once you're home. Urgent alerts and things at a time you chose still come straight away.
          </p>
          <label style={{ display: "flex", gap: 8, alignItems: "center", fontSize: 14 }}>
            At most
            <input className="field" type="number" min={1} max={30} aria-label="Most notifications a day" defaultValue={d.cap} style={{ width: 70 }}
              onBlur={(e) => { const n = Number(e.target.value); if (n >= 1 && n <= 30 && n !== d.cap) void save(() => smart.set({ cap: n })); }} />
            a day (the rest wait for the roundup)
          </label>
          <p style={{ margin: 0, fontSize: 13 }}>
            <strong>This week:</strong> {d.week.pushed} sent, {d.week.opened} opened, {d.week.spared} spared
            {d.waiting ? `, ${d.waiting} waiting for you to be home or free` : ""}.
          </p>
          {week.length > 0 && <Kinds label="By kind" kinds={week} onMode={setMode} />}
          {rest.length > 0 && (
            <section aria-label="Every notification" className="stack" style={{ gap: 6 }}>
              <h3 className="maint__h" style={{ margin: "6px 0 0" }}>Every notification</h3>
              <p className="muted" style={{ margin: 0, fontSize: 13 }}>
                Everything SirisOS can tell you, before it first comes. Always comes straight away, Roundup only waits for the next one, Off never comes (urgent ones still do).
              </p>
              {groups.map((g) => {
                const kinds = rest.filter((k) => (k.group ?? OTHER) === g);
                const off = kinds.filter((k) => k.mode === "off").length;
                return kinds.length > 0 && (
                  <details key={g} className="notify__group">
                    <summary>{g} <span className="muted">{kinds.length}{off ? `, ${off} off` : ""}</span></summary>
                    <Kinds label={g} kinds={kinds} onMode={setMode} open />
                  </details>
                );
              })}
            </section>
          )}
        </>
      )}
      {error && <p className="tone-warning" role="status" style={{ margin: 0, fontSize: 13 }}>{error}</p>}
    </section>
  );
}

const OTHER = "Everything else";

/** Kinds of notification, each with how it should come. */
function Kinds({ label, kinds, onMode, open }: { label: string; kinds: SmartKind[]; onMode: (kind: string, mode: KindMode) => void; open?: boolean }) {
  return (
    <List className={open ? "items items--wrap" : "items"} aria-label={label} startOpen={open}>
      {kinds.map((k) => (
        <li key={k.kind} className="item">
          <span className="item__text">
            <span className="item__title">{k.label}</span>
            {!open && (
              <span className="item__subtitle">
                {k.pushed} sent · {k.opened} opened{k.spared ? ` · ${k.spared} spared` : ""}
                {k.demoted && k.mode === "auto" ? " · moved to the roundup: you weren't opening these" : ""}
              </span>
            )}
          </span>
          <select className="field" aria-label={`${k.label}: how`} value={k.mode} style={{ width: "auto" }} onChange={(e) => onMode(k.kind, e.target.value as KindMode)}>
            {(Object.keys(MODE_LABEL) as KindMode[]).map((m) => <option key={m} value={m}>{MODE_LABEL[m]}</option>)}
          </select>
        </li>
      ))}
    </List>
  );
}
