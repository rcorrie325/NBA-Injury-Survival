"""Stint building and censoring on small synthetic report sets (2022-23 season)."""

import datetime as dt

import pytest

from nba_injury.stints import build_stints, team_games

D = dt.date.fromisoformat
G = [("BOS", "NYK")]
SPRAIN = "Injury/Illness - Left Ankle; Sprain"
KNEE = "Injury/Illness - Right Knee; Soreness"
AFTER_SEASON = D("2023-07-01")


def one(stints, player):
    rows = stints[stints["player"] == player]
    assert len(rows) == 1, rows
    return rows.iloc[0]


@pytest.fixture
def season(make_rows):
    reports = [
        ("2022-10-18", G, {"BOS": [("Opener, Out", "Out", SPRAIN)]}),
        ("2022-10-21", G, {"BOS": [("Ankle, Player", "Out", SPRAIN), ("Gap, Player", "Out", SPRAIN),
                                   ("Traded, Player", "Out", KNEE), ("Opener, Out", "Out", SPRAIN)]}),
        ("2022-10-24", G, {"BOS": [("Ankle, Player", "Doubtful", SPRAIN)]}, ("BOS",)),   # BOS not submitted
        ("2022-10-27", G, {"BOS": [("Gap, Player", "Out", SPRAIN)],
                            "NYK": [("Traded, Player", "Out", "Injury/Illness - Right knee soreness")]}),
        ("2022-10-30", G, {"BOS": [("Gap, Player", "Available", SPRAIN)],
                            "NYK": [("Final, Player", "Out", "Injury/Illness - Right Achilles; Tear")]}),
        ("2022-11-02", G, {"NYK": [("Final, Player", "Out", "Injury/Illness - Right Achilles; Tear")]}),
    ]
    return make_rows(reports)


def test_team_games_known_and_unknown(season):
    tg = team_games(season)
    bos = tg[tg["team"] == "BOS"].set_index("game_date")["known"]
    assert len(bos) == 6
    assert bool(bos[D("2022-10-24")]) is False and bool(bos[D("2022-10-21")]) is True


def test_return_is_first_known_game_not_out(season):
    st = build_stints(season, AFTER_SEASON)
    # out 10-21; 10-24 unknown for BOS (skipped); not listed 10-27 -> returned 10-27
    s = one(st, "Ankle, Player")
    assert (s["start"], s["end"], s["days"], s["event"]) == (D("2022-10-21"), D("2022-10-27"), 6, 1)


def test_unknown_games_neither_extend_nor_end(season):
    s = one(build_stints(season, AFTER_SEASON), "Gap, Player")
    assert s["end"] == D("2022-10-30") and s["days"] == 9 and s["event"] == 1
    assert s["games_out"] == 2      # 10-21 and 10-27 (10-24 unknown)


def test_season_end_censoring_is_exact(season):
    s = one(build_stints(season, AFTER_SEASON), "Final, Player")
    # NYK's last game is 11-02: censored there, 3 days after the start (the original added 2 days)
    assert s["event"] == 0 and s["end"] == D("2022-11-02") and s["days"] == 3
    assert bool(s["season_ending"]) is True and bool(s["open_at_cutoff"]) is False
    assert (s["body_part"], s["severity"]) == ("Achilles", "Tear/Rupture")


def test_carried_in_at_opening_night(season):
    s = one(build_stints(season, AFTER_SEASON), "Opener, Out")
    assert bool(s["carried_in"]) is True


def test_trade_continues_the_stint(season):
    s = one(build_stints(season, AFTER_SEASON), "Traded, Player")
    assert s["teams"] == "BOS/NYK" and s["start"] == D("2022-10-21")
    assert s["end"] == D("2022-10-30") and s["event"] == 1 and s["days"] == 9


def test_roster_rows_are_not_absences(season):
    st = build_stints(season, AFTER_SEASON)
    assert not st["player"].str.startswith("Two-Way").any()


def test_open_stint_censored_at_cutoff(make_rows):
    rows = make_rows([
        ("2022-10-18", G, {}),
        ("2022-10-21", G, {"BOS": [("Still, Out", "Out", SPRAIN)]}),
        ("2022-10-24", G, {"BOS": [("Still, Out", "Out", SPRAIN)]}),
    ])
    cutoff = D("2022-10-26")   # in season, BOS has not played since 10-24
    s = one(build_stints(rows, cutoff), "Still, Out")
    assert s["event"] == 0 and bool(s["open_at_cutoff"]) and s["end"] == cutoff and s["days"] == 5
    assert bool(s["season_ending"]) is False


def test_non_injury_bucket(make_rows):
    rows = make_rows([
        ("2022-10-18", G, {}),
        ("2022-10-21", G, {"BOS": [("Sick, Player", "Out", "Injury/Illness - Illness"),
                                   ("Away, Player", "Out", "Personal Reasons")]}),
        ("2022-10-24", G, {}),
    ])
    st = build_stints(rows, AFTER_SEASON)
    assert set(st["kind"]) == {"non_injury"}
    assert (st["body_part"] == "Unspecified").all()


def test_hiatus_censors_before_the_2020_suspension(make_rows):
    rows = make_rows([
        ("2020-03-08", G, {}),
        ("2020-03-10", G, {"BOS": [("Pre, Pause", "Out", SPRAIN)]}),
        ("2020-07-31", G, {"BOS": [("Pre, Pause", "Out", SPRAIN)]}),
        ("2020-08-02", G, {}),
    ])
    st = build_stints(rows, AFTER_SEASON)
    pre = st[(st["player"] == "Pre, Pause") & (st["start"] == D("2020-03-10"))].iloc[0]
    assert pre["event"] == 0 and pre["days"] == 0 and bool(pre["season_ending"]) is False
    post = st[(st["player"] == "Pre, Pause") & (st["start"] == D("2020-07-31"))].iloc[0]
    assert bool(post["carried_in"]) is True     # restart: true start unknown


def test_next_day_preview_does_not_override_same_day_report(make_rows):
    preview = dict(day="2022-10-21", games=G, listings={"BOS": [("Late, Scratch", "Probable", SPRAIN)]}, ts_hour=10)
    rows = make_rows([
        ("2022-10-18", G, {}),
        preview,
        ("2022-10-21", G, {"BOS": [("Late, Scratch", "Out", SPRAIN)]}),
        ("2022-10-24", G, {}),
    ])
    s = one(build_stints(rows, AFTER_SEASON), "Late, Scratch")   # the latest submitted report wins
    assert s["start"] == D("2022-10-21") and s["days"] == 3
