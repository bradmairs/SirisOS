import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { CloudSun, ListTodo, MoonStar, Zap } from "lucide-react";
import { Glass } from "../components/Glass";
import { SirisStar } from "../components/SirisStar";
import { health } from "../api/health";
import { localDay } from "../api/day";
import { power, watts, type Power } from "../api/power";
import { useResource } from "../api/resource";
import type { Hud, SirisWidgets } from "../api/types";
import { useTasks } from "./Tasks";

/** The core (NEXT_VERSION): readiness, battery and strain as three rings round a glass centre, at the top of Home. */

/** Degrees clockwise from the top to a point on a circle round 150,150. */
function at(r: number, deg: number): string {
  const a = ((deg - 90) * Math.PI) / 180;
  return `${(150 + r * Math.cos(a)).toFixed(2)} ${(150 + r * Math.sin(a)).toFixed(2)}`;
}
const TICKS = Array.from({ length: 72 }, (_, i) => `M${at(131, i * 5)}L${at(i % 6 ? 135 : 139, i * 5)}`).join("");
const OUTER = [0, 120, 240].map((d) => `M${at(152, d)}A152 152 0 0 1 ${at(152, d + 40)}`).join("");
/** A little more than the 300 of the drawing, so the outermost arcs (radius 152) aren't cut off. */
const BOX = "-6 -6 312 312";

function Ring({ r, width, color, value }: { r: number; width: number; color: string; value: number | null }) {
  const length = 2 * Math.PI * r;
  const v = value == null ? 0 : Math.max(0, Math.min(1, value));
  const arc = { cx: 150, cy: 150, r, fill: "none", strokeLinecap: "round" as const, transform: "rotate(-90 150 150)", strokeDasharray: `${v * length} ${length}` };
  return (
    <>
      <circle cx={150} cy={150} r={r} fill="none" stroke={color} strokeOpacity={0.14} strokeWidth={width} />
      {v > 0 && <circle {...arc} stroke={color} strokeOpacity={0.22} strokeWidth={width + 7} />}
      {v > 0 && <circle {...arc} stroke={color} strokeWidth={width} />}
      {v > 0 && <circle {...arc} stroke="#fff" strokeOpacity={0.5} strokeWidth={Math.max(1, width * 0.14)} r={r + width * 0.24}
        strokeDasharray={`${v * 2 * Math.PI * (r + width * 0.24)} ${2 * Math.PI * (r + width * 0.24)}`} />}
    </>
  );
}

/** Whether it's worth moving: on screen, with the app in front. Each moving part is its own layer that's only turned or
 * faded, so an iPhone's graphics chip does it alone; out of sight it stops. */
function useInView() {
  const ref = useRef<HTMLAnchorElement>(null);
  const [seen, setSeen] = useState(true);
  useEffect(() => {
    const el = ref.current;
    if (!el || typeof IntersectionObserver === "undefined") return undefined;
    const io = new IntersectionObserver(([e]) => setSeen(e.isIntersecting));
    io.observe(el);
    return () => io.disconnect();
  }, []);
  return { ref, seen };
}

function Core({ mine, still }: { mine: boolean; still: boolean }) {
  const res = useResource("health:today", () => health.today(), { staleMs: 15 * 60_000, persist: true });
  const { ref, seen } = useInView();
  const r = mine ? res.data?.readiness : null;
  const e = mine ? res.data?.energy : null;
  const st = mine ? res.data?.strain : null;
  const any = !!(r || e || st);
  const said = [r && `Readiness ${r.score}, ${r.band}${r.without_sleep ? `, ${r.without_sleep.label.toLowerCase()}` : ""}`,
    e && `battery ${Math.round(e.now)}${e.estimated ? ", estimated" : ""}`, st && `strain ${st.today.toFixed(1)}`].filter(Boolean).join("; ");
  return (
    <div className="core-stack">
      <Link ref={ref} to={mine ? "/health" : "/assistant"} className={`core${still || !seen ? " core--still" : ""}`} aria-label={said || (mine ? "Health: no readiness yet" : "SirisAI")}>
        <span className="core__glow" aria-hidden="true" />
        <svg className="core__layer core__ticks" viewBox={BOX} aria-hidden="true"><path d={TICKS} stroke="#7dd3fc" strokeOpacity={0.5} strokeWidth={1.2} /></svg>
        <span className="core__layer core__comets" aria-hidden="true" />
        <svg className="core__layer core__arcs" viewBox={BOX} aria-hidden="true"><path d={OUTER} fill="none" stroke="#38a8e8" strokeWidth={1.6} strokeLinecap="round" /></svg>
        <svg className="core__layer" viewBox={BOX} aria-hidden="true">
          <defs>
            <radialGradient id="core-glass" cx="0.5" cy="0.32" r="0.7">
              <stop offset="0" stopColor="#7dd3fc" stopOpacity={0.55} />
              <stop offset="0.55" stopColor="#1b7fb0" stopOpacity={0.32} />
              <stop offset="1" stopColor="#04202e" stopOpacity={0.75} />
            </radialGradient>
            <radialGradient id="core-shine">
              <stop offset="0" stopColor="#fff" stopOpacity={0.5} />
              <stop offset="1" stopColor="#fff" stopOpacity={0} />
            </radialGradient>
          </defs>
          <Ring r={120} width={11} color="#7dd3fc" value={r ? r.score / 100 : null} />
          <Ring r={103} width={8} color="#38a8e8" value={e ? e.now / 100 : null} />
          <Ring r={89} width={6} color="#c4ecff" value={st ? st.today / 21 : null} />
          <circle cx={150} cy={150} r={74} className="core__base" />
          <circle cx={150} cy={150} r={74} fill="url(#core-glass)" stroke="#bfe8fd" strokeOpacity={0.55} strokeWidth={2} />
          <ellipse cx={150} cy={105} rx={44} ry={20} fill="url(#core-shine)" />
          {any && <text x={150} y={r ? 163 : 158} textAnchor="middle" fontSize={r ? 54 : 40} fontWeight={650} fill="#fff" letterSpacing={-1}>{r ? r.score : "–"}</text>}
          {any && <text x={150} y={189} textAnchor="middle" fontSize={18.5} fontWeight={600} fill="#c4ecff">{r ? "Readiness" : "No score yet"}</text>}
        </svg>
        {!any && <SirisStar className="core__star" aria-hidden="true" />}
      </Link>
      {(e || st) && (
        <p className="core-legend" aria-hidden="true">
          {e && <span><i style={{ background: "#38a8e8" }} />Battery <b>{Math.round(e.now)}</b></span>}
          {st && <span><i className="core-legend__strain" />Strain <b>{st.today.toFixed(1)}</b></span>}
        </p>
      )}
      {r?.without_sleep && <span className="chip tone-warning core-nosleep"><MoonStar size={13} aria-hidden="true" /> {r.without_sleep.label}</span>}
    </div>
  );
}

/** One of the four beside the core. */
function Readout({ to, icon, color, value, label, say }: { to: string; icon: ReactNode; color: string; value: string; label: string; say: string }) {
  return (
    <Glass as={Link} to={to} shape="md" interactive className="readout" aria-label={say}>
      <span className="readout__icon" style={{ color }} aria-hidden="true">{icon}</span>
      <span className="readout__value">{value}</span>
      <span className="readout__label">{label}</span>
    </Glass>
  );
}

const hoursMinutes = (h: number) => { const m = Math.round(h * 60); return `${Math.floor(m / 60)}h ${String(m % 60).padStart(2, "0")}`; };

/** What Power shows: what the whole house draws now, else what's been measured today (and that it's only some devices),
 * else whether power's cheap just now. Never a few plugs passed off as the house. */
export function powerNow(p: Power | null | undefined, energy: SirisWidgets["energy"] | null | undefined): { value: string; label: string; say: string } {
  if (p?.house_watts != null) return { value: watts(p.house_watts), label: "Power", say: `Power: the house is using ${watts(p.house_watts)}` };
  if (p?.configured && p.today_kwh != null) {
    const kwh = `${p.today_kwh >= 10 ? Math.round(p.today_kwh) : p.today_kwh.toFixed(1)} kWh`;
    const n = p.covers?.devices ?? 0;
    if (p.covers?.whole_house) return { value: kwh, label: "Today", say: `Power: ${kwh} today` };
    return { value: kwh, label: n ? `${n} device${n === 1 ? "" : "s"}` : "Today", say: `Power: ${kwh} today${n ? ` on the ${n} device${n === 1 ? "" : "s"} measured` : ""}` };
  }
  if (energy?.configured) return { value: energy.cheap_now ? "Cheap" : "Usual", label: "Power", say: `Power: ${energy.cheap_now ? "cheap now" : "the usual price now"}` };
  return { value: "–", label: "Power", say: "Power: nothing measured yet" };
}

export function HomeCore({ hud, energy, hideMine, still, area }: { hud: Hud | null | undefined; energy: SirisWidgets["energy"] | null | undefined; hideMine: boolean; still: boolean; area?: "work" | "personal" }) {
  const tasks = useTasks();
  const today = useResource("health:today", () => health.today(), { staleMs: 15 * 60_000, persist: true });
  const use = useResource("house:power", () => power.get(), { staleMs: 60_000, refreshMs: 5 * 60_000, persist: true });
  const temp = hud?.weather?.temperature_c;
  const left = tasks.data ? [...tasks.data.groups.overdue, ...tasks.data.groups.today].filter((t) => !area || !t.area || t.area === area).length : null;
  const night = today.data?.sleep;
  const slept = night && night.date === localDay() ? hoursMinutes(night.hours) : null;
  const p = powerNow(use.data, energy);
  return (
    <section className="core-row" aria-label="At a glance">
      <div className="core-side">
        <Readout to="/brief" icon={<CloudSun />} color="#60b8ff" value={temp == null ? "–" : `${Math.round(temp)}°C`} label="Weather"
          say={temp == null ? "Weather: not in yet" : `Weather: ${Math.round(temp)} degrees, ${hud!.weather!.conditions}`} />
        {!hideMine && <Readout to="/tasks" icon={<ListTodo />} color="#5eead4" value={left == null ? "–" : String(left)} label={left === 1 ? "Task left" : "Tasks left"}
          say={left == null ? "Tasks: not in yet" : `${left} task${left === 1 ? "" : "s"} left today`} />}
      </div>
      <Core mine={!hideMine} still={still} />
      <div className="core-side">
        {!hideMine && <Readout to="/health?view=sleep" icon={<MoonStar />} color="#a78bfa" value={slept ?? "–"} label="Sleep"
          say={slept ? `Slept ${slept.replace("h ", " hours ")} minutes` : "Sleep: none recorded last night"} />}
        <Readout to="/house" icon={<Zap />} color="#fbbf24" {...p} />
      </div>
    </section>
  );
}
