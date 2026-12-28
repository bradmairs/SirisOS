import { useEffect, useRef } from "react";

export type OrbState = "idle" | "listening" | "thinking" | "speaking";

/**
 * The SirisAI core (12.40, was a plain breathing orb): a holographic neural sphere -- nodes on a turning globe,
 * wired to their neighbours, with signals running along the wires -- inside a HUD of rotating segmented rings and
 * a tick scale, all drawn on one canvas in the SirisOS accent colours (read from the theme, so light mode works).
 *
 * - idle: turns slowly and breathes.
 * - listening: the sphere and its glow swell with your voice; a waveform ring follows the microphone.
 * - thinking: spins up, the rings race, signals fire across the network and the core contracts and flares.
 * - speaking: pulses in a speech-like rhythm with ripples going out.
 *
 * Moves are eased between states, so it grows and settles rather than jumping. With reduced motion it's drawn
 * once, still. The button over it keeps the orb's role: tap to talk (or stop).
 */
export function SirisOrb({
  state,
  analyser,
  size = 220,
  onClick,
  label,
}: {
  state: OrbState;
  analyser?: AnalyserNode | null;
  size?: number;
  onClick: () => void;
  label: string;
}) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const live = useRef({ state, analyser });
  live.current = { state, analyser };

  useEffect(() => {
    const el = canvas.current;
    const ctx = el?.getContext?.("2d");
    if (!el || !ctx) return;
    const still = typeof window.matchMedia === "function" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const colours = themeColours(el);
    const net = network(150);
    const pulses: Pulse[] = [];
    const ripples: number[] = [];
    const wave = new Uint8Array(256);
    // Eased values, so a change of state grows into place.
    const ease = { spin: 0.12, scale: 1, glow: 0.5, ring: 1, fire: 0.02, level: 0 };
    let angle = 0.6;
    let tilt = 0.35;
    let last = performance.now();
    let frame = 0;
    let lastRipple = 0;

    const draw = (now: number) => {
      const dt = Math.min(0.05, (now - last) / 1000);
      last = now;
      const t = now / 1000;
      const { state: s, analyser: mic } = live.current;

      // The microphone's level, 0..1, while listening.
      let level = 0;
      let sample: Uint8Array | null = null;
      if (s === "listening" && mic) {
        const buf = (sample = wave.length <= mic.fftSize ? wave : new Uint8Array(mic.fftSize));
        mic.getByteTimeDomainData(buf);
        let sum = 0;
        for (let i = 0; i < buf.length; i++) sum += ((buf[i] - 128) / 128) ** 2;
        level = Math.min(1, Math.sqrt(sum / buf.length) * 4.5);
      }
      const speech = s === "speaking" ? 0.5 + 0.5 * Math.abs(Math.sin(t * 7.3) * Math.sin(t * 2.9 + 1)) : 0;
      const target = {
        idle: { spin: 0.14, scale: 1 + Math.sin(t * 1.3) * 0.025, glow: 0.45 + Math.sin(t * 1.3) * 0.12, ring: 1, fire: 0.015 },
        listening: { spin: 0.22, scale: 1.02 + level * 0.16, glow: 0.6 + level * 0.4, ring: 1.4, fire: 0.03 + level * 0.25 },
        thinking: { spin: 0.9, scale: 0.93 + Math.abs(Math.sin(t * 3.1)) * 0.09, glow: 0.7 + Math.sin(t * 6.2) * 0.15, ring: 3.2, fire: 0.5 },
        speaking: { spin: 0.3, scale: 1 + speech * 0.11, glow: 0.55 + speech * 0.45, ring: 1.6, fire: 0.08 + speech * 0.15 },
      }[s];
      const k = Math.min(1, dt * 5);
      for (const key of ["spin", "scale", "glow", "ring", "fire"] as const) ease[key] += (target[key] - ease[key]) * k;
      ease.level += (level - ease.level) * Math.min(1, dt * 12);
      angle += ease.spin * dt;
      tilt = 0.35 + Math.sin(t * 0.21) * 0.18;

      const dpr = Math.min(2, window.devicePixelRatio || 1);
      const px = Math.round(el.clientWidth * dpr) || 400;
      if (el.width !== px) {
        el.width = px;
        el.height = px;
      }
      const w = el.width;
      const c = w / 2;
      ctx.setTransform(1, 0, 0, 1, 0, 0);
      ctx.clearRect(0, 0, w, w);
      ctx.globalCompositeOperation = "lighter";

      const R = w * 0.29 * ease.scale; // the sphere's radius

      // Core glow.
      const core = ctx.createRadialGradient(c, c, 0, c, c, R * 1.5);
      core.addColorStop(0, rgba(colours.light, 0.55 * ease.glow + 0.15));
      core.addColorStop(0.25, rgba(colours.accent, 0.35 * ease.glow));
      core.addColorStop(0.7, rgba(colours.strong, 0.08 * ease.glow));
      core.addColorStop(1, rgba(colours.strong, 0));
      ctx.fillStyle = core;
      ctx.beginPath();
      ctx.arc(c, c, R * 1.5, 0, Math.PI * 2);
      ctx.fill();

      // The neural sphere: rotate, project, draw back to front (faint at the back).
      const ca = Math.cos(angle), sa = Math.sin(angle), ct = Math.cos(tilt), st = Math.sin(tilt);
      const P = net.nodes.map(([x, y, z]) => {
        const x1 = x * ca + z * sa;
        const z1 = -x * sa + z * ca;
        const y1 = y * ct - z1 * st;
        const z2 = y * st + z1 * ct;
        const persp = 1 / (1.9 - z2 * 0.55);
        return { x: c + x1 * R * persp * 1.3, y: c + y1 * R * persp * 1.3, z: z2 };
      });
      ctx.lineWidth = Math.max(0.6, w / 520);
      for (const [a, b] of net.edges) {
        const depth = (P[a].z + P[b].z) / 2;
        const alpha = 0.06 + (depth + 1) * 0.16 * (0.6 + ease.glow * 0.6);
        ctx.strokeStyle = rgba(colours.accent, alpha);
        ctx.beginPath();
        ctx.moveTo(P[a].x, P[a].y);
        ctx.lineTo(P[b].x, P[b].y);
        ctx.stroke();
      }
      for (let i = 0; i < P.length; i++) {
        const p = P[i];
        const front = (p.z + 1) / 2;
        const r = (w / 260) * (0.5 + front) * (1 + ease.level * 0.6);
        ctx.fillStyle = rgba(i % 7 === 0 ? colours.second : colours.light, 0.25 + front * 0.7);
        ctx.beginPath();
        ctx.arc(p.x, p.y, r, 0, Math.PI * 2);
        ctx.fill();
      }

      // Signals running along the wires.
      if (!still && Math.random() < ease.fire) {
        for (let n = 0; n < 1 + Math.floor(ease.fire * 4); n++) {
          pulses.push({ edge: (Math.random() * net.edges.length) | 0, at: 0, speed: 1.2 + Math.random() * 1.8 });
        }
      }
      for (let i = pulses.length - 1; i >= 0; i--) {
        const pulse = pulses[i];
        pulse.at += pulse.speed * dt;
        if (pulse.at >= 1) {
          // Carry on to a neighbour now and then, so a thought travels.
          const [, b] = net.edges[pulse.edge];
          const next = net.from[b];
          if (next.length && Math.random() < 0.55 && pulses.length < 90) pulses[i] = { edge: next[(Math.random() * next.length) | 0], at: 0, speed: pulse.speed };
          else pulses.splice(i, 1);
          continue;
        }
        const [a, b] = net.edges[pulse.edge];
        const x = P[a].x + (P[b].x - P[a].x) * pulse.at;
        const y = P[a].y + (P[b].y - P[a].y) * pulse.at;
        const glow = ctx.createRadialGradient(x, y, 0, x, y, w / 55);
        glow.addColorStop(0, rgba(colours.second, 0.95));
        glow.addColorStop(1, rgba(colours.second, 0));
        ctx.fillStyle = glow;
        ctx.beginPath();
        ctx.arc(x, y, w / 55, 0, Math.PI * 2);
        ctx.fill();
      }

      // Two tilted orbits round the sphere, each with a bright point travelling on it.
      for (const [i, orbit] of [[0, 0.32], [1, -0.55]] as const) {
        const rx = R * (1.42 + i * 0.12);
        const ry = rx * (0.22 + 0.06 * Math.sin(t * 0.4 + i));
        const rot = orbit + Math.sin(t * 0.17 + i * 2) * 0.15;
        ctx.strokeStyle = rgba(i ? colours.second : colours.accent, 0.18 + ease.glow * 0.18);
        ctx.lineWidth = w / 380;
        ctx.beginPath();
        ctx.ellipse(c, c, rx, ry, rot, 0, Math.PI * 2);
        ctx.stroke();
        const a = t * (0.7 + ease.spin * 1.6) * (i ? -1 : 1) + i * 2;
        const ox = Math.cos(a) * rx, oy = Math.sin(a) * ry;
        const x = c + ox * Math.cos(rot) - oy * Math.sin(rot);
        const y = c + ox * Math.sin(rot) + oy * Math.cos(rot);
        const dot = ctx.createRadialGradient(x, y, 0, x, y, w / 45);
        dot.addColorStop(0, rgba(colours.light, 0.95));
        dot.addColorStop(1, rgba(i ? colours.second : colours.accent, 0));
        ctx.fillStyle = dot;
        ctx.beginPath();
        ctx.arc(x, y, w / 45, 0, Math.PI * 2);
        ctx.fill();
      }

      // The bright centre.
      const heart = ctx.createRadialGradient(c, c, 0, c, c, R * 0.35);
      heart.addColorStop(0, rgba(colours.light, 0.5 + ease.glow * 0.4));
      heart.addColorStop(1, rgba(colours.accent, 0));
      ctx.fillStyle = heart;
      ctx.beginPath();
      ctx.arc(c, c, R * 0.35, 0, Math.PI * 2);
      ctx.fill();

      // HUD rings: a tick scale, segmented arcs turning both ways, a scanning arc.
      ctx.lineCap = "round";
      const spinRing = t * 0.25 * ease.ring;
      ticks(ctx, c, w * 0.465, 72, -spinRing * 0.4, rgba(colours.accent, 0.28), w / 95);
      arcs(ctx, c, w * 0.43, [[0, 0.9], [1.1, 1.6], [1.8, 3.2], [3.5, 3.9], [4.2, 5.8]], spinRing, rgba(colours.accent, 0.55), w / 210);
      arcs(ctx, c, w * 0.395, [[0, 0.35], [0.6, 2.4], [3.1, 3.4], [3.7, 5.6]], -spinRing * 1.6, rgba(colours.strong, 0.6), w / 120);
      arcs(ctx, c, w * 0.365, [[0, 0.5 + ease.glow * 0.6]], spinRing * 3, rgba(colours.light, 0.75), w / 160);
      ctx.setLineDash([w / 160, w / 90]);
      ctx.strokeStyle = rgba(colours.accent, 0.22);
      ctx.lineWidth = w / 400;
      ctx.beginPath();
      ctx.arc(c, c, w * 0.345, 0, Math.PI * 2);
      ctx.stroke();
      ctx.setLineDash([]);

      // Listening: the voice as a ring.
      if (sample) {
        const buf = sample;
        ctx.strokeStyle = rgba(colours.second, 0.85);
        ctx.lineWidth = w / 170;
        ctx.beginPath();
        for (let i = 0; i <= buf.length; i++) {
          const v = (buf[i % buf.length] - 128) / 128;
          const a = (i / buf.length) * Math.PI * 2;
          const r = w * 0.37 + v * w * 0.09;
          const x = c + Math.cos(a) * r, y = c + Math.sin(a) * r;
          if (i === 0) ctx.moveTo(x, y);
          else ctx.lineTo(x, y);
        }
        ctx.stroke();
      }

      // Speaking (and the start of thinking): ripples going out.
      if (!still && (s === "speaking" || s === "thinking") && t - lastRipple > (s === "speaking" ? 0.45 : 0.9)) {
        ripples.push(0);
        lastRipple = t;
      }
      for (let i = ripples.length - 1; i >= 0; i--) {
        ripples[i] += dt * 0.8;
        if (ripples[i] >= 1) {
          ripples.splice(i, 1);
          continue;
        }
        ctx.strokeStyle = rgba(s === "speaking" ? colours.accent : colours.second, 0.45 * (1 - ripples[i]));
        ctx.lineWidth = w / 300;
        ctx.beginPath();
        ctx.arc(c, c, R * (1 + ripples[i] * 1.1), 0, Math.PI * 2);
        ctx.stroke();
      }
      ctx.globalCompositeOperation = "source-over";
      if (!still) frame = requestAnimationFrame(draw);
    };
    frame = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(frame);
  }, []);

  return (
    <div className={`orb-wrap orb-wrap--${state}`} style={{ width: size, height: size }}>
      {/* Square from the start: a canvas is 2:1 until something is drawn on it, which a busy phone does late. */}
      <canvas ref={canvas} className="orb-core" width={400} height={400} aria-hidden="true" />
      <button type="button" className={`orb orb--${state}`} onClick={onClick} aria-label={label} aria-pressed={state === "listening"} />
    </div>
  );
}

type RGB = [number, number, number];
type Pulse = { edge: number; at: number; speed: number };

function rgba([r, g, b]: RGB, a: number): string {
  return `rgba(${r}, ${g}, ${b}, ${Math.max(0, Math.min(1, a)).toFixed(3)})`;
}

/** SirisOS's own accent colours, from the theme (ice blue and mint in dark mode). */
function themeColours(el: Element): { accent: RGB; strong: RGB; second: RGB; light: RGB } {
  const css = typeof getComputedStyle === "function" ? getComputedStyle(el) : null;
  const read = (name: string, fallback: RGB): RGB => parse(css?.getPropertyValue(name).trim() ?? "") ?? fallback;
  const accent = read("--accent", [95, 211, 255]);
  return {
    accent,
    strong: read("--accent-strong", [38, 169, 224]),
    second: read("--accent-2", [138, 245, 200]),
    light: accent.map((v) => Math.round(v + (255 - v) * 0.6)) as RGB,
  };
}

function parse(value: string): RGB | null {
  const hex = /^#([0-9a-f]{6})$/i.exec(value);
  if (hex) return [0, 2, 4].map((i) => parseInt(hex[1].slice(i, i + 2), 16)) as RGB;
  const rgb = /rgba?\(\s*(\d+)[ ,]+(\d+)[ ,]+(\d+)/i.exec(value);
  return rgb ? [Number(rgb[1]), Number(rgb[2]), Number(rgb[3])] : null;
}

/** Points spread evenly over a sphere (a Fibonacci lattice, slightly jittered), each wired to its nearest few. */
function network(count: number): { nodes: [number, number, number][]; edges: [number, number][]; from: number[][] } {
  const nodes: [number, number, number][] = [];
  const golden = Math.PI * (3 - Math.sqrt(5));
  let seed = 7;
  const rand = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
  for (let i = 0; i < count; i++) {
    const y = 1 - (i / (count - 1)) * 2;
    const r = Math.sqrt(1 - y * y);
    const a = i * golden + rand() * 0.3;
    const depth = 0.82 + rand() * 0.18; // some nodes sit inside the shell: it reads as a volume, not a ball
    nodes.push([Math.cos(a) * r * depth, y * depth, Math.sin(a) * r * depth]);
  }
  const edges: [number, number][] = [];
  const seen = new Set<string>();
  const from: number[][] = nodes.map(() => []);
  nodes.forEach((p, i) => {
    const near = nodes
      .map((q, j) => [j, (p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2 + (p[2] - q[2]) ** 2] as const)
      .filter(([j]) => j !== i)
      .sort((a, b) => a[1] - b[1])
      .slice(0, 3);
    for (const [j] of near) {
      const key = i < j ? `${i}-${j}` : `${j}-${i}`;
      if (seen.has(key)) continue;
      seen.add(key);
      from[i].push(edges.length);
      edges.push([i, j]);
      from[j].push(edges.length);
      edges.push([j, i]);
    }
  });
  return { nodes, edges, from };
}

function arcs(ctx: CanvasRenderingContext2D, c: number, r: number, spans: [number, number][], turn: number, colour: string, width: number) {
  ctx.strokeStyle = colour;
  ctx.lineWidth = width;
  for (const [a, b] of spans) {
    ctx.beginPath();
    ctx.arc(c, c, r, a + turn, b + turn);
    ctx.stroke();
  }
}

function ticks(ctx: CanvasRenderingContext2D, c: number, r: number, count: number, turn: number, colour: string, length: number) {
  ctx.strokeStyle = colour;
  ctx.lineWidth = Math.max(1, length / 5);
  ctx.beginPath();
  for (let i = 0; i < count; i++) {
    const a = (i / count) * Math.PI * 2 + turn;
    const l = i % 6 === 0 ? length * 1.8 : length;
    ctx.moveTo(c + Math.cos(a) * r, c + Math.sin(a) * r);
    ctx.lineTo(c + Math.cos(a) * (r - l), c + Math.sin(a) * (r - l));
  }
  ctx.stroke();
}
