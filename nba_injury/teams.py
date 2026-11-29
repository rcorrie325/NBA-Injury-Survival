"""The 30 NBA franchises: report abbreviations and the team names used in the reports."""

from __future__ import annotations

import re

TEAMS: dict[str, str] = {
    "ATL": "Atlanta Hawks", "BKN": "Brooklyn Nets", "BOS": "Boston Celtics", "CHA": "Charlotte Hornets",
    "CHI": "Chicago Bulls", "CLE": "Cleveland Cavaliers", "DAL": "Dallas Mavericks", "DEN": "Denver Nuggets",
    "DET": "Detroit Pistons", "GSW": "Golden State Warriors", "HOU": "Houston Rockets", "IND": "Indiana Pacers",
    "LAC": "LA Clippers", "LAL": "Los Angeles Lakers", "MEM": "Memphis Grizzlies", "MIA": "Miami Heat",
    "MIL": "Milwaukee Bucks", "MIN": "Minnesota Timberwolves", "NOP": "New Orleans Pelicans",
    "NYK": "New York Knicks", "OKC": "Oklahoma City Thunder", "ORL": "Orlando Magic",
    "PHI": "Philadelphia 76ers", "PHX": "Phoenix Suns", "POR": "Portland Trail Blazers",
    "SAC": "Sacramento Kings", "SAS": "San Antonio Spurs", "TOR": "Toronto Raptors", "UTA": "Utah Jazz",
    "WAS": "Washington Wizards",
}

_ALIASES = {"Los Angeles Clippers": "LAC", "L.A. Clippers": "LAC", "LA Lakers": "LAL"}


def _squash(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


_BY_NAME = {_squash(v): k for k, v in TEAMS.items()} | {_squash(k): v for k, v in _ALIASES.items()}


def abbr_for_name(name: str | None) -> str | None:
    """Abbreviation for a team name as printed in a report (spaces optional), else None."""
    if not name:
        return None
    return _BY_NAME.get(_squash(name))


def split_matchup(matchup: str | None) -> tuple[str, str] | None:
    """'CHA@WAS' -> ('CHA', 'WAS') (away, home); None unless both are NBA teams."""
    if not matchup:
        return None
    m = re.fullmatch(r"\s*([A-Z]{2,3})\s*@\s*([A-Z]{2,3})\s*", matchup)
    if not m or m.group(1) not in TEAMS or m.group(2) not in TEAMS:
        return None
    return m.group(1), m.group(2)
