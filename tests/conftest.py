import datetime as dt

import pandas as pd
import pytest

D = dt.date.fromisoformat


def report(day, games, listings=None, nys=(), ts_hour=23):
    """Synthetic parsed rows for one report.

    games: list of (away, home); listings: {team: [(player, status, reason), ...]};
    every team also gets a G League row so its game is visible, as in real reports.
    """
    listings = listings or {}
    day = D(day) if isinstance(day, str) else day
    rows = []
    for away, home in games:
        for team in (away, home):
            base = dict(game_date=day, game_time="07:00 (ET)", matchup=f"{away}@{home}", team=team,
                        report_day=day, report_ts=pd.Timestamp(day) + pd.Timedelta(hours=ts_hour))
            if team in nys:
                rows.append(dict(base, player=None, status="NOT YET SUBMITTED", reason=None))
                continue
            rows.append(dict(base, player=f"Two-Way, {team}", status="Out", reason="G League - Two-Way"))
            for player, status, reason in listings.get(team, []):
                rows.append(dict(base, player=player, status=status, reason=reason))
    return rows


@pytest.fixture
def make_rows():
    def _make(reports):
        rows = []
        for r in reports:
            rows += report(*r) if isinstance(r, tuple) else report(**r)
        return pd.DataFrame(rows)
    return _make
