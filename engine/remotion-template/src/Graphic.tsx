// Draws the data in scene.graphic: charts, loops, pathways, decision algorithms and tables.
// Every SVG text must lie inside the drawing: MedicalScene.tsx checks this and stops the render when one is cut off.
import React from "react";
import { FONT } from "./fonts";

type Axis = { label: string; unit?: string; min?: number; max?: number };
type Series = { name: string; points: [number, number][] };
export type GraphicData =
  | { type: "line_chart" | "loop_chart"; x: Axis; y: Axis; series: Series[]; markers?: { x: number; y: number; label: string }[] }
  | { type: "bar_chart"; y: Axis; bars: { label: string; value: number; error?: number }[]; error_label?: string }
  | { type: "pathway"; steps: { text: string; detail?: string; effect?: "increase" | "decrease"; link?: string }[] }
  | { type: "algorithm"; nodes: { id: string; text: string; kind?: "start" | "decision" | "action" | "alert" }[]; edges: { from: string; to: string; label?: string }[] }
  | { type: "table"; columns: string[]; rows: (string | number)[][] };

export type Theme = { text: string; soft: string; grid: string; surface: string; box: string; accent: string; alert: string; positive: string; series: string[] };
type Draw<K> = { g: Extract<GraphicData, { type: K }>; w: number; h: number; fs: number; t: number; c: Theme };

const clamp = (x: number, a = 0, b = 1) => Math.min(b, Math.max(a, x));
/** 0 to 1 progress of item i of n: everything has arrived by 60% of the scene. */
const stage = (t: number, i: number, n: number) => { const p = clamp((t - 0.06 - (0.42 * i) / Math.max(1, n)) / 0.12); return p * p * (3 - 2 * p); };
const withUnit = (a: Axis) => (a.unit ? `${a.label} (${a.unit})` : a.label);

function ticks(lo: number, hi: number, want: number): number[] {
  const raw = (hi - lo) / Math.max(1, want), mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw * 0.999) ?? 10 * mag;
  const out: number[] = [];
  for (let k = Math.ceil(lo / step - 1e-9); k * step <= hi + step * 1e-6; k++) out.push(Number((k * step).toPrecision(12)));
  return out;
}
function range(a: Axis, values: number[], zero: boolean): [number, number] {
  let lo = Math.min(...values), hi = Math.max(...values);
  if (zero) { lo = Math.min(0, lo); hi = Math.max(0, hi); }
  if (lo === hi) { lo -= 1; hi += 1; }
  const step = (() => { const q = ticks(lo, hi, 5); return q.length > 1 ? q[1] - q[0] : (hi - lo) / 5; })();
  return [a.min ?? Math.floor(lo / step + 1e-9) * step, a.max ?? Math.ceil(hi / step - 1e-9) * step];
}
const show = (v: number) => (Math.abs(v) >= 10000 ? v.toLocaleString("en-US") : String(v)).replace("-", "\u2212");
const DASH = ["", "14 8", "4 7", "20 7 4 7", "9 5", "2 5"];

let ruler: CanvasRenderingContext2D | null = null;
/** Width of a text in the font of the slide, so that labels get the room they need. */
function wide(text: string, size: number, weight = 700): number {
  ruler ??= document.createElement("canvas").getContext("2d");
  if (!ruler) return text.length * size * 0.6;
  ruler.font = `${weight} ${size}px ${FONT}`;
  return ruler.measureText(text).width;
}
/** Break a label at spaces into lines of at most max pixels. */
function lines(text: string, size: number, max: number): string[] {
  const out: string[] = [];
  for (const word of text.split(/\s+/)) {
    const last = out[out.length - 1];
    if (last !== undefined && wide(`${last} ${word}`, size) <= max) out[out.length - 1] = `${last} ${word}`;
    else out.push(word);
  }
  return out;
}

const XYChart: React.FC<Draw<"line_chart" | "loop_chart">> = ({ g, w, h, fs, t, c }) => {
  const all = g.series.flatMap((s) => s.points), marks = g.markers ?? [];
  const [x0, x1] = range(g.x, [...all.map((p) => p[0]), ...marks.map((m) => m.x)], false);
  const [y0, y1] = range(g.y, [...all.map((p) => p[1]), ...marks.map((m) => m.y)], false);
  const gutter = Math.max(...ticks(y0, y1, 5).map((v) => wide(show(v), fs * 0.9, 400)));
  const L = Math.max(fs * 3.6, gutter + fs * 0.7), R = fs * 1.4, B = fs * 3;
  let lx = L, row = 0;
  const legend = g.series.length < 2 ? [] : g.series.map((s) => {
    const need = fs * 2.6 + wide(s.name, fs, 400);
    if (lx > L && lx + need > w) { lx = L; row++; }
    const at = { x: lx, y: fs * (2.3 + 1.5 * row) };
    lx += need + fs * 1.2;
    return at;
  });
  const T = fs * (legend.length ? 3.4 + 1.5 * row : 1.9);
  const X = (v: number) => L + ((v - x0) / (x1 - x0)) * (w - L - R), Y = (v: number) => h - B - ((v - y0) / (y1 - y0)) * (h - T - B);
  const loop = g.type === "loop_chart", p = clamp((t - 0.08) / 0.5);
  const drawn = (pts: [number, number][]) => {
    const q = pts.map(([a, b]) => [X(a), Y(b)]);
    if (loop && pts.length > 2) q.push(q[0]);
    const len = q.slice(1).map((b, i) => Math.hypot(b[0] - q[i][0], b[1] - q[i][1])), total = len.reduce((a, b) => a + b, 0);
    let left = total * p, d = `M${q[0]}`, end = q[0], dir = 0;
    for (let i = 0; i < len.length && left > 0; i++) {
      const k = Math.min(1, left / (len[i] || 1)), a = q[i], b = q[i + 1];
      end = [a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k];
      dir = (Math.atan2(b[1] - a[1], b[0] - a[0]) * 180) / Math.PI;
      d += `L${end}`;
      left -= len[i];
    }
    // On a loop, arrowheads show the direction of time.
    const arrows = loop && p >= 1 ? [0.15, 0.65].map((f) => {
      let s = total * f, i = 0;
      while (i < len.length - 1 && s > len[i]) s -= len[i++];
      const k = s / (len[i] || 1), a = q[i], b = q[i + 1];
      return { x: a[0] + (b[0] - a[0]) * k, y: a[1] + (b[1] - a[1]) * k, r: (Math.atan2(b[1] - a[1], b[0] - a[0]) * 180) / Math.PI };
    }) : [];
    return { d, end, dir, arrows };
  };
  const lw = Math.max(2, fs * 0.15), halo = { stroke: c.surface, strokeWidth: fs * 0.28, paintOrder: "stroke" as const };
  return (
    <svg width={w} height={h} style={{ display: "block" }}>
      {ticks(y0, y1, 5).map((v) => (
        <g key={`y${v}`}>
          <line x1={L} x2={w - R} y1={Y(v)} y2={Y(v)} stroke={c.grid} strokeWidth={Math.max(1, fs * 0.05)} />
          <text x={L - fs * 0.5} y={Y(v) + fs * 0.34} textAnchor="end" fontSize={fs * 0.9} fill={c.soft}>{show(v)}</text>
        </g>
      ))}
      {ticks(x0, x1, Math.max(3, Math.floor((w - L - R) / (fs * 5)))).map((v) => (
        <g key={`x${v}`}>
          <line x1={X(v)} x2={X(v)} y1={h - B} y2={h - B + fs * 0.35} stroke={c.soft} strokeWidth={Math.max(1, fs * 0.06)} />
          <text x={X(v)} y={h - B + fs * 1.4} textAnchor="middle" fontSize={fs * 0.9} fill={c.soft}>{show(v)}</text>
        </g>
      ))}
      <line x1={L} x2={w - R} y1={h - B} y2={h - B} stroke={c.soft} strokeWidth={Math.max(1, fs * 0.07)} />
      <text x={0} y={fs * 1.1} fontSize={fs} fontWeight={700} fill={c.text}>{withUnit(g.y)}</text>
      <text x={w - R} y={h - fs * 0.35} textAnchor="end" fontSize={fs} fontWeight={700} fill={c.text}>{withUnit(g.x)}</text>
      {legend.map((at, i) => {
        const s = g.series[i];
        return (
          <g key={s.name}>
            <line x1={at.x} x2={at.x + fs * 2.2} y1={at.y} y2={at.y} stroke={c.series[i % c.series.length]} strokeWidth={lw * 1.2} strokeDasharray={DASH[i % DASH.length]} />
            <text x={at.x + fs * 2.6} y={at.y + fs * 0.35} fontSize={fs} fill={c.text}>{s.name}</text>
          </g>
        );
      })}
      {g.series.map((s, i) => {
        const col = c.series[i % c.series.length], q = drawn(s.points);
        return (
          <g key={s.name} opacity={clamp(p * 20)}>
            <path d={q.d} fill="none" stroke={col} strokeWidth={lw * 1.3} strokeLinejoin="round" strokeLinecap="round" strokeDasharray={DASH[i % DASH.length]} />
            {q.arrows.map((a, k) => <path key={k} d={`M${fs * 0.6} 0L${-fs * 0.45} ${fs * 0.5}L${-fs * 0.45} ${-fs * 0.5}Z`} fill={col} stroke={c.surface} strokeWidth={fs * 0.08} transform={`translate(${a.x} ${a.y}) rotate(${a.r})`} />)}
            {p < 1 && <circle cx={q.end[0]} cy={q.end[1]} r={fs * 0.35} fill={col} />}
          </g>
        );
      })}
      {marks.map((m, i) => {
        const need = wide(m.label, fs) + fs * 0.7, right = X(m.x) + need <= w || X(m.x) < need;
        const above = Y(m.y) - fs * 1.5 > T - fs * 0.6; // a label on a top point would lie on the legend
        return (
          <g key={i} opacity={clamp((t - 0.6) / 0.06)}>
            <circle cx={X(m.x)} cy={Y(m.y)} r={fs * 0.34} fill={c.text} stroke={c.surface} strokeWidth={fs * 0.12} />
            <text x={X(m.x) + (right ? 0.65 : -0.65) * fs} y={Y(m.y) + fs * (above ? -0.5 : 1.35)} textAnchor={right ? "start" : "end"} fontSize={fs} fontWeight={700} fill={c.text} {...halo}>{m.label}</text>
          </g>
        );
      })}
    </svg>
  );
};

const BarChart: React.FC<Draw<"bar_chart">> = ({ g, w, h, fs, t, c }) => {
  const [y0, y1] = range(g.y, g.bars.flatMap((b) => [b.value - (b.error ?? 0), b.value + (b.error ?? 0)]), true);
  const gutter = Math.max(...ticks(y0, y1, 5).map((v) => wide(show(v), fs * 0.9, 400)));
  const L = Math.max(fs * 3.6, gutter + fs * 0.7), T = fs * 3, B = fs * 3.4 + (g.error_label ? fs * 1.3 : 0), slot = (w - L) / g.bars.length, bw = Math.min(slot * 0.5, fs * 4);
  const Y = (v: number) => h - B - ((v - y0) / (y1 - y0)) * (h - T - B);
  return (
    <div style={{ position: "relative", width: w, height: h }}>
      <svg width={w} height={h} style={{ position: "absolute" }}>
        <text x={0} y={fs * 1.1} fontSize={fs} fontWeight={700} fill={c.text}>{withUnit(g.y)}</text>
        {ticks(y0, y1, 5).map((v) => (
          <g key={v}>
            <line x1={L} x2={w} y1={Y(v)} y2={Y(v)} stroke={v === 0 ? c.soft : c.grid} strokeWidth={Math.max(1, fs * (v === 0 ? 0.08 : 0.05))} />
            <text x={L - fs * 0.5} y={Y(v) + fs * 0.34} textAnchor="end" fontSize={fs * 0.9} fill={c.soft}>{show(v)}</text>
          </g>
        ))}
        {g.bars.map((b, i) => {
          const p = stage(t, i, g.bars.length), x = L + slot * (i + 0.5), v = b.value * p, top = Math.min(Y(0), Y(v)), tall = Math.abs(Y(v) - Y(0));
          const r = Math.min(fs * 0.25, tall), up = b.value >= 0, tip = up ? b.value + (b.error ?? 0) : b.value - (b.error ?? 0);
          const body = up
            ? `M${x - bw / 2} ${Y(0)}V${top + r}q0 ${-r} ${r} ${-r}H${x + bw / 2 - r}q${r} 0 ${r} ${r}V${Y(0)}Z`
            : `M${x - bw / 2} ${Y(0)}V${top + tall - r}q0 ${r} ${r} ${r}H${x + bw / 2 - r}q${r} 0 ${r} ${-r}V${Y(0)}Z`;
          return (
            <g key={i}>
              <path d={body} fill={c.series[0]} />
              {b.error ? <path opacity={clamp(p * 3 - 2)} d={`M${x - bw * 0.18} ${Y(b.value + b.error)}h${bw * 0.36}M${x - bw * 0.18} ${Y(b.value - b.error)}h${bw * 0.36}M${x} ${Y(b.value - b.error)}V${Y(b.value + b.error)}`} stroke={c.text} strokeWidth={fs * 0.12} fill="none" /> : null}
              <text opacity={clamp(p * 3 - 2)} x={x} y={up ? Y(tip) - fs * 0.45 : Y(tip) + fs * 1.2} textAnchor="middle" fontSize={fs * 1.05} fontWeight={700} fill={c.text}>{show(b.value)}</text>
            </g>
          );
        })}
      </svg>
      {g.bars.map((b, i) => (
        <div key={i} data-fit style={{ position: "absolute", left: L + slot * i + fs * 0.2, width: slot - fs * 0.4, top: h - B + fs * 0.4, height: fs * 2.8, fontSize: fs, lineHeight: 1.25, textAlign: "center", color: c.text }}>{b.label}</div>
      ))}
      {g.error_label ? <div style={{ position: "absolute", left: L, bottom: 0, fontSize: fs * 0.9, color: c.soft }}>Error bars: {g.error_label}</div> : null}
    </div>
  );
};

const Pathway: React.FC<Draw<"pathway">> = ({ g, w, h, fs, t, c }) => {
  const n = g.steps.length, rows = w > h * 1.25 ? (n > 4 ? 2 : 1) : n, cols = Math.ceil(n / rows), side = rows !== n || n === 1;
  const word = Math.max(0, ...g.steps.flatMap((s) => (s.link ?? "").split(/\s+/)).map((x) => wide(x, fs * 0.85, 400)));
  const gx = side ? Math.max(fs * 4.2, word + fs * 0.7) : 0, gy = side ? fs * 1.6 : fs * 2.3, bw = side ? (w - gx * (cols - (rows > 1 ? 0 : 1))) / cols : Math.min(w, fs * 34), bh = Math.min((h - gy * (rows - 1)) / rows, side ? fs * 11 : fs * 6);
  const oy = (h - bh * rows - gy * (rows - 1)) / 2, ox = side ? (rows > 1 ? gx : 0) : (w - bw) / 2;
  return (
    <div style={{ position: "relative", width: w, height: h }}>
      {g.steps.map((s, i) => {
        const col = i % cols, row = Math.floor(i / cols), x = ox + col * (bw + gx), y = oy + row * (bh + gy), p = stage(t, i, n);
        const tone = s.effect === "increase" ? c.positive : s.effect === "decrease" ? c.alert : c.accent;
        return (
          <div key={i} style={{ opacity: p }}>
            {i > 0 && (side ? (
              <div style={{ position: "absolute", left: x - gx, width: gx, top: y, height: bh, display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", color: c.soft, fontSize: fs * 0.85, lineHeight: 1.15, textAlign: "center" }}>
                {s.link ? <span data-fit style={{ display: "block", width: "100%" }}>{s.link}</span> : null}
                <svg width={gx * 0.7} height={fs * 1.2} viewBox="0 0 30 12"><path d="M1 6H27M21 1l7 5-7 5" stroke={c.text} strokeWidth={2} fill="none" /></svg>
              </div>
            ) : (
              <div style={{ position: "absolute", left: x, width: bw, top: y - gy, height: gy, display: "flex", alignItems: "center", justifyContent: "center", gap: fs * 0.6, color: c.soft, fontSize: fs * 0.85 }}>
                <svg width={fs * 1.2} height={gy * 0.8} viewBox="0 0 12 20" preserveAspectRatio="none"><path d="M6 1V18M1 12l5 7 5-7" stroke={c.text} strokeWidth={2} fill="none" /></svg>
                {s.link ? <span>{s.link}</span> : null}
              </div>
            ))}
            <div data-fit style={{ position: "absolute", boxSizing: "border-box", left: x, top: y, width: bw, height: bh, background: c.box, border: `${fs * 0.1}px solid ${tone}`, borderRadius: fs * 0.5, padding: fs * 0.6, display: "flex", flexDirection: "column", justifyContent: "safe center", gap: fs * 0.2, color: c.text }}>
              <div style={{ fontSize: fs * 1.1, fontWeight: 700, lineHeight: 1.25 }}>{`${i + 1}. ${s.text}`}</div>
              {s.effect ? <div style={{ fontSize: fs * 0.95, fontWeight: 700 }}><span style={{ color: tone }}>{s.effect === "increase" ? "▲" : "▼"}</span>{s.effect === "increase" ? " Increases" : " Decreases"}</div> : null}
              {s.detail ? <div style={{ fontSize: fs * 0.95, color: c.soft, lineHeight: 1.3 }}>{s.detail}</div> : null}
            </div>
          </div>
        );
      })}
    </div>
  );
};

/** Layered layout: every node one level after its latest predecessor; long edges get a free lane; loops back run outside. */
function layout(nodes: { id: string }[], edges: { from: string; to: string }[]) {
  const level = new Map<string, number>(), state = new Map<string, number>(), back = new Set<number>();
  const visit = (id: string) => {
    state.set(id, 1);
    edges.forEach((e, i) => { if (e.from === id) { if (state.get(e.to) === 1) back.add(i); else if (!state.get(e.to)) visit(e.to); } });
    state.set(id, 2);
  };
  const entered = new Set(edges.map((e) => e.to));
  nodes.filter((n) => !entered.has(n.id)).forEach((n) => { if (!state.get(n.id)) visit(n.id); });
  nodes.forEach((n) => { if (!state.get(n.id)) visit(n.id); });
  nodes.forEach((n) => level.set(n.id, 0));
  for (let k = 0; k < nodes.length; k++) edges.forEach((e, i) => { if (!back.has(i)) level.set(e.to, Math.max(level.get(e.to)!, level.get(e.from)! + 1)); });
  const levels: string[][] = Array.from({ length: Math.max(...level.values()) + 1 }, () => []);
  nodes.forEach((n) => levels[level.get(n.id)!].push(n.id));
  const paths = edges.map((e, i) => {
    if (back.has(i)) return [e.from, e.to];
    const mid: string[] = [];
    for (let l = level.get(e.from)! + 1; l < level.get(e.to)!; l++) { const id = `~${i}.${l}`; levels[l].push(id); mid.push(id); }
    return [e.from, ...mid, e.to];
  });
  const place = new Map<string, number>();
  const spread = () => levels.forEach((ids) => ids.forEach((id, i) => place.set(id, (i + 0.5) / ids.length)));
  spread();
  for (let k = 0; k < 6; k++) {
    levels.forEach((ids) => {
      const want = (id: string) => {
        const near = paths.flatMap((p, i) => (back.has(i) ? [] : p.flatMap((q, j) => (q === id ? [p[j - 1], ...(k % 2 ? [p[j + 1]] : [])] : [])))).filter(Boolean).map((q) => place.get(q)!);
        return near.length ? near.reduce((a, b) => a + b, 0) / near.length : place.get(id)!;
      };
      const w = new Map(ids.map((id) => [id, want(id)]));
      ids.sort((a, b) => w.get(a)! - w.get(b)!);
    });
    spread();
  }
  return { levels, paths, place, back, level };
}

const Algorithm: React.FC<Draw<"algorithm">> = ({ g, w, h, fs, t, c }) => {
  const lay = React.useMemo(() => layout(g.nodes, g.edges), [g]);
  const flat = w > h * 1.15, depth = lay.levels.length, most = Math.max(...lay.levels.map((l) => l.length)), lane = lay.back.size ? fs * 1.8 : 0;
  const along = flat ? w : h, across = (flat ? h : w) - lane, pitch = across / most;
  const words = g.edges.map((e) => (e.label ? lines(e.label, fs, flat ? fs * 7.5 : Math.min(fs * 9, pitch * 0.45)) : []));
  const longest = Math.max(0, ...words.flat().map((x) => wide(x, fs))), rows = Math.max(1, ...words.map((x) => x.length));
  const gap = flat ? Math.max(fs * 5, 2 * longest + fs * 1.6) : fs * (1.3 + 1.3 * rows), size = Math.min((along - gap * (depth - 1)) / depth, flat ? fs * 16 : fs * 6.5);
  const breadth = Math.min(pitch - fs * 0.9, flat ? fs * 7 : fs * 20), step = depth > 1 ? (along - size) / (depth - 1) : 0;
  const levelOf = (id: string) => lay.levels.findIndex((l) => l.includes(id));
  const at = (id: string) => { const a = size / 2 + levelOf(id) * (depth > 1 ? Math.min(step, size + gap * 1.6) : 0), b = lay.place.get(id)! * across; return flat ? [a, b] : [b, a]; };
  const bw = flat ? size : breadth, bh = flat ? breadth : size, line = fs * 0.12;
  const order = [...g.nodes].sort((a, b) => levelOf(a.id) - levelOf(b.id)).map((n) => n.id);
  const seen = (id: string) => stage(t, order.indexOf(id), g.nodes.length);
  const tone = (k?: string) => (k === "alert" ? c.alert : k === "decision" ? c.series[1] : k === "start" ? c.positive : c.accent);
  return (
    <div style={{ position: "relative", width: w, height: h }}>
      <svg width={w} height={h} style={{ position: "absolute", overflow: "visible" }}>
        <defs><marker id="tip" markerWidth="9" markerHeight="8" refX="8" refY="4" orient="auto"><path d="M0 0L9 4L0 8Z" fill={c.text} /></marker></defs>
        {g.edges.map((e, i) => {
          const ids = lay.paths[i], pts = ids.map(at);
          let d: string, label: number[];
          if (lay.back.has(i)) {
            const [a, b] = pts, out = across + lane * 0.55;
            d = flat ? `M${a[0]} ${a[1] + bh / 2}V${out}H${b[0]}V${b[1] + bh / 2}` : `M${a[0] + bw / 2} ${a[1]}H${out}V${b[1]}H${b[0] + bw / 2}`;
            label = flat ? [(a[0] + b[0]) / 2, out] : [out, (a[1] + b[1]) / 2];
          } else {
            const p = pts.map((q) => [...q]), last = p.length - 1;
            if (flat) { p[0][0] += bw / 2; p[last][0] -= bw / 2; } else { p[0][1] += bh / 2; p[last][1] -= bh / 2; }
            // Edges leaving one box start at separate points.
            const mates = g.edges.map((x, k) => k).filter((k) => g.edges[k].from === e.from && !lay.back.has(k)).sort((a, b) => lay.place.get(lay.paths[a][1])! - lay.place.get(lay.paths[b][1])!);
            const off = (mates.indexOf(i) - (mates.length - 1) / 2) * Math.min((flat ? bh : bw) / (mates.length + 1), fs * 3);
            p[0][flat ? 1 : 0] += off;
            d = `M${p[0]}`;
            for (let k = 1; k <= last; k++) {
              const [a, b] = [p[k - 1], p[k]];
              const m = flat ? (k === 1 ? a[0] + gap * 0.5 : (a[0] + b[0]) / 2) : (k === 1 ? a[1] + gap * 0.5 : (a[1] + b[1]) / 2);
              d += flat ? `H${m}V${b[1]}H${b[0]}` : `V${m}H${b[0]}V${b[1]}`;
            }
            label = flat ? [p[0][0] + gap * 0.76, p[1][1]] : [p[1][0] + fs * 0.45, p[0][1] + gap * 0.5 + fs * 0.75];
          }
          const loopback = lay.back.has(i), from = !flat && !loopback;
          // Beside a level line the words stand on it; beside a line that goes down they start at its right.
          const first = label[1] + (flat && !loopback ? -0.45 * fs - (words[i].length - 1) * 1.15 * fs : from ? 0.2 * fs : 0.35 * fs - (words[i].length - 1) * 0.58 * fs);
          const o = Math.min(seen(e.from), seen(e.to));
          return (
            <g key={i} opacity={o}>
              <path d={d} fill="none" stroke={c.text} strokeWidth={line} strokeDasharray={lay.back.has(i) ? `${fs * 0.5} ${fs * 0.35}` : ""} markerEnd="url(#tip)" />
              {words[i].length ? <text textAnchor={from ? "start" : "middle"} fontSize={fs} fontWeight={700} fill={c.text} stroke={c.surface} strokeWidth={fs * 0.45} paintOrder="stroke">{words[i].map((x, n) => <tspan key={n} x={label[0]} y={first + n * 1.15 * fs}>{x}</tspan>)}</text> : null}
            </g>
          );
        })}
        {g.nodes.map((n) => {
          const [x, y] = at(n.id), a = x - bw / 2, b = y - bh / 2, k = Math.min(fs * 1.1, bw * 0.12), s = { fill: c.box, stroke: tone(n.kind), strokeWidth: line * (n.kind === "alert" ? 1.8 : 1.2), opacity: seen(n.id) };
          return n.kind === "decision"
            ? <path key={n.id} d={`M${a + k} ${b}H${a + bw - k}L${a + bw} ${y}L${a + bw - k} ${b + bh}H${a + k}L${a} ${y}Z`} {...s} />
            : <rect key={n.id} x={a} y={b} width={bw} height={bh} rx={n.kind === "start" ? Math.min(bh / 2, fs * 2) : fs * 0.4} {...s} />;
        })}
      </svg>
      {g.nodes.map((n) => {
        const [x, y] = at(n.id), pad = n.kind === "decision" || n.kind === "start" ? fs * 1.1 : fs * 0.6;
        return (
          <div key={n.id} data-fit style={{ position: "absolute", boxSizing: "border-box", left: x - bw / 2, top: y - bh / 2, width: bw, height: bh, padding: `${fs * 0.25}px ${pad}px`, display: "flex", alignItems: "safe center", justifyContent: "center", textAlign: "center", fontSize: fs, lineHeight: 1.22, fontWeight: 700, color: c.text, opacity: seen(n.id) }}>
            <span style={{ minWidth: 0 }}>{n.kind === "alert" ? <span style={{ color: c.alert }}>⚠ </span> : null}{n.text}</span>
          </div>
        );
      })}
    </div>
  );
};

const Table: React.FC<Draw<"table">> = ({ g, w, h, fs, t, c }) => (
  <div data-fit style={{ width: w, height: h, overflow: "hidden" }}>
    <table style={{ width: "100%", borderCollapse: "collapse", fontSize: fs * 1.2, lineHeight: 1.35, color: c.text }}>
      <thead><tr>{g.columns.map((x, i) => <th key={i} style={{ textAlign: "left", padding: fs * 0.55, borderBottom: `${fs * 0.12}px solid ${c.accent}` }}>{x}</th>)}</tr></thead>
      <tbody>
        {g.rows.map((r, i) => (
          <tr key={i} style={{ opacity: stage(t, i, g.rows.length), background: i % 2 ? c.box : "transparent" }}>
            {r.map((x, j) => <td key={j} style={{ padding: fs * 0.55, borderBottom: `1px solid ${c.grid}`, fontWeight: j ? 400 : 700, verticalAlign: "top" }}>{x}</td>)}
          </tr>
        ))}
      </tbody>
    </table>
  </div>
);

export const Graphic: React.FC<{ graphic: GraphicData; w: number; h: number; fs: number; t: number; c: Theme }> = ({ graphic, ...p }) => {
  switch (graphic.type) {
    case "line_chart": case "loop_chart": return <XYChart g={graphic} {...p} />;
    case "bar_chart": return <BarChart g={graphic} {...p} />;
    case "pathway": return <Pathway g={graphic} {...p} />;
    case "algorithm": return <Algorithm g={graphic} {...p} />;
    case "table": return <Table g={graphic} {...p} />;
  }
};
