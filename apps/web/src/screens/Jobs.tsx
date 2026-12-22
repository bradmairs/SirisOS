import { List } from "../components/List";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { AlertTriangle, CheckCircle2, CircleDashed, CirclePause, Clock, Database, Timer } from "lucide-react";
import { useResource } from "../api/resource";
import { ago, jobsApi, type Job } from "../api/jobs";
import { Glass } from "../components/Glass";
import { PageHead } from "../components/PageHead";
import { NotificationLog } from "./SmartCards";

/** 12.7: everything SirisOS does in the background, and how fresh the data from outside is. */

const STATE: Record<Job["state"], { label: string; Icon: typeof CheckCircle2; cls: string }> = {
  ok: { label: "Running fine", Icon: CheckCircle2, cls: "job--ok" },
  failing: { label: "Failing", Icon: AlertTriangle, cls: "job--bad" },
  stale: { label: "Stopped running", Icon: CirclePause, cls: "job--bad" },
  waiting: { label: "Not run yet", Icon: CircleDashed, cls: "job--idle" },
  off: { label: "Turned off", Icon: CircleDashed, cls: "job--idle" },
};
const every = (s: number) => (s < 120 ? `every ${s} s` : s < 7200 ? `every ${Math.round(s / 60)} min` : `every ${Math.round(s / 3600)} h`);

export function JobsScreen() {
  useEffect(() => { document.title = "Background jobs · SirisOS"; }, []);
  const res = useResource("jobs:overview", () => jobsApi.overview(), { staleMs: 30_000 });
  const [open, setOpen] = useState<string | null>(null);
  const [asking, setAsking] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function turn(j: Job, on: boolean) {
    setBusy(true);
    setError(null);
    try { res.mutate(await jobsApi.switch(j.id, on)); setAsking(null); }
    catch (e) { setError(e instanceof Error ? e.message : "That didn't work."); }
    finally { setBusy(false); }
  }
  const d = res.data;
  useEffect(() => { const t = window.setInterval(() => void res.reload(true), 30_000); return () => window.clearInterval(t); }, []);  // eslint-disable-line react-hooks/exhaustive-deps
  const top = (d?.jobs ?? []).filter((j) => !j.parent);
  return (
    <>
      <PageHead eyebrow={d ? (d.problems ? `${d.problems} need${d.problems === 1 ? "s" : ""} a look` : "All running fine") : "Background"} title="Background jobs" back="/status" />
      {res.error && !d && <div className="error-banner" role="alert">{res.error}</div>}
      <div className="stack" style={{ marginTop: 16 }}>
        {d && d.feeds.length > 0 && (
          <Glass as="section" className="widget" aria-label="Data coming in">
            <header className="widget__head"><Database aria-hidden="true" /><span>Data coming in</span></header>
            <List className="items">
              {d.feeds.map((f) => (
                <li key={f.id}>
                  <Link to={f.url} className="item item--button" style={{ textDecoration: "none", color: "inherit" }}>
                    <span className={`job-dot ${f.stale ? "job--bad" : "job--ok"}`} aria-hidden="true" />
                    <span className="item__text">
                      <span className="item__title">{f.label}</span>
                      <span className="item__subtitle">{f.what}: {ago(f.at)}{f.stale && f.stale_after_hours ? ` (expected within ${f.stale_after_hours >= 48 ? `${Math.round(f.stale_after_hours / 24)} days` : `${f.stale_after_hours} hours`})` : ""}</span>
                    </span>
                  </Link>
                </li>
              ))}
            </List>
          </Glass>
        )}
        {d && (
          <Glass as="section" className="widget" aria-label="Jobs">
            <header className="widget__head"><Timer aria-hidden="true" /><span>Jobs</span></header>
            <p className="muted" style={{ margin: "0 0 6px", fontSize: 13 }}>Tap one for details, or to turn it off.</p>
            <List className="items">
              {top.map((j) => [j, ...d.jobs.filter((c) => c.parent === j.id)]).flat().map((j) => {
                const s = STATE[j.state];
                return (
                  <li key={j.id} className={j.parent ? "job--child" : undefined}>
                    <button type="button" className="item item--button" aria-expanded={open === j.id} onClick={() => setOpen(open === j.id ? null : j.id)}>
                      <s.Icon size={18} className={s.cls} aria-label={s.label} />
                      <span className="item__text">
                        <span className="item__title">{j.label}</span>
                        <span className="item__subtitle">{s.label}{j.last_run ? ` · ran ${ago(j.last_run)}` : ""}{j.detail && j.state === "ok" ? ` · ${j.detail}` : ""}
                          {j.state === "failing" && j.last_error?.error ? ` · ${j.last_error.error}` : ""}</span>
                      </span>
                    </button>
                    {open === j.id && (
                      <div className="job-detail">
                        {j.can_switch && !j.parent_off && (
                          <div className="row row--between" style={{ gap: 12, alignItems: "center" }}>
                            <span><b>{j.turned_off ? "Off" : "On"}</b>{j.turned_off ? `, since ${ago(j.turned_off)}` : ""}</span>
                            <button type="button" role="switch" aria-checked={!j.turned_off} aria-label={`Run ${j.label}`} disabled={busy}
                              className={`toggle ${j.turned_off ? "" : "toggle--on"}`}
                              onClick={() => (j.turned_off || !j.warning ? void turn(j, !!j.turned_off) : setAsking(j.id))}><span className="toggle__knob" aria-hidden="true" /></button>
                          </div>
                        )}
                        {j.parent_off && <p className="muted" style={{ margin: 0 }}>Off because {d.jobs.find((p) => p.id === j.parent)?.label ?? "the job it's part of"} is off.</p>}
                        {asking === j.id && (
                          <div role="group" aria-label={`Turn off ${j.label}?`}>
                            <p style={{ margin: "0 0 6px" }}>{j.warning}</p>
                            <span className="row" style={{ gap: 8 }}>
                              <button type="button" className="button button--small button--danger" disabled={busy} onClick={() => turn(j, false)}>Turn it off</button>
                              <button type="button" className="button button--small" disabled={busy} onClick={() => setAsking(null)}>Keep it on</button>
                            </span>
                          </div>
                        )}
                        {error && <p role="alert" className="tone-critical" style={{ margin: 0 }}>{error}</p>}
                        <p style={{ margin: 0 }}>{j.what}</p>
                        <p className="muted" style={{ margin: 0 }}><Clock size={12} aria-hidden="true" /> Runs {every(j.every_s)}.{j.runs ? ` ${j.runs} runs, ${j.failures ?? 0} failed.` : ""}{j.seconds != null ? ` Last took ${j.seconds} s.` : ""}</p>
                        {j.last_ok && <p className="muted" style={{ margin: 0 }}>Last worked {ago(j.last_ok)}.</p>}
                        {j.last_error && <p style={{ margin: 0 }}><b>Last error</b> ({ago(j.last_error.at)}): {j.last_error.error}</p>}
                        {j.state === "stale" && <p style={{ margin: 0 }}>It hasn't run for over three times its interval, so its loop has probably stopped. <b>Update now</b> or a restart on Status starts it again.</p>}
                      </div>
                    )}
                  </li>
                );
              })}
            </List>
          </Glass>
        )}
        <NotificationLog />
      </div>
    </>
  );
}
