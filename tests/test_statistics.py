"""Hand-checked examples for KM, RMST and log-rank (the original's bugs as regressions)."""

import math

import pandas as pd
import pytest
from lifelines import KaplanMeierFitter

from nba_injury import analysis


def frame(days, events, **extra):
    n = len(days)
    return pd.DataFrame({"days": days, "event": events, "season_ending": [False] * n,
                         "open_at_cutoff": [False] * n, **extra})


def test_km_at_risk_drops_events_and_censorings():
    # t=1: 6 at risk, 1 event -> 5/6
    # t=2: 5 at risk, 1 event (+1 censored at 2) -> 5/6 * 4/5 = 2/3
    # t=3: 3 at risk (both t=2 records gone), 1 event -> 2/3 * 2/3 = 4/9
    # t=4: censored; t=5: 1 at risk, 1 event -> 0
    df = frame([1, 2, 2, 3, 4, 5], [1, 1, 0, 1, 0, 1])
    kmf = analysis.fit_km(df)
    s = kmf.survival_function_.iloc[:, 0]
    assert s[1] == pytest.approx(5 / 6)
    assert s[2] == pytest.approx(2 / 3)
    assert s[3] == pytest.approx(4 / 9)
    assert s[5] == pytest.approx(0.0)
    at_risk = kmf.event_table["at_risk"]
    assert list(at_risk.loc[[1, 2, 3, 4, 5]]) == [6, 5, 3, 2, 1]
    # the original carried 'at risk' forward without subtracting: it would claim 5 at risk at t=3
    assert at_risk[3] != 5


def test_median_and_summary():
    df = frame([1, 2, 2, 3, 4, 5], [1, 1, 0, 1, 0, 1])
    out = analysis.summarize(df, "x", horizon=6)
    assert out["median"] == 3 and out["median_reached"]
    assert out["n"] == 6 and out["events"] == 4 and out["censored"] == 2
    # RMST(6) = 1*1 + 1*5/6 + 1*2/3 + 2*4/9 + 1*0
    assert out["rmst"] == pytest.approx(1 + 5 / 6 + 2 / 3 + 8 / 9, abs=1e-3)


def test_rmst_standard_error_by_hand():
    # event times 1 (n=6,d=1), 2 (n=5,d=1), 3 (n=3,d=1), 5 (n=1,d=1: skipped, n=d)
    # A_1 = 5/6+2/3+8/9, A_2 = 2/3+8/9, A_3 = 8/9 (areas from t_j to the horizon 6)
    df = frame([1, 2, 2, 3, 4, 5], [1, 1, 0, 1, 0, 1])
    a1, a2, a3 = 5 / 6 + 2 / 3 + 8 / 9, 2 / 3 + 8 / 9, 8 / 9
    var = a1 ** 2 / (6 * 5) + a2 ** 2 / (5 * 4) + a3 ** 2 / (3 * 2)
    rmst, se = analysis.rmst_with_se(analysis.fit_km(df), 6)
    assert rmst == pytest.approx(1 + 5 / 6 + 2 / 3 + 8 / 9)
    assert se == pytest.approx(math.sqrt(var))          # 0.6655
    from lifelines.utils import restricted_mean_survival_time
    assert rmst == pytest.approx(restricted_mean_survival_time(analysis.fit_km(df), t=6), abs=1e-6)


def test_rmst_keeps_area_after_last_observed_time():
    # S = 1 on [0,1), 2/3 from t=1 on; the last observation is at t=3 (censored)
    df = frame([1, 2, 3], [1, 0, 0])
    out = analysis.summarize(df, "x", horizon=10)
    assert out["rmst"] == pytest.approx(1 + (2 / 3) * 9, abs=1e-3)   # 7.0
    # the original's AUC stopped at the last observed time: 1 + 2/3 * 2 = 2.33
    assert out["rmst"] > 1 + (2 / 3) * 2 + 1
    assert not out["median_reached"] and out["median"] is None


def test_logrank_statistic_matches_hand_calculation():
    # A: 1,2,3 (all events); B: 2,4,5 (all events)
    # t=1: nA=3,nB=3,d=1 -> E_A=.5,  V=3*3*1*5/(36*5)=.25
    # t=2: nA=2,nB=3,d=2 -> E_A=.8,  V=2*3*2*3/(25*4)=.36
    # t=3: nA=1,nB=2,d=1 -> E_A=1/3, V=1*2*1*2/(9*2)=2/9
    o_minus_e = 3 - (0.5 + 0.8 + 1 / 3)
    v = 0.25 + 0.36 + 2 / 9
    expected = o_minus_e ** 2 / v
    df = pd.concat([frame([1, 2, 3], [1, 1, 1], body_part=["Knee"] * 3, severity=["Sprain"] * 3),
                    frame([2, 4, 5], [1, 1, 1], body_part=["Ankle"] * 3, severity=["Sprain"] * 3)],
                   ignore_index=True)
    analysis.MIN_GROUP, old = 1, analysis.MIN_GROUP
    try:
        res = analysis.compare(df, [analysis.parse_group("body:Knee"), analysis.parse_group("body:Ankle")])
    finally:
        analysis.MIN_GROUP = old
    pair = res["pairs"][0]
    assert pair["statistic"] == pytest.approx(expected, abs=1e-3)       # 2.2444
    crude = o_minus_e ** 2 / 1.6333 + o_minus_e ** 2 / (6 - 1.6333)    # the original's (O-E)^2/E: 1.571
    assert abs(pair["statistic"] - crude) > 0.5
    assert pair["p"] == pytest.approx(math.erfc(math.sqrt(expected / 2)), abs=1e-3)
    assert "no significant difference" in pair["sentence"]


def test_holm_and_bh():
    assert analysis.holm([0.01, 0.04, 0.03]) == pytest.approx([0.03, 0.06, 0.06])
    assert analysis.holm([0.5]) == [0.5]
    assert analysis.benjamini_hochberg([0.01, 0.04, 0.03]) == pytest.approx([0.03, 0.04, 0.04])


def test_overlapping_groups_are_not_tested():
    df = frame([1, 2, 3, 4] * 5, [1] * 20, body_part=["Knee"] * 20, severity=["Sprain"] * 20)
    res = analysis.compare(df, [analysis.parse_group("body:Knee"), analysis.parse_group("sev:Sprain")])
    assert res["pairs"][0]["p"] is None and res["pairs"][0]["overlap"] == 20
    assert "not tested" in res["pairs"][0]["sentence"]


def test_significant_sentence_names_the_longer_group():
    short = frame([1, 2, 2, 3, 1, 2, 3, 2, 1, 2, 3, 2], [1] * 12, body_part=["Ankle"] * 12, severity=["Sprain"] * 12)
    long = frame([30, 40, 35, 60, 45, 50, 38, 42, 55, 33, 41, 47], [1] * 12, body_part=["Knee"] * 12,
                 severity=["Sprain"] * 12)
    df = pd.concat([short, long], ignore_index=True)
    res = analysis.compare(df, [analysis.parse_group("body:Knee"), analysis.parse_group("body:Ankle")])
    s = res["pairs"][0]["sentence"]
    assert s.startswith("Knee vs Ankle: Knee absences last longer") and "p < 0.001" in s


def test_parse_group_validation():
    assert analysis.parse_group("body:Knee+sev:Sprain").label == "Knee · Sprain"
    with pytest.raises(ValueError):
        analysis.parse_group("body:Elbowz")
    with pytest.raises(ValueError):
        analysis.parse_group("body:Knee+body:Ankle")
