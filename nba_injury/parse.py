"""Turn one official NBA injury report PDF into rows.

The reports are tables without cell borders. Wrapped text (mostly the
Reason column) is printed on extra lines that are vertically centred on the
row they belong to, so every row is anchored on the line that carries the
player name or status, and each extra line is attached to the nearest
anchor on the same page. Game date, time, matchup and team are printed only
on the first row of their group and are filled down.

Two layouts exist:

* 2018-19 and early 2019-20: ``... Player Name | Category | Reason | Current Status | Previous Status``
* later: ``... Player Name | Current Status | Reason`` where Reason reads
  ``Injury/Illness - Left Knee; Sprain`` or ``G League - Two-Way`` etc.

Both are normalised to a single ``reason`` string in the later style.
"""

from __future__ import annotations

import datetime as dt
import re
import unicodedata
from dataclasses import dataclass
from typing import Iterable

from .teams import abbr_for_name, split_matchup

PARSER_VERSION = 1   # bump to re-parse every cached PDF on the next refresh (no network)
STATUSES = ("Out", "Doubtful", "Questionable", "Probable", "Available")
LABELS = {
    "gamedate": "game_date", "gametime": "game_time", "matchup": "matchup", "team": "team",
    "playername": "player", "category": "category", "reason": "reason",
    "currentstatus": "status", "previousstatus": "previous_status",
}
NYS = "NOTYETSUBMITTED"
ORPHAN_GAP = 12.0  # points; a wrapped line sits ~7pt from its row


@dataclass
class Word:
    text: str
    x0: float
    top: float
    page: int = 0


@dataclass
class Row:
    game_date: dt.date | None
    game_time: str | None
    matchup: str | None
    team: str | None          # abbreviation
    player: str | None        # "Last, First" as printed (None for NOT YET SUBMITTED rows)
    status: str | None        # one of STATUSES, or "NOT YET SUBMITTED"
    reason: str | None


class ParseError(Exception):
    pass


def squash(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9]", "", text).lower()


def clean_name(name: str) -> str:
    name = unicodedata.normalize("NFKD", name)
    name = "".join(c for c in name if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", name).strip()


def _lines(words: list[Word], tol: float = 2.0) -> list[list[Word]]:
    out: list[list[Word]] = []
    for w in sorted(words, key=lambda w: (w.top, w.x0)):
        if out and abs(out[-1][0].top - w.top) <= tol:
            out[-1].append(w)
        else:
            out.append([w])
    return [sorted(line, key=lambda w: w.x0) for line in out]


def _header(lines: list[list[Word]]) -> tuple[int, dict[str, float]] | None:
    """Index of the header line and the x where each column starts."""
    for i, line in enumerate(lines):
        if "playername" not in squash(" ".join(w.text for w in line)):
            continue
        cols: dict[str, float] = {}
        acc, start = "", None
        for w in line:
            if start is None:
                start = w.x0
            acc += squash(w.text)
            if acc in LABELS:
                cols[LABELS[acc]] = start - 2.0
                acc, start = "", None
            elif not any(lbl.startswith(acc) for lbl in LABELS):
                acc, start = "", None
        if {"matchup", "team", "player", "status", "reason"} <= cols.keys():
            return i, cols
    return None


def _column(x: float, cols: dict[str, float]) -> str:
    best, best_x = "game_date", -1e9
    for name, cx in cols.items():
        if cx <= x and cx > best_x:
            best, best_x = name, cx
    return best


def _status(text: str) -> str | None:
    for s in STATUSES:
        if re.search(rf"\b{s}\b", text):
            return s
    return None


def report_time(words: Iterable[Word]) -> dt.datetime | None:
    text = " ".join(w.text for w in words)
    m = re.search(r"Injury\s*Report:\s*(\d{2}/\d{2}/\d{2})\s*(\d{1,2}:\d{2})\s*(AM|PM)", text)
    if not m:
        return None
    return dt.datetime.strptime(f"{m.group(1)} {m.group(2)} {m.group(3)}", "%m/%d/%y %I:%M %p")


def rows_from_words(pages: list[list[Word]]) -> list[Row]:
    """Parse words grouped by page into rows (pure function, used by tests).

    Only the first page carries the column header; later pages reuse its
    column positions. A wrapped cell can continue at the top of the next
    page: fragments above a page's first anchor that sit clearly apart from
    it are appended to the previous page's last row.
    """
    records: list[dict[str, list[tuple[float, str]]]] = []
    cols: dict[str, float] | None = None
    for words in pages:
        lines = _lines(words)
        head = _header(lines)
        if head is not None:
            hi, cols = head
            body = lines[hi + 1:]
        elif cols is not None:
            body = lines
        else:
            continue
        body = [ln for ln in body
                if not re.fullmatch(r"page\d+of\d+", squash(" ".join(w.text for w in ln)))
                and "injuryreport" not in squash(" ".join(w.text for w in ln))]
        cells: list[tuple[float, dict[str, str]]] = []
        for ln in body:
            parts: dict[str, list[str]] = {}
            for w in ln:
                parts.setdefault(_column(w.x0, cols), []).append(w.text)
            cells.append((ln[0].top, {k: " ".join(v) for k, v in parts.items()}))

        def is_anchor(c: dict[str, str]) -> bool:
            joined = squash(" ".join(c.values()))
            return bool(c.get("player")) or _status(c.get("status", "")) is not None or NYS.lower() in joined

        anchors = [i for i, (_, c) in enumerate(cells) if is_anchor(c)]
        if not anchors:
            continue
        first_top = cells[anchors[0]][0]
        groups: dict[int, list[tuple[float, dict[str, str]]]] = {i: [cells[i]] for i in anchors}
        for i, (top, c) in enumerate(cells):
            if i in groups:
                continue
            if i < anchors[0] and records and first_top - top > ORPHAN_GAP:
                for k, v in c.items():
                    records[-1].setdefault(k, []).append((1e9 + top, v))
                continue
            nearest = min(anchors, key=lambda a: (abs(cells[a][0] - top), a))
            groups[nearest].append((top, c))
        for a in anchors:
            rec: dict[str, list[tuple[float, str]]] = {}
            for top, c in groups[a]:
                for k, v in c.items():
                    rec.setdefault(k, []).append((top, v))
            records.append(rec)
    rows: list[Row] = []
    fill = {"game_date": None, "game_time": None, "matchup": None, "team": None}
    for rec in records:
        cell = {k: re.sub(r"\s+", " ", " ".join(v for _, v in sorted(parts))).strip() for k, parts in rec.items()}
        rows.append(_row(cell, fill))
    return rows


def _row(cell: dict[str, str], fill: dict) -> Row:
    if cell.get("game_date"):
        m = re.search(r"(\d{2})/(\d{2})/(\d{4})", cell["game_date"])
        if m:
            fill["game_date"] = dt.date(int(m.group(3)), int(m.group(1)), int(m.group(2)))
    if cell.get("game_time"):
        fill["game_time"] = cell["game_time"]
    if cell.get("matchup"):
        m = re.search(r"[A-Z]{2,3}\s*@\s*[A-Z]{2,3}", cell["matchup"])
        if m:
            fill["matchup"] = m.group(0).replace(" ", "")
            fill["team"] = None
    joined_all = " ".join(cell.values())
    nys = NYS.lower() in squash(joined_all)
    team_text = cell.get("team", "")
    if nys:
        team_text = re.sub(r"N\s*O\s*T\s*Y\s*E\s*T\s*S\s*U\s*B\s*M\s*I\s*T\s*T\s*E\s*D", "", team_text).strip()
    if team_text:
        abbr = abbr_for_name(team_text)
        if abbr:
            fill["team"] = abbr
    if nys and not cell.get("status"):
        return Row(fill["game_date"], fill["game_time"], fill["matchup"], fill["team"], None, "NOT YET SUBMITTED", None)
    player = cell.get("player")
    if player and NYS.lower() in squash(player):
        return Row(fill["game_date"], fill["game_time"], fill["matchup"], fill["team"], None, "NOT YET SUBMITTED", None)
    reason = cell.get("reason") or ""
    category = cell.get("category")
    if category is not None:  # older layout: Category + free-text Reason
        reason = category if reason.strip() in ("", "-") else f"{category} - {reason}"
    return Row(
        fill["game_date"], fill["game_time"], fill["matchup"], fill["team"],
        clean_name(player) if player else None,
        _status(cell.get("status", "")),
        re.sub(r"\s+", " ", reason).strip() or None,
    )


def parse_pdf(path) -> tuple[dt.datetime | None, list[Row]]:
    """Parse a report file. Raises ParseError if it is not a readable report."""
    import pdfplumber  # imported lazily: the API never parses PDFs

    pages: list[list[Word]] = []
    stamp = None
    try:
        with pdfplumber.open(path) as pdf:
            for n, page in enumerate(pdf.pages):
                ws = [Word(w["text"], float(w["x0"]), float(w["top"]), n)
                      for w in page.extract_words(x_tolerance=1, y_tolerance=2)]
                if stamp is None:
                    stamp = report_time(ws[:12])
                pages.append(ws)
    except Exception as exc:  # pdfminer raises many types on corrupt input
        raise ParseError(f"{path}: unreadable PDF ({exc.__class__.__name__}: {exc})") from exc
    rows = rows_from_words(pages)
    if not rows:
        raise ParseError(f"{path}: no table rows found")
    return stamp, rows
