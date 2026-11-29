"""Refresh safety: failures keep the last good version; the schedule; atomic swap."""

import datetime as dt

import pandas as pd
import pytest

from nba_injury import refresh, store
from tests.test_api import synthetic_stints, write_version


def test_swap_is_atomic_and_prune_keeps_current(tmp_path):
    versions = [write_version(tmp_path, synthetic_stints(n=50)) for _ in range(5)]
    assert store.current_dir(tmp_path) == versions[-1].resolve()
    store.prune_versions(tmp_path, keep=2)
    left = sorted(p.name for p in (tmp_path / "versions").iterdir())
    assert left == sorted(v.name for v in versions[-2:])


def test_failed_refresh_keeps_last_good_data(tmp_path, monkeypatch):
    good = write_version(tmp_path, synthetic_stints(n=80))

    def boom(*a, **k):
        raise refresh.ValidationError("simulated: upstream returned garbage")

    monkeypatch.setattr(refresh, "build", boom)
    monkeypatch.setattr(refresh.collect.Collector, "run", lambda self, until=None: {"checked": 0})
    monkeypatch.setattr(refresh.collect.Collector, "complete_through", lambda self, until: dt.date(2025, 6, 30))
    assert refresh.run_once(tmp_path) is False
    assert store.current_dir(tmp_path) == good.resolve()
    state = store.read_state(tmp_path)
    assert "simulated" in state["last_error"] and state.get("last_success") is None


def test_unreachable_upstream_fails_the_pass(tmp_path):
    import httpx

    def handler(request):
        raise httpx.ConnectError("no route", request=request)

    c = refresh.collect.Collector(tmp_path, client=httpx.Client(transport=httpx.MockTransport(handler)),
                                  min_interval=0, today=dt.date(2026, 11, 2))
    c.index = {d.isoformat(): {"slot": None, "final": True, "season": None}
               for d in refresh.seasons.days(dt.date(2026, 10, 27))}
    with pytest.raises(refresh.collect.CollectError):
        c.run(until=dt.date(2026, 11, 1))


def test_validation_rejects_shrinking_finished_season():
    st = synthetic_stints(n=300)
    tg = pd.DataFrame({"team": ["BOS"] * 2, "game_date": [dt.date(2023, 11, 1)] * 2, "known": [True, True],
                       "season": [2023, 2023]})
    prev = {"stints_by_season": {"2023": 10_000}}
    refresh.MIN_STINTS, old = 1, refresh.MIN_STINTS
    try:
        with pytest.raises(refresh.ValidationError, match="down from"):
            refresh.validate(st, tg, dt.date(2026, 11, 27), prev, {})
    finally:
        refresh.MIN_STINTS = old


def test_schedule_daily_in_season_weekly_offseason():
    in_season = refresh.next_run(dt.datetime(2026, 11, 28, 12, 0, tzinfo=dt.timezone.utc), 10)
    assert in_season == dt.datetime(2026, 11, 29, 10, 0, tzinfo=dt.timezone.utc)
    off = refresh.next_run(dt.datetime(2026, 8, 5, 12, 0, tzinfo=dt.timezone.utc), 10)   # a Wednesday in August
    assert off.weekday() == 0 and off.date() == dt.date(2026, 8, 10)
