"""Survival analysis of absences with lifelines.

"Survival" here is *still being out*. S(t) is the probability that an absence
lasts more than t days, so a curve that stays high means a long-lasting
injury type.

* Kaplan-Meier: ``KaplanMeierFitter`` with lifelines' default 95% pointwise
  confidence interval (Greenwood variance on the log(-log) scale). The at-risk
  set at each time is handled by lifelines: everyone whose duration is at
  least t, so events *and* censorings leave the risk set after their time.
* Median days out, with a 95% CI from the band crossings. It is "not reached"
  when the curve never falls to 0.5.
* RMST: the restricted mean survival time up to a horizon (default 180 days),
  the area under the KM step function from 0 to the horizon, in closed form
  (``rmst_with_se``) with a Greenwood-type standard error. When the last
  observed time is before the horizon, the curve's last value is carried to
  the horizon. Area is never dropped.
* Log-rank: ``logrank_test`` for each pair and ``multivariate_logrank_test``
  for all selected groups at once. Pairwise p-values are adjusted with Holm's
  step-down method (family-wise error) and also reported with
  Benjamini-Hochberg (false discovery rate). Overlapping groups (for example
  "Knee" and "Sprain") are not tested against each other, because the
  log-rank test assumes independent samples.
* Cox PH (optional, precomputed): body part, severity and season as
  covariates, with Schoenfeld-residual tests of the proportional hazards
  assumption reported as they come out.
"""

from __future__ import annotations

import itertools
import math
import warnings
from dataclasses import dataclass

import numpy as np
import pandas as pd
from lifelines import CoxPHFitter, KaplanMeierFitter
from lifelines.statistics import logrank_test, multivariate_logrank_test, proportional_hazard_test
from lifelines.utils import median_survival_times

from . import seasons
from .classify import BODY_PART_ORDER, SEVERITY_ORDER, UNSPECIFIED

HORIZON = 180
ALPHA = 0.05
MIN_GROUP = 10
CURVE_MAX_DAYS = 240
CHECK_DAYS = (7, 14, 30, 60, 90)


# ---- group selection -----------------------------------------------------------
DIMS = {"body": "body_part", "sev": "severity"}


@dataclass(frozen=True)
class Group:
    spec: str          # e.g. "body:Knee", "sev:Sprain", "body:Knee+sev:Sprain", "all"
    label: str
    filters: tuple[tuple[str, str], ...]


def parse_group(spec: str) -> Group:
    spec = spec.strip()
    if spec in ("", "all"):
        return Group("all", "All injuries", ())
    filters = []
    for part in spec.split("+"):
        dim, _, value = part.partition(":")
        if dim not in DIMS or not value:
            raise ValueError(f"bad group {spec!r}: use body:<part>, sev:<severity> or both joined by '+'")
        allowed = BODY_PART_ORDER if dim == "body" else SEVERITY_ORDER
        if value not in allowed:
            raise ValueError(f"unknown {DIMS[dim].replace('_', ' ')} {value!r}")
        filters.append((DIMS[dim], value))
    if len({f[0] for f in filters}) != len(filters):
        raise ValueError(f"bad group {spec!r}: each dimension at most once")
    label = " · ".join(v for _, v in filters)
    return Group(spec, label, tuple(filters))


def analysable(stints: pd.DataFrame, season_years: list[int] | None = None) -> pd.DataFrame:
    """Injury stints that enter the analysis: not carried in, optional season filter."""
    df = stints[(stints["kind"] == "injury") & (~stints["carried_in"].astype(bool))]
    if season_years:
        df = df[df["season"].isin(season_years)]
    return df


def members(df: pd.DataFrame, group: Group) -> pd.DataFrame:
    mask = pd.Series(True, index=df.index)
    for col, value in group.filters:
        mask &= df[col] == value
    return df[mask]


# ---- Kaplan-Meier ------------------------------------------------------------------
def _num(x) -> float | None:
    if x is None:
        return None
    x = float(x)
    return None if math.isnan(x) or math.isinf(x) else x


def fit_km(df: pd.DataFrame, label: str = "group") -> KaplanMeierFitter:
    kmf = KaplanMeierFitter(label=label)
    kmf.fit(df["days"].astype(float), event_observed=df["event"].astype(int))
    return kmf


def curve_points(kmf: KaplanMeierFitter, max_days: int = CURVE_MAX_DAYS) -> list[dict]:
    """Step-function vertices (t, S, lower, upper), truncated at ``max_days``."""
    sf = kmf.survival_function_.iloc[:, 0]
    ci = kmf.confidence_interval_
    pts = []
    for t, s, lo, hi in zip(sf.index, sf.values, ci.iloc[:, 0].values, ci.iloc[:, 1].values):
        if t > max_days:
            break
        pts.append({"t": float(t), "s": round(float(s), 5),
                    "lo": round(float(lo), 5) if not math.isnan(lo) else None,
                    "hi": round(float(hi), 5) if not math.isnan(hi) else None})
    return pts


def rmst_with_se(kmf: KaplanMeierFitter, horizon: float) -> tuple[float, float | None]:
    """Restricted mean survival time to ``horizon`` and its standard error, in closed form.

    RMST = sum of S(t_{j-1}) * (t_j - t_{j-1}) over the KM steps up to the horizon, with the
    last value carried to the horizon (no area is dropped). The variance is the usual
    Greenwood-type estimator Var = sum_j A_j^2 d_j / (n_j (n_j - d_j)) over event times
    t_j <= horizon, where A_j is the area under the curve from t_j to the horizon. Terms
    with n_j = d_j (curve reaches 0) are skipped. lifelines' ``return_variance`` gives the
    variance of min(T, horizon) instead, and integrates numerically (slowly), so it is not used.
    """
    sf = kmf.survival_function_.iloc[:, 0]
    times = [float(t) for t in sf.index if t <= horizon]
    values = [float(sf[t]) for t in sf.index if t <= horizon]
    knots = times + [float(horizon)]
    # area from each knot to the horizon
    seg = [values[i] * (knots[i + 1] - knots[i]) for i in range(len(times))]
    tail = [0.0] * (len(times) + 1)
    for i in range(len(times) - 1, -1, -1):
        tail[i] = tail[i + 1] + seg[i]
    rmst = tail[0] if times and times[0] == 0 else tail[0] + (times[0] if times else horizon)
    et = kmf.event_table
    var = 0.0
    for i, t in enumerate(times):
        if t not in et.index:
            continue
        d, n = float(et.loc[t, "observed"]), float(et.loc[t, "at_risk"])
        if d > 0 and n > d:
            var += tail[i] ** 2 * d / (n * (n - d))
    return float(rmst), (math.sqrt(var) if var > 0 else None)


def summarize(df: pd.DataFrame, label: str, horizon: int = HORIZON) -> dict:
    n = len(df)
    out = {"label": label, "n": n, "events": int(df["event"].sum()) if n else 0,
           "censored": int(n - df["event"].sum()) if n else 0}
    completed = df[~df["open_at_cutoff"].astype(bool)]
    out["season_ending_pct"] = _num(100.0 * completed["season_ending"].mean()) if len(completed) else None
    out["season_ending_n"] = int(completed["season_ending"].sum()) if len(completed) else 0
    out["open_now"] = int(df["open_at_cutoff"].sum()) if n else 0
    if n == 0:
        out.update(median=None, median_lo=None, median_hi=None, median_reached=False,
                   rmst=None, rmst_se=None, still_out={}, horizon=horizon)
        return out
    kmf = fit_km(df, label)
    med = kmf.median_survival_time_
    out["median_reached"] = bool(np.isfinite(med))
    out["median"] = _num(med)
    try:
        mci = median_survival_times(kmf.confidence_interval_)
        out["median_lo"], out["median_hi"] = _num(mci.iloc[0, 0]), _num(mci.iloc[0, 1])
    except Exception:  # very small groups
        out["median_lo"] = out["median_hi"] = None
    rmst, se = rmst_with_se(kmf, horizon)
    out["rmst"] = round(rmst, 3)
    out["rmst_se"] = round(se, 3) if se is not None else None
    out["horizon"] = horizon
    out["still_out"] = {str(d): round(float(kmf.predict(d)), 4) for d in CHECK_DAYS}
    out["max_days"] = int(df["days"].max())
    return out


# ---- comparisons ------------------------------------------------------------------------
def holm(pvalues: list[float]) -> list[float]:
    """Holm step-down adjusted p-values (monotone, capped at 1)."""
    m = len(pvalues)
    order = sorted(range(m), key=lambda i: pvalues[i])
    adjusted = [0.0] * m
    running = 0.0
    for rank, i in enumerate(order):
        running = max(running, min(1.0, (m - rank) * pvalues[i]))
        adjusted[i] = running
    return adjusted


def benjamini_hochberg(pvalues: list[float]) -> list[float]:
    m = len(pvalues)
    order = sorted(range(m), key=lambda i: pvalues[i], reverse=True)
    adjusted = [0.0] * m
    running = 1.0
    for k, i in enumerate(order):
        rank = m - k
        running = min(running, pvalues[i] * m / rank)
        adjusted[i] = min(1.0, running)
    return adjusted


def fmt_p(p: float | None) -> str:
    if p is None:
        return "n/a"
    if p < 0.001:
        return "p < 0.001"
    return f"p = {p:.3f}" if p < 0.1 else f"p = {p:.2f}"


def _days(x: float | None) -> str:
    return "not reached" if x is None else f"{x:g} days"


def sentence(a: dict, b: dict, p_adj: float | None, alpha: float = ALPHA) -> str:
    """Plain-language comparison, e.g. 'Knee vs Ankle: no significant difference, p = 0.42.'"""
    head = f"{a['label']} vs {b['label']}"
    if p_adj is None:
        return f"{head}: not tested ({a.get('note') or b.get('note') or 'groups overlap or are too small'})."
    if p_adj >= alpha:
        return f"{head}: no significant difference, {fmt_p(p_adj)}."
    longer, shorter = (a, b) if (a["rmst"] or 0) >= (b["rmst"] or 0) else (b, a)
    return (f"{head}: {longer['label']} absences last longer "
            f"(median {_days(longer['median'])} vs {_days(shorter['median'])}; "
            f"mean over the first {longer['horizon']} days {longer['rmst']:.1f} vs {shorter['rmst']:.1f}), {fmt_p(p_adj)}.")


def compare(df: pd.DataFrame, groups: list[Group], horizon: int = HORIZON) -> dict:
    """Pairwise (Holm and BH adjusted) and multivariate log-rank tests between groups."""
    data = {g.spec: members(df, g) for g in groups}
    summaries = {g.spec: summarize(data[g.spec], g.label, horizon) for g in groups}
    pairs, raw = [], []
    for g1, g2 in itertools.combinations(groups, 2):
        d1, d2 = data[g1.spec], data[g2.spec]
        overlap = len(d1.index.intersection(d2.index))
        rec = {"a": g1.spec, "b": g2.spec, "a_label": g1.label, "b_label": g2.label,
               "n_a": len(d1), "n_b": len(d2), "overlap": overlap,
               "statistic": None, "p": None, "p_holm": None, "p_bh": None, "significant": None}
        if overlap:
            rec["note"] = f"the groups share {overlap} absences, so a log-rank test is not valid"
        elif len(d1) < MIN_GROUP or len(d2) < MIN_GROUP:
            rec["note"] = f"each group needs at least {MIN_GROUP} absences"
        else:
            res = logrank_test(d1["days"], d2["days"], event_observed_A=d1["event"], event_observed_B=d2["event"])
            rec["statistic"], rec["p"] = round(float(res.test_statistic), 4), float(res.p_value)
            raw.append(len(pairs))
        pairs.append(rec)
    ps = [pairs[i]["p"] for i in raw]
    for i, ph, pb in zip(raw, holm(ps), benjamini_hochberg(ps)):
        pairs[i]["p_holm"], pairs[i]["p_bh"] = ph, pb
        pairs[i]["significant"] = ph < ALPHA
    for rec in pairs:
        a = dict(summaries[rec["a"]], note=rec.get("note"))
        b = dict(summaries[rec["b"]], note=rec.get("note"))
        rec["sentence"] = sentence(a, b, rec["p_holm"])
    overall = None
    disjoint = all(p["overlap"] == 0 for p in pairs)
    usable = [g for g in groups if len(data[g.spec]) >= MIN_GROUP]
    if len(usable) >= 3 and disjoint:
        cat = pd.concat([data[g.spec].assign(_g=g.spec) for g in usable])
        res = multivariate_logrank_test(cat["days"], cat["_g"], cat["event"])
        overall = {"groups": [g.spec for g in usable], "statistic": round(float(res.test_statistic), 4),
                   "df": int(res.degrees_of_freedom), "p": float(res.p_value),
                   "sentence": (f"Across all {len(usable)} groups: "
                                + ("no significant difference, " if res.p_value >= ALPHA else "the curves differ, ")
                                + fmt_p(float(res.p_value)) + " (multivariate log-rank).")}
    return {"pairs": pairs, "overall": overall, "adjustment": "holm", "alpha": ALPHA}


# ---- precomputed global results -----------------------------------------------------------
def body_part_groups(df: pd.DataFrame, min_n: int = 30) -> list[Group]:
    counts = df["body_part"].value_counts()
    return [parse_group(f"body:{bp}") for bp in BODY_PART_ORDER if bp != UNSPECIFIED and counts.get(bp, 0) >= min_n]


def severity_groups(df: pd.DataFrame, min_n: int = 30) -> list[Group]:
    counts = df["severity"].value_counts()
    return [parse_group(f"sev:{s}") for s in SEVERITY_ORDER if s != UNSPECIFIED and counts.get(s, 0) >= min_n]


def cox_model(df: pd.DataFrame, min_n: int = 50) -> dict:
    """Cox PH with body part, severity and season; returns hazard ratios and PH checks."""
    d = df.copy()
    keep_parts = [bp for bp, n in d["body_part"].value_counts().items() if n >= min_n and bp != UNSPECIFIED]
    keep_sev = [s for s, n in d["severity"].value_counts().items() if n >= min_n and s != UNSPECIFIED]
    d["bp"] = d["body_part"].where(d["body_part"].isin(keep_parts), "Other/Unspecified")
    d["sv"] = d["severity"].where(d["severity"].isin(keep_sev), "Other/Unspecified")
    d["ssn"] = d["season"].map(seasons.label)
    ref = {"bp": "Ankle" if "Ankle" in keep_parts else keep_parts[0],
           "sv": "Sprain" if "Sprain" in keep_sev else keep_sev[0],
           "ssn": seasons.label(int(d["season"].mode().iloc[0]))}
    X = pd.get_dummies(d[["bp", "sv", "ssn"]], prefix_sep="=", dtype=float)
    X = X.drop(columns=[f"{k}={v}" for k, v in ref.items() if f"{k}={v}" in X.columns])
    X = X.loc[:, X.sum() >= 5]
    X["days"] = d["days"].clip(lower=0.5)   # a stint censored at its first game has 0 days; Cox needs t > 0
    X["event"] = d["event"].astype(int)
    cph = CoxPHFitter(penalizer=0.01)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        cph.fit(X, duration_col="days", event_col="event")
        ph = proportional_hazard_test(cph, X, time_transform="rank")
    summ = cph.summary
    rows = []
    for name in summ.index:
        dim, _, level = name.partition("=")
        rows.append({"term": name, "dimension": {"bp": "body part", "sv": "severity", "ssn": "season"}[dim],
                     "level": level, "hazard_ratio": round(float(summ.loc[name, "exp(coef)"]), 4),
                     "hr_lo": round(float(summ.loc[name, "exp(coef) lower 95%"]), 4),
                     "hr_hi": round(float(summ.loc[name, "exp(coef) upper 95%"]), 4),
                     "p": float(summ.loc[name, "p"]),
                     "ph_p": float(ph.summary.loc[name, "p"]) if name in ph.summary.index else None})
    violations = [r["term"] for r in rows if r["ph_p"] is not None and r["ph_p"] < ALPHA]
    return {
        "n": int(len(X)), "events": int(X["event"].sum()), "concordance": round(float(cph.concordance_index_), 4),
        "reference": {"body part": ref["bp"], "severity": ref["sv"], "season": ref["ssn"]},
        "note": ("Hazard ratio > 1 means a faster return than the reference (shorter absences). "
                 "Proportional-hazards check: Schoenfeld residual test against rank(time)."),
        "terms": rows, "ph_violations": violations,
        "ph_holds": len(violations) == 0,
    }


def global_results(stints: pd.DataFrame, horizon: int = HORIZON) -> dict:
    df = analysable(stints)
    out: dict = {"horizon": horizon}
    bps = body_part_groups(df)
    out["body_parts"] = compare(df, bps, horizon)
    out["body_parts"]["summaries"] = [summarize(members(df, g), g.label, horizon) for g in bps]
    svs = severity_groups(df)
    out["severities"] = compare(df, svs, horizon)
    out["severities"]["summaries"] = [summarize(members(df, g), g.label, horizon) for g in svs]
    out["all"] = summarize(df, "All injuries", horizon)
    try:
        out["cox"] = cox_model(df)
    except Exception as exc:  # report honestly rather than fail the refresh
        out["cox"] = {"error": f"{exc.__class__.__name__}: {exc}"}
    return out
