"""On-disk layout of the data volume.

::

    <data_dir>/
      state.json                  # refresh job status (atomic replace)
      cache/                      # collection cache, private to the refresh job
        index.json
        pdf/<date>_<slot>.pdf     # official reports as fetched (never published)
        rows/<date>.parquet       # parsed report rows
      current -> versions/<id>    # symlink, swapped atomically
      versions/<id>/
        stints.parquet            # one row per absence (internal; the API only serves aggregates)
        team_games.parquet
        meta.json                 # data_as_of, coverage, counts, validation summary
        results.json              # precomputed global tests and Cox model

The app mounts the volume read-only and only ever reads ``current``.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import shutil
from pathlib import Path

DEFAULT_DATA_DIR = "data"
KEEP_VERSIONS = 3


def data_dir(path: str | os.PathLike | None = None) -> Path:
    return Path(path or os.environ.get("NBA_DATA_DIR") or DEFAULT_DATA_DIR)


def read_json(path: Path) -> dict:
    try:
        return json.loads(Path(path).read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def write_json_atomic(path: Path, payload) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(payload, indent=1, sort_keys=True, default=str))
    os.replace(tmp, path)


def read_state(root: Path) -> dict:
    return read_json(root / "state.json")


def write_state(root: Path, state: dict) -> None:
    write_json_atomic(root / "state.json", state)


def current_dir(root: Path) -> Path | None:
    link = root / "current"
    if link.is_symlink() or link.is_dir():
        target = link.resolve()
        if target.is_dir() and (target / "meta.json").is_file():
            return target
    return None


def new_version_dir(root: Path) -> Path:
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    path = root / "versions" / stamp
    path.mkdir(parents=True, exist_ok=False)
    return path


def swap_current(root: Path, version: Path) -> None:
    """Point ``current`` at ``version`` atomically (symlink + rename)."""
    tmp = root / f".current.{os.getpid()}.tmp"
    if tmp.is_symlink() or tmp.exists():
        tmp.unlink()
    os.symlink(os.path.relpath(version, root), tmp)
    os.replace(tmp, root / "current")


def prune_versions(root: Path, keep: int = KEEP_VERSIONS) -> None:
    base = root / "versions"
    if not base.is_dir():
        return
    cur = current_dir(root)
    versions = sorted(p for p in base.iterdir() if p.is_dir())
    for old in versions[:-keep]:
        if cur is not None and old.resolve() == cur:
            continue
        shutil.rmtree(old, ignore_errors=True)
