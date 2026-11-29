import datetime as dt
import json

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from nba_injury import store
from nba_injury.api import app as appmod


def synthetic_stints(n=400, seed=7):
    rng = np.random.default_rng(seed)
    parts = rng.choice(["Knee", "Ankle", "Hamstring", "Achilles"], size=n, p=[0.35, 0.35, 0.2, 0.1])
    scale = {"Knee": 12, "Ankle": 6, "Hamstring": 10, "Achilles": 60}
    days = np.array([max(1, int(rng.exponential(scale[p]))) for p in parts])
    event = rng.random(n) > 0.15
    season = rng.choice([2023, 2024], size=n)
    start = [dt.date(2023 if s == 2023 else 2024, 11, 1) for s in season]
    return pd.DataFrame({
        "player": [f"Player {i}" for i in range(n)], "team": "BOS", "season": season, "segment": 0,
        "start": start, "end": [s + dt.timedelta(days=int(d)) for s, d in zip(start, days)],
        "days": days, "event": event.astype(int), "season_ending": ~event, "carried_in": False,
        "open_at_cutoff": False, "kind": "injury", "body_part": parts,
        "severity": rng.choice(["Sprain", "Strain", "Soreness"], size=n), "games_out": 1, "teams": "BOS",
    })


def write_version(root, stints, as_of="2025-06-30"):
    version = store.new_version_dir(root)
    stints.to_parquet(version / "stints.parquet", index=False)
    store.write_json_atomic(version / "results.json", {"horizon": 180, "cox": {"error": "not fitted"}})
    store.write_json_atomic(version / "meta.json", {
        "data_as_of": as_of, "generated_at": "2025-07-01T10:00:00+00:00",
        "seasons": [{"year": 2023, "label": "2023-24"}, {"year": 2024, "label": "2024-25"}],
        "counts": {"injury_stints": len(stints)}, "sources": [{"name": "Official NBA injury reports"}],
        "credit": {"text": "Inspired by Ayush Batra's 2023 analysis"}, "method": {"horizon": 180},
    })
    store.swap_current(root, version)
    return version


@pytest.fixture
def client(tmp_path):
    write_version(tmp_path, synthetic_stints())
    appmod.app.state.data = appmod.DataStore(tmp_path)
    return TestClient(appmod.app)


def test_not_ready_is_503(tmp_path):
    appmod.app.state.data = appmod.DataStore(tmp_path)
    c = TestClient(appmod.app)
    assert c.get("/api/health").json()["data_ready"] is False
    assert c.get("/api/categories").status_code == 503


def test_health_and_meta(client):
    h = client.get("/api/health").json()
    assert h["status"] == "ok" and h["data_ready"] and h["data_as_of"] == "2025-06-30"
    m = client.get("/api/meta").json()
    assert m["credit"]["text"].startswith("Inspired by Ayush Batra") and m["home_url"].startswith("https://")
    assert "frame-ancestors 'none'" in client.get("/api/meta").headers["content-security-policy"]


def test_categories(client):
    cats = client.get("/api/categories").json()
    groups = {c["group"]: c["n"] for c in cats}
    assert groups["all"] == 400 and "body:Knee" in groups and "sev:Sprain" in groups


def test_curves_are_steps_with_ci(client):
    r = client.get("/api/curves", params=[("group", "body:Knee"), ("group", "body:Achilles")]).json()
    assert [c["group"] for c in r["curves"]] == ["body:Knee", "body:Achilles"]
    pts = r["curves"][0]["points"]
    assert pts[0]["t"] == 0 and pts[0]["s"] == 1.0
    assert all(a["s"] >= b["s"] for a, b in zip(pts, pts[1:]))          # non-increasing
    assert all(p["lo"] <= p["s"] <= p["hi"] for p in pts[1:] if p["lo"] is not None)
    knee, ach = (c["summary"] for c in r["curves"])
    assert ach["rmst"] > knee["rmst"]


def test_season_filter(client):
    a = client.get("/api/curves", params={"group": "all", "season": "2023-24"}).json()
    b = client.get("/api/curves", params={"group": "all"}).json()
    assert a["seasons"] == ["2023-24"] and a["curves"][0]["summary"]["n"] < b["curves"][0]["summary"]["n"]
    assert client.get("/api/curves", params={"group": "all", "season": "1999-00"}).status_code == 422


def test_compare_sentences(client):
    r = client.get("/api/compare", params=[("group", "body:Ankle"), ("group", "body:Achilles"),
                                           ("group", "body:Knee")]).json()
    assert len(r["pairs"]) == 3 and r["adjustment"] == "holm"
    pair = next(p for p in r["pairs"] if {p["a"], p["b"]} == {"body:Ankle", "body:Achilles"})
    assert pair["significant"] and "Achilles absences last longer" in pair["sentence"]
    assert all(p["p_holm"] >= p["p"] for p in r["pairs"])
    assert r["overall"]["df"] == 2


def test_compare_needs_two_groups(client):
    assert client.get("/api/compare", params={"group": "body:Knee"}).status_code == 422


@pytest.mark.parametrize("bad", ["body:Nope", "knee", "body:Knee+body:Ankle", "sev:<script>", "x" * 200])
def test_bad_groups_rejected(client, bad):
    assert client.get("/api/curves", params={"group": bad}).status_code == 422


def test_too_many_groups(client):
    params = [("group", g) for g in ["all", "body:Knee", "body:Ankle", "body:Hamstring", "body:Achilles",
                                     "sev:Sprain", "sev:Strain", "sev:Soreness", "body:Knee+sev:Sprain"]]
    assert client.get("/api/curves", params=params).status_code == 422


def test_summary_default_table(client):
    r = client.get("/api/summary").json()
    labels = [row["label"] for row in r["rows"]]
    assert labels == ["Achilles", "Knee", "Ankle", "Hamstring"]      # classifier order
    sev = client.get("/api/summary", params={"dimension": "sev"}).json()
    assert {row["label"] for row in sev["rows"]} == {"Sprain", "Strain", "Soreness"}


def test_no_per_player_data_anywhere(client):
    for url, params in [("/api/curves", {"group": "all"}), ("/api/summary", {}), ("/api/meta", {}),
                        ("/api/compare", [("group", "body:Knee"), ("group", "body:Ankle")]), ("/api/results", {})]:
        body = json.dumps(client.get(url, params=params).json())
        assert "Player " not in body and "player" not in body.lower()


def test_new_version_is_picked_up(client, tmp_path):
    write_version(tmp_path, synthetic_stints(n=120, seed=3), as_of="2025-07-07")
    assert client.get("/api/meta").json()["data_as_of"] == "2025-07-07"
    assert client.get("/api/curves", params={"group": "all"}).json()["curves"][0]["summary"]["n"] == 120
