import { useEffect } from "react";
import { AlertTriangle, Gauge, MonitorSmartphone, Server } from "lucide-react";
import { ago } from "../api/jobs";
import { useResource } from "../api/resource";
import { upkeep, type SpeedRow } from "../api/upkeep";
import { Glass } from "../components/Glass";
import { List } from "../components/List";
import { PageHead } from "../components/PageHead";
import { sectionFor } from "../components/Sections";

/** 12.64: the slowest screens, what's slow behind them, and errors, over the last week. */

const time = (ms: number) => (ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(1)} s`);
const tone = (ms: number) => (ms >= 2500 ? "tone-critical" : ms >= 1000 ? "tone-warning" : "muted");

function screenLabel(path: string) {
  if (path === "/") return "Home";
  const plain = path.replace("/:id", "");
  const tab = sectionFor(plain)?.tab;
  const name = tab && tab.to === plain ? tab.label : plain.slice(1).replace(/[-/]/g, " ").replace(/^./, (c) => c.toUpperCase());
  return path.endsWith("/:id") ? `${name}: one of them` : name;
}

function compared(r: SpeedRow) {
  if (r.before_ms == null) return "";
  const change = r.average_ms - r.before_ms;
  if (Math.abs(change) < Math.max(50, r.before_ms * 0.2)) return " · about the same as last week";
  return change > 0 ? ` · slower than last week (${time(r.before_ms)})` : ` · faster than last week (${time(r.before_ms)})`;
}

function Rows({ rows, label }: { rows: SpeedRow[]; label: (name: string) => string }) {
  return (
    <List className="items">
      {rows.map((r) => (
        <li key={r.name} className="item">
          <span className="item__text">
            <span className="item__title">{label(r.name)}</span>
            <span className="item__subtitle">{r.count.toLocaleString()} time{r.count === 1 ? "" : "s"} · slowest {time(r.max_ms)}{r.failed ? ` · failed ${r.failed}` : ""}{compared(r)}</span>
          </span>
          <span className={tone(r.average_ms)} style={{ whiteSpace: "nowrap" }}>{time(r.average_ms)}</span>
        </li>
      ))}
    </List>
  );
}

export function SpeedScreen() {
  useEffect(() => { document.title = "Speed · SirisOS"; }, []);
  const { data, error } = useResource("speed:week", () => upkeep.speed(), { refreshMs: 60_000 });
  const slow = data?.screens.filter((s) => s.average_ms >= 1000).length ?? 0;
  return (
    <>
      <PageHead eyebrow="The last 7 days" title="Speed" back="/status" />
      {error && !data && <div className="error-banner" role="alert">{error}</div>}
      {data && (
        <div className="stack" style={{ marginTop: 16 }}>
          <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="This week">
            <header className="widget__head"><Gauge aria-hidden="true" /><span>This week</span></header>
            <p style={{ margin: 0 }}>
              {data.requests === 0 ? "Nothing timed yet." : <>
                {data.screens.length === 0 ? "No screens timed yet." : slow ? `${slow} screen${slow === 1 ? " takes" : "s take"} over a second.` : "Every screen opens in under a second."}{" "}
                {data.errors.length ? `${data.errors.length} kind${data.errors.length === 1 ? "" : "s"} of error.` : "No errors."}</>}
            </p>
            {data.requests > 0 && <p className="muted" style={{ margin: 0, fontSize: 14 }}>
              {data.requests.toLocaleString()} requests, {time(data.average_ms ?? 0)} on average; {Math.round((data.quick_share ?? 0) * 100)}% within 200 ms.</p>}
          </Glass>
          {data.screens.length > 0 && (
            <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="Slowest screens">
              <header className="widget__head"><MonitorSmartphone aria-hidden="true" /><span>Slowest screens</span></header>
              <Rows rows={data.screens} label={screenLabel} />
              <p className="muted" style={{ margin: 0, fontSize: 13 }}>From tapping until everything on it has loaded, on your devices.</p>
            </Glass>
          )}
          {data.errors.length > 0 && (
            <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="Errors">
              <header className="widget__head"><AlertTriangle aria-hidden="true" /><span>Errors</span></header>
              <List className="items">
                {data.errors.map((e) => (
                  <li key={`${e.on}${e.where}${e.what}`} className="item">
                    <span className="item__text">
                      <span className="item__title" style={{ whiteSpace: "normal", overflowWrap: "anywhere" }}>{e.what}</span>
                      <span className="item__subtitle" style={{ overflowWrap: "anywhere" }}>{e.on === "screen" ? screenLabel(e.where) : e.where} · {e.n === 1 ? "once" : `${e.n} times`}, last {ago(e.at)}</span>
                    </span>
                  </li>
                ))}
              </List>
            </Glass>
          )}
          {data.routes.length > 0 && (
            <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="Slowest requests">
              <header className="widget__head"><Server aria-hidden="true" /><span>Slowest requests</span></header>
              <Rows rows={data.routes} label={(n) => n.replace("/api/v1", "")} />
              <p className="muted" style={{ margin: 0, fontSize: 13 }}>What the server took to answer. Some wait on SirisAI, Home Assistant or the internet.</p>
            </Glass>
          )}
        </div>
      )}
    </>
  );
}
