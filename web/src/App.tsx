import { useEffect, useMemo, useState } from "react";
import { api, ApiError, type Category, type Compare, type Curve, type Meta, type Results, type Summary } from "./api";
import KMChart, { type Series } from "./KMChart";
import SeasonEndingBars from "./BarChart";

const SLOTS = 8;
const MAX_SELECTED = 6;
const DEFAULT_GROUPS = ["sev:Tear/Rupture", "sev:Fracture", "sev:Strain", "sev:Sprain"];
const HORIZONS = [30, 90, 180];
const BUILD_HOME = import.meta.env.VITE_HOME_URL || "https://ravicorrie.com/projects/nba-injuries";
const ORIGINAL = "https://github.com/AyushBatra01/Survival-Analysis";
const REPO = "https://github.com/rcorrie325/NBA-Injury-Survival";

type UrlState = { groups: string[]; seasons: string[]; horizon: number };

function readUrl(): UrlState {
  const p = new URLSearchParams(window.location.search);
  const groups = p.getAll("g").filter(Boolean).slice(0, MAX_SELECTED);
  const horizon = Number(p.get("x"));
  return {
    groups: groups.length ? groups : DEFAULT_GROUPS,
    seasons: p.getAll("s").filter((s) => /^\d{4}-\d{2}$/.test(s)),
    horizon: HORIZONS.includes(horizon) ? horizon : 90,
  };
}

function writeUrl(s: UrlState) {
  const p = new URLSearchParams();
  s.groups.forEach((g) => p.append("g", g));
  s.seasons.forEach((x) => p.append("s", x));
  if (s.horizon !== 90) p.set("x", String(s.horizon));
  const qs = p.toString();
  window.history.replaceState(null, "", qs ? `?${qs}` : window.location.pathname);
}

const fmtDays = (d: number | null | undefined) => (d === null || d === undefined ? "—" : `${d % 1 ? d.toFixed(1) : d}`);
const fmtDate = (iso?: string) => {
  if (!iso) return "—";
  const d = new Date(`${iso}T12:00:00Z`);
  return d.toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric", timeZone: "UTC" });
};

function useAsync<T>(fn: () => Promise<T>, deps: unknown[]) {
  const [state, setState] = useState<{ data?: T; error?: ApiError | Error; loading: boolean }>({ loading: true });
  useEffect(() => {
    let live = true;
    setState((s) => ({ ...s, loading: true }));
    fn().then((data) => live && setState({ data, loading: false }))
      .catch((error) => live && setState({ error, loading: false }));
    return () => { live = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  return state;
}

export default function App() {
  const initial = useMemo(readUrl, []);
  const [groups, setGroups] = useState<string[]>(initial.groups);
  const [seasons, setSeasons] = useState<string[]>(initial.seasons);
  const [horizon, setHorizon] = useState<number>(initial.horizon);
  const [showCI, setShowCI] = useState(true);
  const [barDim, setBarDim] = useState<"body" | "sev">("body");
  const [slots, setSlots] = useState<Record<string, number>>(() =>
    Object.fromEntries(initial.groups.map((g, i) => [g, i % SLOTS])));

  const meta = useAsync<Meta>(() => api.meta(), []);
  const cats = useAsync<Category[]>(() => api.categories(), []);
  const results = useAsync<Results>(() => api.results(), []);
  const curves = useAsync<{ curves: Curve[] }>(() => groups.length ? api.curves(groups, seasons) : Promise.resolve({ curves: [] }),
    [groups.join("|"), seasons.join("|")]);
  const compare = useAsync<Compare | null>(() => groups.length >= 2 ? api.compare(groups, seasons) : Promise.resolve(null),
    [groups.join("|"), seasons.join("|")]);
  const bars = useAsync<{ rows: Summary[] }>(() => api.summary(barDim, seasons), [barDim, seasons.join("|")]);

  useEffect(() => writeUrl({ groups, seasons, horizon }), [groups, seasons, horizon]);

  const toggleGroup = (g: string) => {
    if (groups.includes(g)) {
      setGroups(groups.filter((x) => x !== g));
      return;
    }
    if (groups.length >= MAX_SELECTED) return;
    const used = new Set(groups.map((x) => slots[x]));
    let slot = 0;
    while (used.has(slot) && slot < SLOTS - 1) slot++;
    setSlots({ ...slots, [g]: slot });
    setGroups([...groups, g]);
  };
  const toggleSeason = (s: string) => setSeasons(seasons.includes(s) ? seasons.filter((x) => x !== s) : [...seasons, s].sort());

  const series: Series[] = (curves.data?.curves ?? []).map((c) => ({
    ...c, label: c.summary.label, color: `var(--series-${(slots[c.group] ?? 0) + 1})`,
  }));
  const homeUrl = meta.data?.home_url || BUILD_HOME;
  const notReady = [meta, cats].some((s) => s.error instanceof ApiError && s.error.status === 503);
  const seasonList = meta.data?.seasons ?? [];
  const body = cats.data?.filter((c) => c.dimension === "body" && c.label !== "Unspecified") ?? [];
  const sev = cats.data?.filter((c) => c.dimension === "sev" && c.label !== "Unspecified") ?? [];

  return (
    <>
      <a className="skip" href="#main">Skip to the chart</a>
      <header className="masthead">
        <div className="wrap">
          <a className="home" href={homeUrl}>← Ravi Corrie</a>
          <p className="kicker">NBA injury survival · 2018-19 to now</p>
          <h1>Days Out</h1>
          <p className="deck">
            How long do injuries keep NBA players off the floor? Every absence in the league's official injury
            reports, followed from the first game missed to the first game back, as Kaplan-Meier survival curves.
          </p>
          <dl className="scoreline" aria-label="Data summary">
            <div><dt>Absences</dt><dd>{meta.data ? meta.data.counts.injury_stints.toLocaleString() : "—"}</dd></div>
            <div><dt>Seasons</dt><dd>{seasonList.length || "—"}</dd></div>
            <div><dt>Data as of</dt><dd>{fmtDate(meta.data?.data_as_of)}</dd></div>
          </dl>
        </div>
      </header>

      <main id="main" className="wrap">
        {notReady && (
          <p className="notice" role="status">The first data collection is still running. Check back in a few minutes.</p>
        )}
        {(meta.error && !notReady) && <p className="notice" role="alert">Could not load the data: {meta.error.message}</p>}

        <section className="panel controls" aria-labelledby="pick">
          <h2 id="pick" className="section-title">Pick up to {MAX_SELECTED} groups</h2>
          <ChipRow title="Diagnosis" items={sev} selected={groups} slots={slots} onToggle={toggleGroup} full={groups.length >= MAX_SELECTED} />
          <ChipRow title="Body part" items={body} selected={groups} slots={slots} onToggle={toggleGroup} full={groups.length >= MAX_SELECTED} />
          <div className="chip-row">
            <span className="row-title">Seasons</span>
            <div className="chips">
              <button type="button" className="chip" aria-pressed={seasons.length === 0} onClick={() => setSeasons([])}>All</button>
              {seasonList.map((s) => (
                <button key={s.label} type="button" className="chip" aria-pressed={seasons.includes(s.label)}
                        onClick={() => toggleSeason(s.label)}>
                  {s.label}{s.ongoing ? " (so far)" : ""}
                </button>
              ))}
            </div>
          </div>
        </section>

        <section className="panel chart-panel" aria-labelledby="curves">
          <div className="panel-head">
            <h2 id="curves" className="section-title">Share still out, by day</h2>
            <div className="toggles">
              <div className="seg" role="group" aria-label="Days shown">
                {HORIZONS.map((h) => (
                  <button key={h} type="button" aria-pressed={horizon === h} onClick={() => setHorizon(h)}>{h} days</button>
                ))}
              </div>
              <label className="check"><input type="checkbox" checked={showCI} onChange={(e) => setShowCI(e.target.checked)} /> 95% bands</label>
            </div>
          </div>
          {groups.length === 0 ? <p className="muted">Pick a group above to draw its curve.</p> : (
            <>
              <ul className="legend" aria-label="Legend">
                {series.map((s) => (
                  <li key={s.group}><span className="swatch" style={{ background: s.color }} />{s.label}
                    <span className="legend-n">n = {s.summary.n.toLocaleString()}</span></li>
                ))}
              </ul>
              <div className={curves.loading ? "chart-box is-loading" : "chart-box"} aria-busy={curves.loading}>
                {series.length > 0 && <KMChart series={series} maxDays={horizon} showCI={showCI} />}
              </div>
              <p className="caption">
                A curve shows the share of absences still going on that many days after the first game missed.
                Steps happen on game days. Shaded bands are 95% confidence intervals. Absences still open at
                the end of a team's season are censored at its last game. Hover or use the arrow keys to read values.
              </p>
            </>
          )}
          {curves.error && <p className="notice" role="alert">{curves.error.message}</p>}
        </section>

        {series.length > 0 && (
          <section className="panel" aria-labelledby="stats">
            <h2 id="stats" className="section-title">The numbers</h2>
            <div className="table-scroll">
              <table className="stats">
                <thead>
                  <tr>
                    <th scope="col">Group</th>
                    <th scope="col" className="num">Absences</th>
                    <th scope="col" className="num">Median days <span className="sub">95% CI</span></th>
                    <th scope="col" className="num">Mean days, first 180 <span className="sub">RMST ± SE</span></th>
                    <th scope="col" className="num">Still out at 30 days</th>
                    <th scope="col" className="num">Season-ending</th>
                  </tr>
                </thead>
                <tbody>
                  {series.map((s) => {
                    const m = s.summary;
                    return (
                      <tr key={s.group}>
                        <th scope="row"><span className="swatch" style={{ background: s.color }} />{m.label}</th>
                        <td className="num">{m.n.toLocaleString()}</td>
                        <td className="num">{m.median_reached ? fmtDays(m.median) : "not reached"}
                          <span className="sub"> {m.median_lo !== null ? `${fmtDays(m.median_lo)}–${m.median_hi !== null ? fmtDays(m.median_hi) : "…"}` : ""}</span></td>
                        <td className="num">{m.rmst !== null ? m.rmst.toFixed(1) : "—"}
                          <span className="sub"> {m.rmst_se !== null ? `± ${m.rmst_se.toFixed(1)}` : ""}</span></td>
                        <td className="num">{m.still_out["30"] !== undefined ? `${Math.round(m.still_out["30"] * 100)}%` : "—"}</td>
                        <td className="num">{m.season_ending_pct !== null ? `${m.season_ending_pct.toFixed(1)}%` : "—"}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </section>
        )}

        <section className="panel" aria-labelledby="tests">
          <h2 id="tests" className="section-title">Are the differences real?</h2>
          {groups.length < 2 && <p className="muted">Pick two or more groups to compare them.</p>}
          {compare.data && (
            <>
              {compare.data.overall && <p className="verdict overall">{compare.data.overall.sentence}</p>}
              <ul className="verdicts">
                {compare.data.pairs.map((p) => (
                  <li key={`${p.a}|${p.b}`} className={p.significant ? "verdict sig" : p.p_holm === null ? "verdict na" : "verdict"}>
                    <span className="mark" aria-hidden="true">{p.significant ? "≠" : p.p_holm === null ? "·" : "≈"}</span>
                    {p.sentence}
                  </li>
                ))}
              </ul>
              <p className="caption">Log-rank tests. With several pairs, p-values are Holm-adjusted so that the chance of any
                false "significant" call stays at 5%. Groups that share absences (a body part and a diagnosis) are not tested.</p>
            </>
          )}
          {compare.error && <p className="notice" role="alert">{compare.error.message}</p>}
        </section>

        <section className="panel" aria-labelledby="ending">
          <div className="panel-head">
            <h2 id="ending" className="section-title">Season-ending share</h2>
            <div className="seg" role="group" aria-label="Group by">
              <button type="button" aria-pressed={barDim === "body"} onClick={() => setBarDim("body")}>Body part</button>
              <button type="button" aria-pressed={barDim === "sev"} onClick={() => setBarDim("sev")}>Diagnosis</button>
            </div>
          </div>
          <p className="caption">Share of absences that were still going when the player's team played its last game of the
            season{seasons.length ? ` (${seasons.join(", ")})` : ""}. Absences still open in the current season are left out.</p>
          {bars.data && <SeasonEndingBars rows={bars.data.rows} />}
        </section>

        <Methods meta={meta.data} results={results.data} />
      </main>

      <footer className="foot">
        <div className="wrap">
          <p><a href={ORIGINAL}>Inspired by Ayush Batra's 2023 analysis</a>. This is a rebuild from scratch with new data and
            corrected statistics.</p>
          <p>Source: official NBA injury reports (NBA.com). Only aggregates are shown. Data as of {fmtDate(meta.data?.data_as_of)}
            {meta.data && !meta.data.refresh.last_attempt_ok ? " (the latest refresh failed, so this is the last good data)" : ""}.</p>
          <p><a href={REPO}>Code and methods on GitHub</a> (MIT license).</p>
        </div>
      </footer>
    </>
  );
}

function ChipRow({ title, items, selected, slots, onToggle, full }: {
  title: string; items: Category[]; selected: string[]; slots: Record<string, number>;
  onToggle: (g: string) => void; full: boolean;
}) {
  return (
    <div className="chip-row">
      <span className="row-title">{title}</span>
      <div className="chips">
        {items.map((c) => {
          const on = selected.includes(c.group);
          return (
            <button key={c.group} type="button" className="chip" aria-pressed={on} disabled={!on && full}
                    onClick={() => onToggle(c.group)}
                    style={on ? ({ "--chip": `var(--series-${(slots[c.group] ?? 0) + 1})` } as React.CSSProperties) : undefined}>
              {on && <span className="swatch" aria-hidden="true" />}
              {c.label}<span className="chip-n">{c.n.toLocaleString()}</span>
            </button>
          );
        })}
      </div>
    </div>
  );
}

function Methods({ meta, results }: { meta?: Meta; results?: Results }) {
  const cox = results?.cox;
  const strongest = (cox?.terms ?? []).filter((t) => t.dimension !== "season" && t.p < 0.05)
    .sort((a, b) => a.hazard_ratio - b.hazard_ratio).slice(0, 3);
  return (
    <section className="panel methods" aria-labelledby="methods">
      <h2 id="methods" className="section-title">How this works</h2>
      <div className="cols">
        <div>
          <h3>The data</h3>
          <p>For every game day the NBA publishes an official injury report that lists each player's status (Out, Doubtful,
            Questionable, Probable, Available) and a reason. We read the last report of each day, from
            {" "}{fmtDate(meta?.seasons?.[0]?.coverage?.first_report) || "December 2018"}{" "}
            (where the archive starts) to {fmtDate(meta?.data_as_of)}. The matchups in the same reports give each team's schedule.</p>
          <h3>An absence</h3>
          <p>An absence starts at the first game a player is listed Out or Doubtful. It ends at his team's next game where he
            is not, whether that's because he is listed as available or not listed at all. Days out is the number of
            calendar days in between. Trades are followed. G League assignments, two-way stints and suspensions
            are not absences. Illness, personal reasons and health and safety protocols are kept separate and not charted.</p>
          <h3>Censoring</h3>
          <p>If the team's season ends first, the absence is <em>censored</em> at the team's actual last game, with no days added. An absence
            still going today is censored at the data date. Absences already under way on opening night (or at the 2020
            restart) have an unknown start and are left out.</p>
        </div>
        <div>
          <h3>Statistics</h3>
          <p>Curves are Kaplan-Meier estimates with 95% intervals (lifelines). The median is the first day the curve reaches
            50%. "Mean days, first 180" is the restricted mean survival time: the area under the curve up to day 180,
            counted in full even after the last observed absence. Group differences use log-rank tests with Holm's
            correction.</p>
          {cox && !cox.error && (
            <>
              <h3>Cox model</h3>
              <p>A Cox model with body part, diagnosis and season ({cox.n?.toLocaleString()} absences, concordance {cox.concordance?.toFixed(2)})
                points the same way. Relative to an ankle sprain, the slowest returns are{" "}
                {strongest.map((t, i) => <span key={t.term}>{i ? ", " : ""}{t.level} (HR {t.hazard_ratio.toFixed(2)})</span>)}.
                {" "}But the proportional-hazards check {cox.ph_holds ? "passes" : <strong>fails</strong>} for{" "}
                {cox.ph_violations?.length ?? 0} of {cox.terms?.length ?? 0} terms. Hazard ratios are averages over time,
                so read the curves first.</p>
            </>
          )}
          <h3>What changed from the original</h3>
          <p>Ayush Batra's 2023 notebook asked the same question for 2018-19 to 2022-23 and inspired this rebuild. This version
            is written from scratch. It uses correct at-risk sets in the log-rank test (the original never removed
            events or censorings) and the exact chi-squared log-rank statistic instead of a crude (O−E)²/E. It keeps the area
            after the last observed time in the mean, and it censors on the team's actual last game, not two days later.
            It also uses the league's own reports and runs to the current season.</p>
        </div>
      </div>
    </section>
  );
}
