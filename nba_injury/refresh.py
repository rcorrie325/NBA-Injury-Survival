"""Refresh job: collect new reports, rebuild, validate, swap atomically.

    python -m nba_injury.refresh --once     # one pass; exit code 0 ok, 1 failed
    python -m nba_injury.refresh --loop     # run now, then on the schedule
    python -m nba_injury.refresh --rebuild  # rebuild from the cache only (no network)

Each pass:

1. Collect: request only days that are not final yet (see ``collect``).
2. Re-parse cached PDFs if the parser version changed.
3. Build team games and stints, and run the precomputed tests.
4. Validate: all 30 teams, enough games per team in finished seasons, enough
   stints, sane values, and no finished season losing more than 5% of its
   stints compared with the version being replaced.
5. Write ``versions/<id>/`` and swap ``current`` to it atomically. On any
   failure the previous version keeps being served, and the error is recorded
   in ``state.json``.

Schedule: daily at ``NBA_REFRESH_HOUR_UTC`` (default 10, which is after the last
reports of the night, US Eastern) while a season is on, weekly on Mondays in the
offseason.
"""

from __future__ import annotations

import argparse
import datetime as dt
import logging
import os
import shutil
import sys
import time
import traceback
from pathlib import Path

import pandas as pd

from . import analysis, collect, seasons, store
from .stints import build_stints, player_observations, team_games
from .teams import TEAMS

log = logging.getLogger("nba_injury.refresh")

MAX_SHRINK = 0.05
MIN_STINTS = int(os.environ.get("NBA_MIN_STINTS", 2000))
MIN_TEAM_GAMES_FULL = 60       # per team, finished full seasons (2019-20 and 2020-21 had 63-75 and 72)
MAX_UNKNOWN_SHARE = 0.25

SOURCES = [
    {"name": "Official NBA injury reports", "publisher": "NBA (NBA.com)",
     "url": "https://official.nba.com/nba-injury-report-2025-26-season/",
     "use": "Player availability by game and the game schedule (matchups); only aggregates are published"},
]
CREDIT = {"text": "Inspired by Ayush Batra's 2023 analysis",
          "url": "https://github.com/AyushBatra01/Survival-Analysis"}


class ValidationError(Exception):
    pass


def utcnow() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0)


def eastern_today() -> dt.date:
    # US Eastern without tz database dependence: UTC-5 is close enough to pick the report day
    return (utcnow() - dt.timedelta(hours=5)).date()


def validate(stints: pd.DataFrame, tg: pd.DataFrame, cutoff: dt.date, previous: dict | None,
             coverage: dict) -> dict:
    problems = []
    if len(stints) < MIN_STINTS:
        problems.append(f"only {len(stints)} stints (floor {MIN_STINTS})")
    if (stints["days"] < 0).any():
        problems.append("negative durations")
    if not stints["event"].isin([0, 1]).all():
        problems.append("event flags outside 0/1")
    if (pd.to_datetime(stints["end"]).dt.date > cutoff).any():
        problems.append("stints ending after the data cutoff")
    unknown = 1 - tg["known"].mean() if len(tg) else 1
    if unknown > MAX_UNKNOWN_SHARE:
        problems.append(f"{unknown:.0%} of team games have unknown status")
    current = seasons.season_for(cutoff)
    per_season = {}
    for year, grp in tg.groupby("season"):
        teams = set(grp["team"])
        per_season[int(year)] = {"teams": len(teams), "team_games": int(len(grp)),
                                 "known_share": round(float(grp["known"].mean()), 4)}
        finished = not (current and current.year == year and cutoff < current.end)
        partial = seasons.label(int(year)) in coverage and coverage[seasons.label(int(year))]["first_report"] > \
            seasons.BY_YEAR[int(year)].start.isoformat()
        if finished and len(teams) != len(TEAMS):
            problems.append(f"{seasons.label(int(year))}: {len(teams)} teams")
        if finished and not partial:
            low = grp.groupby("team").size()
            low = low[low < MIN_TEAM_GAMES_FULL]
            if len(low):
                problems.append(f"{seasons.label(int(year))}: few games for {', '.join(low.index[:5])}")
    if previous:
        prev_counts = previous.get("stints_by_season", {})
        now_counts = stints.groupby("season").size()
        for year, n_prev in prev_counts.items():
            year = int(year)
            finished = not (current and current.year == year)
            n_now = int(now_counts.get(year, 0))
            if finished and n_prev and n_now < n_prev * (1 - MAX_SHRINK):
                problems.append(f"{seasons.label(year)}: {n_now} stints, down from {n_prev}")
    if problems:
        raise ValidationError("; ".join(problems))
    return per_season


def build(root: Path, cutoff: dt.date, collector: collect.Collector) -> Path:
    rows = collector.load_rows()
    if rows.empty:
        raise ValidationError("no cached report rows")
    rows = rows[(pd.to_datetime(rows["report_day"]).dt.date <= cutoff)
                & (pd.to_datetime(rows["game_date"]).dt.date <= cutoff)]
    tg = team_games(rows)
    obs = player_observations(rows, tg)
    stints = build_stints(rows, cutoff, tg=tg, obs=obs)
    cur = store.current_dir(root)
    previous = store.read_json(cur / "meta.json") if cur else None
    coverage = collector.coverage()
    per_season = validate(stints, tg, cutoff, previous, coverage)
    results = analysis.global_results(stints)

    inj = analysis.analysable(stints)
    last_games = (tg.groupby(["season", "team"])["game_date"].max().reset_index())
    meta = {
        "data_as_of": cutoff.isoformat(),
        "generated_at": utcnow().isoformat(),
        "seasons": [{"year": int(y), "label": seasons.label(int(y)), **per_season[int(y)],
                     "ongoing": bool(seasons.season_for(cutoff) and seasons.season_for(cutoff).year == y
                                     and cutoff < seasons.season_for(cutoff).end),
                     "coverage": coverage.get(seasons.label(int(y)), {}),
                     "injury_stints": int((inj["season"] == y).sum())}
                    for y in sorted(per_season)],
        "counts": {
            "report_rows": int(len(rows)), "team_games": int(len(tg)),
            "stints": int(len(stints)), "injury_stints": int(len(inj)),
            "carried_in_excluded": int(((stints["kind"] == "injury") & stints["carried_in"]).sum()),
            "non_injury_stints": int((stints["kind"] == "non_injury").sum()),
            "open_now": int(inj["open_at_cutoff"].sum()),
        },
        "stints_by_season": {str(int(k)): int(v) for k, v in stints.groupby("season").size().items()},
        "body_parts": _counts(inj, "body_part"), "severities": _counts(inj, "severity"),
        "sources": SOURCES, "credit": CREDIT,
        "method": {"horizon": analysis.HORIZON, "alpha": analysis.ALPHA, "adjustment": "holm",
                   "trade_window_days": 21, "out_statuses": ["Out", "Doubtful"]},
    }
    version = store.new_version_dir(root)
    try:
        stints.to_parquet(version / "stints.parquet", index=False)
        tg.to_parquet(version / "team_games.parquet", index=False)
        last_games.to_parquet(version / "last_games.parquet", index=False)
        store.write_json_atomic(version / "results.json", results)
        store.write_json_atomic(version / "meta.json", meta)   # written last: marks the version complete
    except Exception:
        shutil.rmtree(version, ignore_errors=True)
        raise
    return version


def _counts(df: pd.DataFrame, col: str) -> dict:
    return {str(k): int(v) for k, v in df[col].value_counts().items()}


def run_once(root: Path, offline: bool = False, base_url: str | None = None) -> bool:
    root.mkdir(parents=True, exist_ok=True)
    state = store.read_state(root)
    started = utcnow()
    state["last_attempt"] = started.isoformat()
    store.write_state(root, state)
    try:
        today = eastern_today()
        collector = collect.Collector(root, today=today,
                                      base_url=base_url or os.environ.get("NBA_REPORT_BASE", collect.BASE_URL))
        summary = {"offline": True}
        if not offline:
            summary = collector.run(until=today - dt.timedelta(days=1))
        reparsed = collector.reparse()
        cutoff = collector.complete_through(today - dt.timedelta(days=1))
        if cutoff is None:
            raise ValidationError("no complete days collected yet")
        version = build(root, cutoff, collector)
        store.swap_current(root, version)
        store.prune_versions(root)
        state.update({"last_success": utcnow().isoformat(), "last_error": None, "data_as_of": cutoff.isoformat(),
                      "current": version.name, "last_collect": summary, "reparsed": reparsed,
                      "duration_s": round((utcnow() - started).total_seconds())})
        store.write_state(root, state)
        log.info("refresh ok: data as of %s -> %s (%s)", cutoff, version.name, summary)
        return True
    except Exception as exc:
        state.update({"last_error": f"{exc.__class__.__name__}: {exc}", "last_failure": utcnow().isoformat(),
                      "duration_s": round((utcnow() - started).total_seconds())})
        store.write_state(root, state)
        log.error("refresh failed, keeping the current version: %s", exc)
        log.debug("%s", traceback.format_exc())
        return False


def next_run(now: dt.datetime, hour: int) -> dt.datetime:
    """Daily at ``hour`` UTC in season, Mondays at ``hour`` UTC otherwise."""
    cand = now.replace(hour=hour, minute=0, second=0, microsecond=0)
    if cand <= now:
        cand += dt.timedelta(days=1)
    while True:
        in_season = seasons.season_for((cand - dt.timedelta(days=1)).date()) is not None
        if in_season or cand.weekday() == 0:
            return cand
        cand += dt.timedelta(days=1)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--once", action="store_true")
    mode.add_argument("--loop", action="store_true")
    mode.add_argument("--rebuild", action="store_true", help="rebuild from the cache, no network")
    ap.add_argument("--data-dir", default=None)
    args = ap.parse_args(argv)
    logging.basicConfig(level=os.environ.get("NBA_LOG_LEVEL", "INFO"),
                        format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    root = store.data_dir(args.data_dir)
    if not args.loop:
        return 0 if run_once(root, offline=args.rebuild) else 1
    hour = int(os.environ.get("NBA_REFRESH_HOUR_UTC", 10))
    while True:
        run_once(root)
        nxt = next_run(utcnow(), hour)
        log.info("next refresh at %s", nxt.isoformat())
        while utcnow() < nxt:
            time.sleep(min(600, max(1, (nxt - utcnow()).total_seconds())))


if __name__ == "__main__":
    sys.exit(main())
