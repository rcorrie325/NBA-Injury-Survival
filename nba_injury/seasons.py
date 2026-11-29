"""Season calendar used for collection windows and season assignment.

``start`` is the first day of the regular season and ``end`` the last day we
look for reports (after the Finals). Dates outside every window are never
requested, so preseason and offseason reports are not used. The 2019-20
season has a gap for the March to July 2020 suspension.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

D = dt.date.fromisoformat


@dataclass(frozen=True)
class Season:
    year: int                      # 2018 means 2018-19
    start: dt.date
    end: dt.date
    gaps: tuple[tuple[dt.date, dt.date], ...] = field(default=())

    @property
    def label(self) -> str:
        return f"{self.year}-{(self.year + 1) % 100:02d}"

    def contains(self, day: dt.date) -> bool:
        if not (self.start <= day <= self.end):
            return False
        return not any(a <= day <= b for a, b in self.gaps)


SEASONS: tuple[Season, ...] = (
    Season(2018, D("2018-10-16"), D("2019-06-20")),
    Season(2019, D("2019-10-22"), D("2020-10-15"), ((D("2020-03-12"), D("2020-07-29")),)),
    Season(2020, D("2020-12-22"), D("2021-07-25")),
    Season(2021, D("2021-10-19"), D("2022-06-20")),
    Season(2022, D("2022-10-18"), D("2023-06-16")),
    Season(2023, D("2023-10-24"), D("2024-06-22")),
    Season(2024, D("2024-10-22"), D("2025-06-27")),
    Season(2025, D("2025-10-21"), D("2026-06-30")),
    Season(2026, D("2026-10-20"), D("2027-06-30")),
)

BY_YEAR = {s.year: s for s in SEASONS}


def season_for(day: dt.date) -> Season | None:
    for s in SEASONS:
        if s.contains(day):
            return s
    return None


def label(year: int) -> str:
    return BY_YEAR[year].label if year in BY_YEAR else f"{year}-{(year + 1) % 100:02d}"


def days(until: dt.date) -> list[dt.date]:
    """Every in-window day up to and including ``until``."""
    out = []
    for s in SEASONS:
        d = s.start
        while d <= min(s.end, until):
            if s.contains(d):
                out.append(d)
            d += dt.timedelta(days=1)
    return out
