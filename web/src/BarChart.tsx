import { useState } from "react";
import type { Summary } from "./api";

/** Horizontal bars: share of absences that ran to the end of the team's season. */
export default function SeasonEndingBars({ rows }: { rows: Summary[] }) {
  const data = rows.filter((r) => r.season_ending_pct !== null && r.n - r.open_now >= 20)
    .sort((a, b) => (b.season_ending_pct ?? 0) - (a.season_ending_pct ?? 0));
  const max = Math.max(5, ...data.map((r) => r.season_ending_pct ?? 0));
  const [hover, setHover] = useState<string | null>(null);
  if (!data.length) return <p className="muted">Not enough finished absences for this selection.</p>;
  return (
    <ol className="bars" aria-label="Season-ending share by group">
      {data.map((r) => (
        <li key={r.label} className={hover === r.label ? "bar-row is-hover" : "bar-row"}
            onPointerEnter={() => setHover(r.label)} onPointerLeave={() => setHover(null)}
            title={`${r.label}: ${r.season_ending_n} of ${r.n - r.open_now} absences ran to the end of the season`}>
          <span className="bar-label">{r.label}</span>
          <span className="bar-track">
            <span className="bar-fill" style={{ width: `${((r.season_ending_pct ?? 0) / max) * 100}%` }} />
          </span>
          <span className="bar-val">{(r.season_ending_pct ?? 0).toFixed(1)}%
            <span className="bar-n"> {r.season_ending_n}/{r.n - r.open_now}</span></span>
        </li>
      ))}
    </ol>
  );
}
