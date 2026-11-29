"""Polite, incremental collection of the official NBA injury reports.

The league publishes its injury report as PDFs at
``https://ak-static.cms.nba.com/referee/injury/Injury-Report_<date>_<slot>.pdf``
several times per game day. robots.txt on that host allows the path and asks
for ``Crawl-Delay: 1``. For each day in a season window we take the latest
report of the day (trying time slots from late to early) and cache:

* the PDF under ``cache/pdf/`` (never published or committed), and
* its parsed rows under ``cache/rows/<date>.parquet``.

``cache/index.json`` records, per day, which slot was used and whether the
day is final. A day is final once it is at least ``FINAL_AFTER_DAYS`` old:
the archive no longer changes, so final days (found or missing) are never
requested again. That makes every run after the first incremental.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import os
import time
from collections import Counter, defaultdict
from pathlib import Path

import httpx
import pandas as pd

from . import parse, seasons
from .store import write_json_atomic
from .teams import split_matchup

log = logging.getLogger("nba_injury.collect")

BASE_URL = "https://ak-static.cms.nba.com/referee/injury/"
USER_AGENT = "NBA-Injury-Survival/1.0 (personal research; +https://github.com/rcorrie325/NBA-Injury-Survival)"
MIN_INTERVAL = 1.1            # seconds between requests (robots.txt Crawl-Delay: 1)
FINAL_AFTER_DAYS = 3
OLD_SLOTS = ("11PM", "10PM", "09PM", "08PM", "07PM", "06PM", "05PM", "01PM")
NEW_SLOTS = ("11_45PM", "11_30PM", "11_00PM", "10_00PM", "09_00PM", "08_00PM", "05_00PM", "01_00PM")
NEW_FORMAT_FROM = dt.date(2025, 7, 1)    # some time in 2025-26 the slot names gained minutes
OLD_FORMAT_UNTIL = dt.date(2026, 7, 1)
SKIP_AFTER_MISSES = 12        # a slot that never hit in a season but missed on this many found-days is skipped
MAX_CONSECUTIVE_ERRORS = 5
MAX_PDF_BYTES = 8 * 1024 * 1024


class CollectError(Exception):
    pass


def report_url(day: dt.date, slot: str, base: str = BASE_URL) -> str:
    return f"{base.rstrip('/')}/Injury-Report_{day.isoformat()}_{slot}.pdf"


def candidate_slots(day: dt.date, prefer_new: bool = False) -> list[str]:
    """Slots to try for ``day``, latest first. In the 2025-26 transition both
    naming formats are possible; the one that worked last is tried first."""
    new = list(NEW_SLOTS) if day >= NEW_FORMAT_FROM else []
    old = list(OLD_SLOTS) if day < OLD_FORMAT_UNTIL else []
    return new + old if prefer_new else old + new


ROW_COLUMNS = ["game_date", "game_time", "matchup", "team", "player", "status", "reason", "report_day", "report_ts"]


def rows_frame(rows: list[parse.Row], report_day: dt.date, stamp: dt.datetime | None) -> pd.DataFrame:
    df = pd.DataFrame([r.__dict__ for r in rows], columns=[c for c in ROW_COLUMNS if c not in ("report_day", "report_ts")])
    df["report_day"] = report_day
    df["report_ts"] = pd.Timestamp(stamp) if stamp else pd.Timestamp(report_day)
    return df[ROW_COLUMNS]


def nba_rows(rows: list[parse.Row]) -> list[parse.Row]:
    """Drop rows of non-NBA games (All-Star weekend: Rising Stars, All-Star teams)."""
    return [r for r in rows if split_matchup(r.matchup) is not None]


def validate_report(rows: list[parse.Row], stamp: dt.datetime | None, day: dt.date) -> None:
    """Raise CollectError unless the parsed report looks like the report for ``day``.

    A report with no NBA rows left (an All-Star weekend day) is valid and empty."""
    if stamp is not None and stamp.date() != day:
        raise CollectError(f"report for {day} is stamped {stamp:%Y-%m-%d}")
    if not rows:
        return
    with_team = sum(r.team is not None for r in rows)
    if with_team < 0.95 * len(rows):
        raise CollectError(f"report for {day}: {len(rows) - with_team} of {len(rows)} rows have no team")
    players = [r for r in rows if r.player]
    if players and sum(r.status is not None for r in players) < 0.95 * len(players):
        raise CollectError(f"report for {day}: too many rows without a status")
    if any(r.game_date is None for r in rows):
        raise CollectError(f"report for {day}: rows without a game date")
    if any(abs((r.game_date - day).days) > 2 for r in rows):
        raise CollectError(f"report for {day}: game dates far from the report date")


class Collector:
    def __init__(self, root: Path, client: httpx.Client | None = None, base_url: str = BASE_URL,
                 min_interval: float = MIN_INTERVAL, today: dt.date | None = None,
                 max_requests: int | None = None):
        self.root = Path(root)
        self.cache = self.root / "cache"
        self.base_url = base_url
        self.min_interval = min_interval
        self.today = today or dt.date.today()
        self.max_requests = max_requests
        self.requests = 0
        self._last = 0.0
        self.client = client or httpx.Client(
            headers={"User-Agent": USER_AGENT, "Accept": "application/pdf"},
            timeout=httpx.Timeout(45.0, connect=15.0), follow_redirects=False,
        )
        self.index: dict[str, dict] = {}
        try:
            self.index = json.loads((self.cache / "index.json").read_text())
        except (FileNotFoundError, json.JSONDecodeError):
            self.index = {}

    # ---- helpers ---------------------------------------------------------
    def _save_index(self) -> None:
        write_json_atomic(self.cache / "index.json", self.index)

    def _get(self, url: str) -> httpx.Response:
        if self.max_requests is not None and self.requests >= self.max_requests:
            raise CollectError("request budget exhausted")
        wait = self.min_interval - (time.monotonic() - self._last)
        if wait > 0:
            time.sleep(wait)
        self._last = time.monotonic()
        self.requests += 1
        return self.client.get(url)

    def _skipped_slots(self, season_year: int) -> set[str]:
        """Slots that never produced a report this season although other slots did, many times."""
        hits, found_days = Counter(), 0
        misses: Counter = Counter()
        for day, entry in self.index.items():
            if entry.get("season") != season_year or not entry.get("slot"):
                continue
            found_days += 1
            hits[entry["slot"]] += 1
            for s in entry.get("missed", []):
                misses[s] += 1
        return {s for s, n in misses.items() if n >= SKIP_AFTER_MISSES and hits[s] == 0}

    def _prefer_new(self) -> bool:
        found = [(d, e["slot"]) for d, e in self.index.items() if e.get("slot")]
        return bool(found) and "_" in max(found)[1]

    def fetch_day(self, day: dt.date) -> str | None:
        """Fetch the latest report of ``day``; returns its slot or None if there is none."""
        season = seasons.season_for(day)
        skip = self._skipped_slots(season.year) if season else set()
        missed: list[str] = []
        for slot in candidate_slots(day, prefer_new=self._prefer_new()):
            if slot in skip:
                continue
            url = report_url(day, slot, self.base_url)
            resp = self._get(url)
            if resp.status_code in (403, 404):
                missed.append(slot)
                continue
            if resp.status_code != 200:
                raise httpx.HTTPStatusError(f"HTTP {resp.status_code} for {url}", request=resp.request, response=resp)
            body = resp.content
            if not body.startswith(b"%PDF") or len(body) > MAX_PDF_BYTES:
                raise CollectError(f"{url}: not a PDF ({len(body)} bytes)")
            pdf_path = self.cache / "pdf" / f"{day.isoformat()}_{slot}.pdf"
            pdf_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = pdf_path.with_suffix(".tmp")
            tmp.write_bytes(body)
            stamp, rows = parse.parse_pdf(tmp)
            rows = nba_rows(rows)
            validate_report(rows, stamp, day)
            os.replace(tmp, pdf_path)
            out = self.cache / "rows" / f"{day.isoformat()}.parquet"
            out.parent.mkdir(parents=True, exist_ok=True)
            frame = rows_frame(rows, day, stamp)
            tmp_rows = out.with_suffix(".tmp")
            frame.to_parquet(tmp_rows, index=False)
            os.replace(tmp_rows, out)
            self._record(day, slot, missed, season)
            return slot
        self._record(day, None, missed, season)
        return None

    def _record(self, day: dt.date, slot: str | None, missed: list[str], season) -> None:
        self.index[day.isoformat()] = {
            "slot": slot, "missed": missed, "season": season.year if season else None,
            "parser": parse.PARSER_VERSION,
            "checked": dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat(),
            "final": (self.today - day).days >= FINAL_AFTER_DAYS,
        }

    def pending_days(self, until: dt.date) -> list[dt.date]:
        out = []
        for day in seasons.days(until):
            entry = self.index.get(day.isoformat())
            if entry is None or not entry.get("final"):
                out.append(day)
        return out

    def run(self, until: dt.date | None = None, save_every: int = 10) -> dict:
        """Fetch every pending day up to ``until`` (default: yesterday). Returns a summary."""
        until = until or (self.today - dt.timedelta(days=1))
        todo = self.pending_days(until)
        log.info("collect: %d day(s) to check up to %s", len(todo), until)
        found = missing = errors = consecutive = 0
        for n, day in enumerate(todo, 1):
            try:
                slot = self.fetch_day(day)
                consecutive = 0
                if slot:
                    found += 1
                else:
                    missing += 1
            except (httpx.HTTPError, CollectError, parse.ParseError) as exc:
                if isinstance(exc, CollectError) and "budget" in str(exc):
                    break
                errors += 1
                consecutive += 1
                log.warning("collect: %s failed: %s", day, exc)
                if consecutive >= MAX_CONSECUTIVE_ERRORS:
                    self._save_index()
                    raise CollectError(f"{consecutive} consecutive failures, last: {exc}") from exc
            if n % save_every == 0:
                self._save_index()
                log.info("collect: %d/%d days checked (%d found, %d missing, %d errors, %d requests)",
                         n, len(todo), found, missing, errors, self.requests)
        self._save_index()
        if todo and errors == len(todo):
            raise CollectError(f"all {errors} day(s) failed; upstream unreachable?")
        return {"checked": len(todo), "found": found, "missing": missing, "errors": errors,
                "requests": self.requests, "until": until.isoformat()}

    def reparse(self) -> int:
        """Re-parse cached PDFs written by an older parser (no network). Returns the count."""
        n = 0
        for day, entry in sorted(self.index.items()):
            if not entry.get("slot") or entry.get("parser", 1) == parse.PARSER_VERSION:
                continue
            pdf = self.cache / "pdf" / f"{day}_{entry['slot']}.pdf"
            if not pdf.is_file():
                continue
            stamp, rows = parse.parse_pdf(pdf)
            rows = nba_rows(rows)
            d = dt.date.fromisoformat(day)
            validate_report(rows, stamp, d)
            out = self.cache / "rows" / f"{day}.parquet"
            tmp = out.with_suffix(".tmp")
            rows_frame(rows, d, stamp).to_parquet(tmp, index=False)
            os.replace(tmp, out)
            entry["parser"] = parse.PARSER_VERSION
            n += 1
        if n:
            self._save_index()
        return n

    def complete_through(self, until: dt.date) -> dt.date | None:
        """Last day D such that every in-window day up to D has been checked."""
        last = None
        for day in seasons.days(until):
            if day.isoformat() not in self.index:
                break
            last = day
        return last

    # ---- reading the cache ---------------------------------------------
    def load_rows(self) -> pd.DataFrame:
        frames = []
        for day, entry in sorted(self.index.items()):
            if not entry.get("slot"):
                continue
            path = self.cache / "rows" / f"{day}.parquet"
            if path.is_file():
                frame = pd.read_parquet(path)
                if len(frame):
                    frames.append(frame)
        if not frames:
            return pd.DataFrame(columns=ROW_COLUMNS)
        return pd.concat(frames, ignore_index=True)

    def coverage(self) -> dict:
        by_season: dict[int, list[str]] = defaultdict(list)
        for day, entry in self.index.items():
            if entry.get("slot") and entry.get("season") is not None:
                by_season[entry["season"]].append(day)
        return {seasons.label(y): {"first_report": min(d), "last_report": max(d), "report_days": len(d)}
                for y, d in sorted(by_season.items())}
