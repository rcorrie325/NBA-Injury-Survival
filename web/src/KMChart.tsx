import { useEffect, useMemo, useRef, useState } from "react";
import type { Curve, Point } from "./api";

export type Series = Curve & { color: string; label: string };

const M = { top: 16, right: 116, bottom: 44, left: 52 };
const M_NARROW = { top: 16, right: 16, bottom: 44, left: 44 };

/** S(t) of a KM step function: the value at the last step at or before t. */
export function survivalAt(points: Point[], t: number): Point | null {
  if (!points.length) return null;
  let lo = 0, hi = points.length - 1, ans = 0;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (points[mid].t <= t) { ans = mid; lo = mid + 1; } else hi = mid - 1;
  }
  return points[ans];
}

function useWidth<T extends HTMLElement>(): [React.RefObject<T>, number] {
  const ref = useRef<T>(null);
  const [w, setW] = useState(720);
  useEffect(() => {
    if (!ref.current) return;
    const ro = new ResizeObserver(([e]) => setW(Math.max(280, Math.floor(e.contentRect.width))));
    ro.observe(ref.current);
    return () => ro.disconnect();
  }, []);
  return [ref, w];
}

function lastTime(c: Series, maxDays: number): number {
  const last = c.points.length ? c.points[c.points.length - 1].t : 0;
  const observed = Math.max(last, c.summary.max_days ?? last);
  return Math.min(maxDays, observed);
}

export default function KMChart({ series, maxDays, showCI }: { series: Series[]; maxDays: number; showCI: boolean }) {
  const [wrapRef, width] = useWidth<HTMLDivElement>();
  const narrow = width < 560;
  const m = narrow ? M_NARROW : M;
  const height = narrow ? 300 : 380;
  const iw = width - m.left - m.right;
  const ih = height - m.top - m.bottom;
  const x = (t: number) => m.left + (Math.min(t, maxDays) / maxDays) * iw;
  const y = (s: number) => m.top + (1 - s) * ih;
  const [hover, setHover] = useState<number | null>(null);

  const paths = useMemo(() => series.map((c) => {
    const end = lastTime(c, maxDays);
    const pts = c.points.filter((p) => p.t <= maxDays);
    let d = `M${x(0)},${y(1)}`;
    for (const p of pts) d += `H${x(p.t)}V${y(p.s)}`;
    d += `H${x(end)}`;
    let band = "";
    if (showCI) {
      const withCI = pts.filter((p) => p.lo !== null && p.hi !== null);
      if (withCI.length) {
        const stepVerts = (key: "lo" | "hi") => {
          const v: [number, number][] = [[0, 1]];
          let prev = 1;
          for (const p of withCI) { v.push([p.t, prev]); prev = p[key]!; v.push([p.t, prev]); }
          v.push([end, prev]);
          return v;
        };
        const verts = [...stepVerts("hi"), ...stepVerts("lo").reverse()];
        band = "M" + verts.map(([t, s]) => `${x(t)},${y(s)}`).join("L") + "Z";
      }
    }
    const lastS = pts.length ? pts[pts.length - 1].s : 1;
    return { d, band, end, lastS };
  }), [series, maxDays, showCI, iw, ih, m.left, m.top]);

  // direct labels at the right end, pushed apart so they never collide
  const labels = useMemo(() => {
    if (narrow || series.length > 4) return [];
    const items = series.map((c, i) => ({ i, y: y(paths[i].lastS), text: c.label, color: c.color }))
      .sort((a, b) => a.y - b.y);
    for (let k = 1; k < items.length; k++) items[k].y = Math.max(items[k].y, items[k - 1].y + 15);
    const overflow = items.length ? items[items.length - 1].y - (m.top + ih) : 0;
    if (overflow > 0) items.forEach((it) => (it.y -= overflow));
    return items;
  }, [paths, series, narrow, ih]);

  const xticks = useMemo(() => {
    const step = maxDays <= 30 ? 5 : maxDays <= 60 ? 10 : maxDays <= 120 ? 20 : 30;
    const out = [];
    for (let t = 0; t <= maxDays; t += step) out.push(t);
    return out;
  }, [maxDays]);

  const onMove = (e: React.PointerEvent<SVGRectElement>) => {
    const r = (e.currentTarget as SVGRectElement).getBoundingClientRect();
    const t = Math.round(((e.clientX - r.left) / r.width) * maxDays);
    setHover(Math.max(0, Math.min(maxDays, t)));
  };
  const onKey = (e: React.KeyboardEvent<SVGRectElement>) => {
    if (e.key === "ArrowRight") setHover((h) => Math.min(maxDays, (h ?? 0) + 1));
    else if (e.key === "ArrowLeft") setHover((h) => Math.max(0, (h ?? 0) - 1));
    else if (e.key === "Escape") setHover(null);
    else return;
    e.preventDefault();
  };

  const hoverRows = hover === null ? [] : series.map((c, i) => {
    const p = survivalAt(c.points, hover);
    return { c, p, beyond: hover > paths[i].end };
  });
  const tipLeft = hover === null ? 0 : x(hover) > m.left + iw * 0.6 ? x(hover) - 12 : x(hover) + 12;
  const tipAlign = hover !== null && x(hover) > m.left + iw * 0.6 ? "right" : "left";

  const desc = series.map((c) => `${c.label}: median ${c.summary.median ?? "not reached"} days, ` +
    `${Math.round((c.summary.still_out["30"] ?? 0) * 100)}% still out at 30 days`).join("; ");

  return (
    <div className="km" ref={wrapRef}>
      <svg width={width} height={height} role="img" aria-label={`Share of absences still ongoing by day. ${desc}`}>
        {[0, 0.25, 0.5, 0.75, 1].map((s) => (
          <g key={s}>
            <line className={s === 0.5 ? "grid grid-mid" : "grid"} x1={m.left} x2={m.left + iw} y1={y(s)} y2={y(s)} />
            <text className="tick" x={m.left - 8} y={y(s)} dy="0.32em" textAnchor="end">{Math.round(s * 100)}%</text>
          </g>
        ))}
        {xticks.map((t) => (
          <g key={t}>
            <line className="grid grid-x" x1={x(t)} x2={x(t)} y1={m.top + ih} y2={m.top + ih + 5} />
            <text className="tick" x={x(t)} y={m.top + ih + 18} textAnchor="middle">{t}</text>
          </g>
        ))}
        <line className="axis" x1={m.left} x2={m.left + iw} y1={m.top + ih} y2={m.top + ih} />
        <text className="axis-title" x={m.left + iw / 2} y={height - 6} textAnchor="middle">Days since first game missed</text>
        <text className="axis-title" transform={`translate(12 ${m.top + ih / 2}) rotate(-90)`} textAnchor="middle">Still out</text>
        {!narrow && <text className="tick mid-note" x={m.left + iw - 4} y={y(0.5) - 6} textAnchor="end">median</text>}
        {showCI && paths.map((p, i) => p.band && (
          <path key={`b${series[i].group}`} d={p.band} className="band" style={{ fill: series[i].color }} />
        ))}
        {paths.map((p, i) => (
          <path key={series[i].group} d={p.d} className="curve" style={{ stroke: series[i].color }} />
        ))}
        {labels.map((l) => (
          <g key={l.i}>
            <line className="leader" x1={x(paths[l.i].end) + 3} x2={m.left + iw + 8} y1={y(paths[l.i].lastS)} y2={l.y}
                  style={{ stroke: l.color }} />
            <text className="direct-label" x={m.left + iw + 11} y={l.y} dy="0.32em">{l.text}</text>
          </g>
        ))}
        {hover !== null && (
          <g pointerEvents="none">
            <line className="crosshair" x1={x(hover)} x2={x(hover)} y1={m.top} y2={m.top + ih} />
            {hoverRows.map(({ c, p, beyond }) => p && !beyond && (
              <circle key={c.group} cx={x(hover)} cy={y(p.s)} r={4.5} className="dot" style={{ fill: c.color }} />
            ))}
          </g>
        )}
        <rect x={m.left} y={m.top} width={iw} height={ih} fill="transparent" tabIndex={0}
              aria-label="Chart: move with the pointer or the arrow keys to read values"
              onPointerMove={onMove} onPointerDown={onMove} onPointerLeave={() => setHover(null)}
              onKeyDown={onKey} onFocus={() => setHover((h) => h ?? 14)} onBlur={() => setHover(null)} />
      </svg>
      {hover !== null && (
        <div className={`tip tip-${tipAlign}`} style={{ left: tipLeft, top: m.top + 4 }} role="status">
          <div className="tip-head">Day {hover}</div>
          {hoverRows.map(({ c, p, beyond }) => (
            <div className="tip-row" key={c.group}>
              <span className="swatch" style={{ background: c.color }} />
              <span className="tip-label">{c.label}</span>
              <span className="tip-val">
                {beyond || !p ? "no data" : `${(p.s * 100).toFixed(0)}%`}
                {!beyond && p && p.lo !== null && p.hi !== null && (
                  <span className="tip-ci"> ({(p.lo * 100).toFixed(0)}–{(p.hi * 100).toFixed(0)})</span>
                )}
              </span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
