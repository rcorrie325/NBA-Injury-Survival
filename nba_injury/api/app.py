"""HTTP API and static front end (same origin).

Only aggregates are served: curves, summaries and test results per group of
absences. There is no endpoint that returns per-player rows or injury notes.
"""

from __future__ import annotations

import functools
import os
import re
import threading
from pathlib import Path
from typing import Annotated, Any

import pandas as pd
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .. import __version__, analysis, seasons, store
from ..classify import BODY_PART_ORDER, SEVERITY_ORDER, UNSPECIFIED

MAX_GROUPS = 8
GROUP_PATTERN = r"^(all|((body|sev):[A-Za-z/ .-]{2,40})(\+(body|sev):[A-Za-z/ .-]{2,40})?)$"
HOME_URL = os.environ.get("NBA_HOME_URL", "https://ravicorrie.com/projects/nba-injuries")


# ---- response models ---------------------------------------------------------------------
class Point(BaseModel):
    t: float
    s: float
    lo: float | None
    hi: float | None


class Summary(BaseModel):
    label: str
    n: int
    events: int
    censored: int
    median: float | None
    median_lo: float | None
    median_hi: float | None
    median_reached: bool
    rmst: float | None
    rmst_se: float | None
    horizon: int
    season_ending_pct: float | None
    season_ending_n: int
    open_now: int
    still_out: dict[str, float]
    max_days: int | None = None


class Curve(BaseModel):
    group: str
    summary: Summary
    points: list[Point]


class CurvesResponse(BaseModel):
    data_as_of: str
    seasons: list[str]
    curves: list[Curve]


class Pair(BaseModel):
    a: str
    b: str
    a_label: str
    b_label: str
    n_a: int
    n_b: int
    overlap: int
    statistic: float | None
    p: float | None
    p_holm: float | None
    p_bh: float | None
    significant: bool | None
    sentence: str
    note: str | None = None


class Overall(BaseModel):
    groups: list[str]
    statistic: float
    df: int
    p: float
    sentence: str


class CompareResponse(BaseModel):
    data_as_of: str
    seasons: list[str]
    adjustment: str
    alpha: float
    pairs: list[Pair]
    overall: Overall | None


class Category(BaseModel):
    group: str
    dimension: str
    label: str
    n: int


class SummaryResponse(BaseModel):
    data_as_of: str
    seasons: list[str]
    rows: list[Summary]
    groups: list[str]


class Health(BaseModel):
    status: str
    data_ready: bool
    data_as_of: str | None = None
    version: str = __version__


# ---- data ---------------------------------------------------------------------------------------
class DataStore:
    """Loads ``current`` from the data volume and reloads when the symlink moves."""

    def __init__(self, root: Path):
        self.root = root
        self._lock = threading.Lock()
        self._version: Path | None = None
        self.meta: dict = {}
        self.results: dict = {}
        self.stints: pd.DataFrame | None = None

    def get(self) -> "DataStore":
        cur = store.current_dir(self.root)
        if cur is None:
            raise HTTPException(503, detail="Data is not ready yet: the first collection is still running.")
        if cur != self._version:
            with self._lock:
                if cur != self._version:
                    stints = pd.read_parquet(cur / "stints.parquet")
                    self.meta = store.read_json(cur / "meta.json")
                    self.results = store.read_json(cur / "results.json")
                    self.stints = analysis.analysable(stints)
                    self._version = cur
                    _cached.cache_clear()
        return self

    @property
    def version(self) -> str:
        return self._version.name if self._version else ""


def _season_years(meta: dict, season: list[str] | None) -> tuple[int, ...]:
    if not season:
        return ()
    if any(not re.fullmatch(r"\d{4}-\d{2}", s) for s in season):
        raise HTTPException(422, detail="seasons look like 2023-24")
    known = {s["label"]: s["year"] for s in meta.get("seasons", [])}
    out = []
    for s in season:
        if s not in known:
            raise HTTPException(422, detail=f"unknown season {s!r}; use one of {sorted(known)}")
        out.append(known[s])
    return tuple(sorted(set(out)))


def _groups(specs: list[str]) -> list[analysis.Group]:
    if not specs:
        raise HTTPException(422, detail="pick at least one group")
    if len(specs) > MAX_GROUPS:
        raise HTTPException(422, detail=f"at most {MAX_GROUPS} groups")
    if any(not re.fullmatch(GROUP_PATTERN, s) for s in specs):
        raise HTTPException(422, detail="groups look like body:Knee, sev:Sprain, body:Knee+sev:Sprain or all")
    try:
        groups = [analysis.parse_group(s) for s in specs]
    except ValueError as exc:
        raise HTTPException(422, detail=str(exc)) from exc
    if len({g.spec for g in groups}) != len(groups):
        raise HTTPException(422, detail="duplicate groups")
    return groups


@functools.lru_cache(maxsize=256)
def _cached(kind: str, version: str, specs: tuple[str, ...], years: tuple[int, ...]) -> Any:
    ds = app.state.data
    df = ds.stints
    if years:
        df = df[df["season"].isin(years)]
    groups = [analysis.parse_group(s) for s in specs]
    if kind == "curves":
        out = []
        for g in groups:
            sub = analysis.members(df, g)
            summary = analysis.summarize(sub, g.label)
            points = analysis.curve_points(analysis.fit_km(sub, g.label)) if len(sub) else []
            out.append({"group": g.spec, "summary": summary, "points": points})
        return out
    if kind == "summary":
        return [analysis.summarize(analysis.members(df, g), g.label) for g in groups]
    if kind == "compare":
        return analysis.compare(df, groups)
    raise ValueError(kind)


def _labels(years: tuple[int, ...]) -> list[str]:
    return [seasons.label(y) for y in years]


# ---- app --------------------------------------------------------------------------------------------
app = FastAPI(title="NBA Injury Survival", version=__version__, docs_url="/api/docs", redoc_url=None,
              openapi_url="/api/openapi.json")
app.state.data = DataStore(store.data_dir())

GroupQ = Annotated[list[str], Query(description="Groups like body:Knee, sev:Sprain, body:Knee+sev:Sprain or all",
                                    max_length=MAX_GROUPS + 1)]
SeasonQ = Annotated[list[str] | None, Query(description="Season labels like 2023-24 (all when omitted)",
                                            max_length=12)]


@app.middleware("http")
async def security_headers(request: Request, call_next):
    resp = await call_next(request)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    resp.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self'; "
        "font-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'",
    )
    if request.url.path.startswith("/api/"):
        resp.headers.setdefault("Cache-Control", "public, max-age=300")
    return resp


@app.get("/api/health", response_model=Health)
def health() -> Health:
    cur = store.current_dir(app.state.data.root)
    meta = store.read_json(cur / "meta.json") if cur else {}
    return Health(status="ok", data_ready=cur is not None, data_as_of=meta.get("data_as_of"))


@app.get("/api/meta")
def meta() -> dict:
    ds = app.state.data.get()
    m = ds.meta
    state = store.read_state(ds.root)
    return {
        "data_as_of": m["data_as_of"], "generated_at": m["generated_at"], "seasons": m["seasons"],
        "counts": m["counts"], "sources": m["sources"], "credit": m["credit"], "method": m["method"],
        "home_url": HOME_URL,
        "refresh": {"last_success": state.get("last_success"), "last_attempt": state.get("last_attempt"),
                    "last_attempt_ok": state.get("last_error") is None},
    }


@app.get("/api/categories", response_model=list[Category])
def categories() -> list[Category]:
    ds = app.state.data.get()
    out = [Category(group="all", dimension="all", label="All injuries", n=int(len(ds.stints)))]
    for dim, col, order in (("body", "body_part", BODY_PART_ORDER), ("sev", "severity", SEVERITY_ORDER)):
        counts = ds.stints[col].value_counts()
        for value in order:
            if counts.get(value, 0) > 0:
                out.append(Category(group=f"{dim}:{value}", dimension=dim, label=value, n=int(counts[value])))
    return out


@app.get("/api/curves", response_model=CurvesResponse)
def curves(group: GroupQ, season: SeasonQ = None) -> CurvesResponse:
    ds = app.state.data.get()
    groups = _groups(group)
    years = _season_years(ds.meta, season)
    data = _cached("curves", ds.version, tuple(g.spec for g in groups), years)
    return CurvesResponse(data_as_of=ds.meta["data_as_of"], seasons=_labels(years), curves=data)


@app.get("/api/summary", response_model=SummaryResponse)
def summary(group: GroupQ = None, season: SeasonQ = None, dimension: Annotated[str | None, Query(
        pattern="^(body|sev)$")] = None) -> SummaryResponse:
    ds = app.state.data.get()
    if not group:
        col, order = ("severity", SEVERITY_ORDER) if dimension == "sev" else ("body_part", BODY_PART_ORDER)
        counts = ds.stints[col].value_counts()
        prefix = "sev" if dimension == "sev" else "body"
        group = [f"{prefix}:{v}" for v in order if counts.get(v, 0) >= analysis.MIN_GROUP and v != UNSPECIFIED]
        groups = [analysis.parse_group(g) for g in group]
    else:
        groups = _groups(group)
    years = _season_years(ds.meta, season)
    rows = _cached("summary", ds.version, tuple(g.spec for g in groups), years)
    return SummaryResponse(data_as_of=ds.meta["data_as_of"], seasons=_labels(years), rows=rows,
                           groups=[g.spec for g in groups])


@app.get("/api/compare", response_model=CompareResponse)
def compare(group: GroupQ, season: SeasonQ = None) -> CompareResponse:
    ds = app.state.data.get()
    groups = _groups(group)
    if len(groups) < 2:
        raise HTTPException(422, detail="pick at least two groups to compare")
    years = _season_years(ds.meta, season)
    res = _cached("compare", ds.version, tuple(g.spec for g in groups), years)
    return CompareResponse(data_as_of=ds.meta["data_as_of"], seasons=_labels(years), **res)


@app.get("/api/results")
def results() -> dict:
    """Precomputed all-seasons results: body-part and severity tests and the Cox model."""
    ds = app.state.data.get()
    return {"data_as_of": ds.meta["data_as_of"], **ds.results}


@app.exception_handler(HTTPException)
async def http_error(request: Request, exc: HTTPException):
    return JSONResponse({"detail": exc.detail}, status_code=exc.status_code,
                        headers={"Cache-Control": "no-store"})


# ---- static front end -------------------------------------------------------------------------------
WEB_DIST = Path(os.environ.get("NBA_WEB_DIST", Path(__file__).resolve().parents[2] / "web" / "dist"))

if (WEB_DIST / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=WEB_DIST / "assets"), name="assets")


@app.get("/{path:path}", include_in_schema=False)
def spa(path: str):
    if path.startswith("api/"):
        raise HTTPException(404, detail="not found")
    candidate = (WEB_DIST / path).resolve()
    if path and candidate.is_file() and WEB_DIST.resolve() in candidate.parents:
        return FileResponse(candidate)
    index = WEB_DIST / "index.html"
    if index.is_file():
        return FileResponse(index, headers={"Cache-Control": "no-cache"})
    return JSONResponse({"detail": "front end not built"}, status_code=404)
