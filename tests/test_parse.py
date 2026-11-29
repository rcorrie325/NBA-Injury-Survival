"""Parser tests on synthetic word geometry (the real PDFs are not redistributed)."""

import datetime as dt
from pathlib import Path

import pytest

from nba_injury.parse import Word, parse_pdf, rows_from_words

HEADER_NEW = [("Game", 23), ("Date", 53), ("Game", 119), ("Time", 149), ("Matchup", 200), ("Team", 264),
              ("Player", 425), ("Name", 457), ("Current", 585), ("Status", 624), ("Reason", 666)]


def line(top, *cells):
    return [Word(t, x, top) for t, x in cells]


def page_new():
    w = [Word("Injury", 289, 45), Word("Report:", 355, 45), Word("01/15/24", 438, 45), Word("11:30", 539, 45),
         Word("PM", 602, 45)]
    w += line(107, *HEADER_NEW)
    w += line(129, ("Injury/Illness", 667), ("-", 721), ("Left", 727), ("Lower", 745), ("Leg;", 772), ("Injury", 791))
    w += line(136, ("01/15/2024", 24), ("01:00", 120), ("(ET)", 145), ("HOU@PHI", 201), ("Houston", 265),
              ("Rockets", 302), ("Eason,", 426), ("Tari", 454), ("Out", 586))
    w += line(143, ("Management", 667))
    w += line(165, ("Hinton,", 426), ("Nate", 458), ("Out", 586), ("G", 667), ("League", 675), ("-", 706),
              ("Two-Way", 712))
    w += line(187, ("Philadelphia", 265), ("76ers", 317), ("NOT", 426), ("YET", 445), ("SUBMITTED", 462))
    w += line(209, ("Injury/Illness", 667), ("-", 721), ("Right", 727), ("Ankle;", 750))
    w += line(216, ("02:30(ET)", 120), ("NOP@DAL", 201), ("New", 265), ("Orleans", 285), ("Pelicans", 320),
              ("Ingram,", 426), ("Brandon", 460), ("Available", 586))
    w += line(560, ("Page", 400), ("1", 420), ("of", 430), ("2", 440))
    return w


def page_two():
    w = [Word("Injury", 289, 45), Word("Report:", 355, 45), Word("01/15/24", 438, 45), Word("11:30", 539, 45)]
    w += line(81, ("Soreness", 667))                        # continuation of the previous page's last row
    w += line(103, ("Dallas", 265), ("Mavericks", 300), ("Dončić,", 426), ("Luka", 460), ("Questionable", 586),
              ("Injury/Illness", 667), ("-", 721), ("Right", 727), ("Ankle;", 750), ("Sprain", 780))
    return w


def test_rows_from_words_new_layout():
    rows = rows_from_words([page_new(), page_two()])
    assert [r.player for r in rows] == ["Eason, Tari", "Hinton, Nate", None, "Ingram, Brandon", "Doncic, Luka"]
    eason, hinton, nys, ingram, luka = rows
    assert eason.reason == "Injury/Illness - Left Lower Leg; Injury Management"
    assert (eason.game_date, eason.matchup, eason.team, eason.status) == (dt.date(2024, 1, 15), "HOU@PHI", "HOU", "Out")
    assert hinton.team == "HOU" and hinton.reason == "G League - Two-Way"
    assert nys.team == "PHI" and nys.status == "NOT YET SUBMITTED"
    assert ingram.reason == "Injury/Illness - Right Ankle; Soreness" and ingram.team == "NOP"
    assert luka.team == "DAL" and luka.status == "Questionable" and luka.matchup == "NOP@DAL"


def test_old_layout_with_category_column():
    hdr = [("Game", 21), ("Date", 42), ("Game", 73), ("Time", 95), ("Matchup", 126), ("Team", 178),
           ("Player", 269), ("Name", 291), ("Category", 381), ("Reason", 494), ("Current", 607), ("Status", 634),
           ("Previous", 720), ("Status", 750)]
    w = line(58, *hdr)
    w += line(77, ("03/15/2019", 20), ("07:00", 72), ("(ET)", 92), ("CHA@WAS", 125), ("Charlotte", 177),
              ("Hornets", 210), ("Zeller,", 268), ("Cody", 290), ("Injury/Illness", 381), ("Left", 494),
              ("Knee", 508), ("Soreness", 526), ("Out", 606), ("Doubtful", 719))
    w += line(95, ("Chealey,", 268), ("Joe", 297), ("G", 381), ("League", 388), ("Team", 412), ("-", 494),
              ("Out", 606), ("-", 719))
    rows = rows_from_words([w])
    assert rows[0].reason == "Injury/Illness - Left Knee Soreness" and rows[0].status == "Out"
    assert rows[1].reason == "G League Team" and rows[1].team == "CHA"


LOCAL = Path(__file__).parent / "fixtures" / "local"


@pytest.mark.skipif(not any(LOCAL.glob("*.pdf")), reason="no local copies of official reports")
def test_real_reports_if_available():
    for pdf in sorted(LOCAL.glob("*.pdf")):
        stamp, rows = parse_pdf(pdf)
        assert stamp is not None and len(rows) > 50
        players = [r for r in rows if r.player]
        assert all(r.team for r in rows)
        assert sum(r.status is not None for r in players) == len(players)
