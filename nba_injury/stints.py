"""Build absences ("stints") from report rows.

Definitions (all dates are game dates, in days):

* **Team games.** Every (team, date) that appears in a report matchup. Same-day
  reports are preferred, so next-day previews are only used when a day's own
  report is missing. A team game's **status is known** if some report lists
  that team for that game as submitted (players listed, or nobody listed).
  Otherwise ("NOT YET SUBMITTED" in every report) it is **unknown**. For each
  known team game we use the latest report in which it was submitted.
* **Out.** A player is out for a game if listed Out or Doubtful there, for an
  injury or non-injury reason. Roster reasons (G League, two-way, trade
  pending, suspension) are never absences.
* **Stint.** It starts at the first team game a player is out. It continues
  through later games of his team where he is still out. Games with unknown
  status are skipped: they neither extend nor end it.
* **Return (event).** The first later team game with known status where he is
  *not* out (not listed, or listed Questionable, Probable or Available).
  ``days = return_date - start_date``.
* **Trades.** If the player turns up out for a *different* team within
  ``TRADE_WINDOW_DAYS`` of his last out game with the same body part, the
  apparent "return" was a roster move. The stint continues on the new team.
* **Censoring.** If no later known team game exists in the same season
  segment, the stint is right-censored at its last out game:
  ``days = last_out_date - start_date``. If that game was the team's
  actual last game of the season, the stint is **season-ending**. In the
  ongoing season, a stint still open at the data cutoff is censored at the
  cutoff date, because he cannot have returned before his team's next game.
  There are no added days and no off-by-one.
* **Left truncation.** A stint already in progress at a team's first known
  game of a season segment (opening night, the 2020 restart, or the first
  archived 2018-19 report) has an unknown start. It is flagged
  ``carried_in`` and left out of the analysis.

Classification (kind, body part, severity) uses the reason at the stint's
first game. If that reason names no body part or severity, it uses the first
reason in the stint's first three out games that does. Information from late
in an absence (for example a later "surgery") is never used, because long
stints would get more chances to be reclassified.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

import pandas as pd

from . import seasons
from .classify import UNSPECIFIED, classify
from .teams import TEAMS, split_matchup

OUT_STATUSES = {"Out", "Doubtful"}
TRADE_WINDOW_DAYS = 21          # max days from last out game (old team) to first out game (new team)
TRADE_AFTER_RETURN_DAYS = 10    # ...and at most this long after the apparent return
CLASSIFY_WINDOW = 3

STINT_COLUMNS = [
    "player", "team", "season", "segment", "start", "end", "days", "event", "season_ending",
    "carried_in", "open_at_cutoff", "kind", "body_part", "severity", "games_out", "teams",
]


def segment_of(day: dt.date) -> tuple[int, int] | None:
    """(season year, segment index); segments split a season at its gaps."""
    s = seasons.season_for(day)
    if s is None:
        return None
    idx = sum(1 for a, b in s.gaps if day > b)
    return s.year, idx


def _as_date(x) -> dt.date:
    if isinstance(x, dt.datetime):
        return x.date()
    if isinstance(x, dt.date):
        return x
    return pd.Timestamp(x).date()


def team_games(rows: pd.DataFrame) -> pd.DataFrame:
    """One row per (team, game_date): ``known`` status and the report used."""
    df = rows.copy()
    df["game_date"] = df["game_date"].map(_as_date)
    df["report_day"] = df["report_day"].map(_as_date)
    df = df[df["matchup"].notna()]
    recs = []
    for (gdate, matchup, rday, rts), grp in df.groupby(["game_date", "matchup", "report_day", "report_ts"], sort=False):
        teams = split_matchup(matchup)
        if teams is None:
            continue
        for team in teams:
            mine = grp[grp["team"] == team]
            nys = (mine["status"] == "NOT YET SUBMITTED").any()
            recs.append({"team": team, "game_date": gdate, "report_day": rday, "report_ts": rts,
                         "submitted": not nys, "same_day": rday == gdate})
    if not recs:
        return pd.DataFrame(columns=["team", "game_date", "known", "report_ts", "season", "segment"])
    obs = pd.DataFrame(recs)
    # a game seen in a same-day report is real; preview-only games are kept only when the day has no own report
    own_days = set(df["report_day"])
    obs = obs[obs["same_day"] | ~obs["game_date"].isin(own_days)]
    out = []
    for (team, gdate), grp in obs.groupby(["team", "game_date"]):
        sub = grp[grp["submitted"]]
        if len(sub):
            out.append({"team": team, "game_date": gdate, "known": True, "report_ts": sub["report_ts"].max()})
        else:
            out.append({"team": team, "game_date": gdate, "known": False, "report_ts": pd.NaT})
    tg = pd.DataFrame(out)
    seg = tg["game_date"].map(segment_of)
    tg = tg[seg.notna()].copy()
    seg = seg[seg.notna()]
    tg["season"] = [s[0] for s in seg]
    tg["segment"] = [s[1] for s in seg]
    return tg.sort_values(["team", "game_date"]).reset_index(drop=True)


def player_observations(rows: pd.DataFrame, tg: pd.DataFrame) -> pd.DataFrame:
    """Listings from the chosen report of each known team game, with classification."""
    df = rows[rows["player"].notna() & rows["team"].isin(TEAMS.keys())].copy()
    df["game_date"] = df["game_date"].map(_as_date)
    known = tg[tg["known"]][["team", "game_date", "report_ts"]]
    df = df.merge(known, on=["team", "game_date", "report_ts"], how="inner")
    df = df.drop_duplicates(["team", "game_date", "player"], keep="last")
    cls = df["reason"].map(classify)
    df["kind"] = [c.kind for c in cls]
    df["body_part"] = [c.body_part for c in cls]
    df["severity"] = [c.severity for c in cls]
    df["out"] = df["status"].isin(OUT_STATUSES) & df["kind"].isin(["injury", "non_injury"])
    return df[["player", "team", "game_date", "status", "reason", "kind", "body_part", "severity", "out"]]


@dataclass
class _Open:
    player: str
    team: str
    season: int
    segment: int
    start: dt.date
    last_out: dt.date
    first_obs: list
    teams: list
    games_out: int


def build_stints(rows: pd.DataFrame, cutoff: dt.date, tg: pd.DataFrame | None = None,
                 obs: pd.DataFrame | None = None) -> pd.DataFrame:
    """All stints. ``cutoff`` is the last day whose reports are included."""
    tg = team_games(rows) if tg is None else tg
    obs = player_observations(rows, tg) if obs is None else obs
    current_season = seasons.season_for(cutoff)
    ongoing = current_season.year if current_season and cutoff < current_season.end else None

    # per team and segment: sorted games, known flags, first known game, last game
    games: dict[tuple[str, int, int], list[tuple[dt.date, bool]]] = {}
    for (team, season, segment), grp in tg.groupby(["team", "season", "segment"]):
        games[(team, season, segment)] = list(zip(grp["game_date"], grp["known"]))
    first_known = {k: next((d for d, kn in v if kn), None) for k, v in games.items()}
    last_game = {k: v[-1][0] for k, v in games.items()}
    seg_has_later = {}  # does the season continue after this segment (for the 2020 hiatus)?
    for (team, season, segment) in games:
        seg_has_later[(team, season, segment)] = any(
            t == team and s == season and g > segment for (t, s, g) in games)

    outs = obs[obs["out"]].copy()
    out_index = {(r.player, r.team, r.game_date): r for r in outs.itertuples(index=False)}
    by_player: dict[str, list] = {}
    for r in outs.sort_values("game_date").itertuples(index=False):
        by_player.setdefault(r.player, []).append(r)

    stints = []
    for player, plist in by_player.items():
        used: set[tuple[str, dt.date]] = set()
        i = 0
        while i < len(plist):
            first = plist[i]
            if (first.team, first.game_date) in used:
                i += 1
                continue
            seg = segment_of(first.game_date)
            if seg is None:
                i += 1
                continue
            st = _Open(player, first.team, seg[0], seg[1], first.game_date, first.game_date,
                       [first], [first.team], 1)
            used.add((first.team, first.game_date))
            carried_in = first_known.get((first.team, seg[0], seg[1])) is not None and \
                first.game_date <= first_known[(first.team, seg[0], seg[1])]
            event_date = None
            while True:
                key = (st.team, st.season, st.segment)
                later = [(d, kn) for d, kn in games.get(key, []) if d > st.last_out]
                ret = None
                for d, kn in later:
                    if not kn:
                        continue
                    if (player, st.team, d) in out_index:
                        rec = out_index[(player, st.team, d)]
                        st.last_out = d
                        st.games_out += 1
                        used.add((st.team, d))
                        if len(st.first_obs) < CLASSIFY_WINDOW:
                            st.first_obs.append(rec)
                        continue
                    ret = d
                    break
                # trade / roster move: out for another team soon after, same body part
                moved = _next_elsewhere(plist, st, used)
                if moved is not None and (ret is None or moved.game_date <= ret + dt.timedelta(days=TRADE_AFTER_RETURN_DAYS)):
                    st.team = moved.team
                    st.teams.append(moved.team)
                    st.last_out = moved.game_date
                    st.games_out += 1
                    used.add((moved.team, moved.game_date))
                    continue
                event_date = ret
                break
            stints.append(_finish(st, event_date, carried_in, last_game, seg_has_later, ongoing, cutoff, games))
            i += 1
    if not stints:
        return pd.DataFrame(columns=STINT_COLUMNS)
    return pd.DataFrame(stints)[STINT_COLUMNS]


def _next_elsewhere(plist, st: _Open, used):
    base = st.first_obs[0].body_part
    for r in plist:
        if r.game_date <= st.last_out or (r.team, r.game_date) in used:
            continue
        if r.game_date > st.last_out + dt.timedelta(days=TRADE_WINDOW_DAYS):
            return None
        if r.team == st.team:
            return None  # a later out game on the same team is a new stint, not a trade
        if segment_of(r.game_date) != (st.season, st.segment):
            return None
        if base == UNSPECIFIED or r.body_part == UNSPECIFIED or r.body_part == base:
            return r
        return None
    return None


def _finish(st: _Open, event_date, carried_in, last_game, seg_has_later, ongoing, cutoff, games) -> dict:
    first = st.first_obs[0]
    kind = first.kind
    part = next((o.body_part for o in st.first_obs if o.body_part != UNSPECIFIED), UNSPECIFIED)
    sev = next((o.severity for o in st.first_obs if o.severity != UNSPECIFIED), UNSPECIFIED)
    key = (st.team, st.season, st.segment)
    open_at_cutoff = False
    season_ending = False
    if event_date is not None:
        end, event = event_date, 1
    else:
        event = 0
        end = st.last_out
        team_done = last_game.get(key) is not None and st.last_out >= last_game[key]
        no_later_games = not any(d > st.last_out for d, _ in games.get(key, []))
        if st.season == ongoing and no_later_games and not seg_has_later.get(key, False):
            # season still running and his team has not played since: he had not returned by the cutoff
            end, open_at_cutoff = cutoff, True
        elif team_done and not seg_has_later.get(key, False):
            season_ending = True
    return {
        "player": st.player, "team": st.team, "season": st.season, "segment": st.segment,
        "start": st.start, "end": end, "days": (end - st.start).days, "event": event,
        "season_ending": season_ending, "carried_in": bool(carried_in), "open_at_cutoff": open_at_cutoff,
        "kind": kind, "body_part": part if kind == "injury" else UNSPECIFIED,
        "severity": sev if kind == "injury" else UNSPECIFIED, "games_out": st.games_out,
        "teams": "/".join(dict.fromkeys(st.teams)),
    }
