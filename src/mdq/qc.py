"""Quality checks. Every check takes one series (values indexed by date) and returns findings: (series, date, check, severity, detail).

Thresholds live in PARAMS so the calibration script and the tests can override them.
"""
import math

import numpy as np
import pandas as pd

from . import calendars
from .catalog import Series

PARAMS = {
    "jump_warn": 5.0, "jump_error": 8.0, "jump_window": 250,
    "s_min": {"rate": 1.0, "price": 5e-4},  # floors of the jump scale: 1 bp for rates, 5 bp of return for prices
    "frozen_p": 1e-3, "frozen_window": 60,
    "scale_ratio": 20.0,
    "cross_tol": 0.012,  # Yahoo close vs ECB 14:15 CET fixing: about 8 h apart, 4 x 0.5 % x sqrt(8/24)
    "svensson_tol_bp": 0.1,
}


def _f(s, d, check, sev, detail):
    return {"series": s.id, "date": pd.Timestamp(d).date() if d is not None else None, "check": check, "severity": sev, "detail": detail}


def moves(v: pd.Series, s: Series) -> pd.Series:
    """Rates and spreads move in bp; prices, indices, FX and crypto in log return."""
    return v.diff() * 100 if s.kind == "rate" else np.log(v / v.shift())


def rolling_mad(x: pd.Series, window: int) -> pd.Series:
    def mad(a):
        return np.median(np.abs(a - np.median(a)))
    return x.shift().rolling(window, min_periods=30).apply(mad, raw=True)


def jump_scores(v: pd.Series, s: Series) -> pd.DataFrame:
    x = moves(v, s).dropna()
    v = v.loc[x.index]
    med = x.shift().rolling(PARAMS["jump_window"], min_periods=30).median()
    step = s.step * 100 if s.kind == "rate" else (s.step / v.shift()).clip(lower=0)
    mad = 1.4826 * rolling_mad(x, PARAMS["jump_window"])  # NaN during warm-up: no score rather than a floor-scaled one
    scale = np.maximum.reduce([mad.to_numpy(), np.asarray(step, dtype=float) * np.ones(len(x)), np.full(len(x), PARAMS["s_min"][s.kind])])
    z = (x - med) / pd.Series(scale, index=x.index)
    return pd.DataFrame({"x": x, "z": z})


def check_bounds(v, s):
    if s.bounds is None:
        return []
    lo, hi = s.bounds
    bad = v[(v < lo) | (v > hi)]
    return [_f(s, d, "bounds", "ERROR", f"{x:g} outside [{lo:g}, {hi:g}]") for d, x in bad.items()]


def check_scale(v, s):
    """Factor-100 style breaks, on prices only: rates can sit near zero or below, where a ratio means nothing."""
    if s.kind != "price":
        return []
    r = (v / v.shift()).dropna()
    bad = r[(r > PARAMS["scale_ratio"]) | (r < 1 / PARAMS["scale_ratio"])]
    return [_f(s, d, "scale_break", "ERROR", f"ratio to previous value {x:.3g}") for d, x in bad.items()]


def check_completeness(v, s, asof):
    if s.kind == "param" and len(v) == 0 or len(v) == 0:
        return [_f(s, None, "no_data", "ERROR", "series is empty")]
    exp = calendars.expected_days(s.calendar, v.index.min(), min(v.index.max(), pd.Timestamp(asof)))
    missing, extra = exp.difference(v.index), v.index.difference(exp)
    out = [_f(s, d, "missing", "WARN", "business day of the series calendar without a value") for d in missing]
    out += [_f(s, d, "unexpected", "WARN", "value on a day the calendar says is closed") for d in extra]
    return out


def check_freshness(v, s, asof):
    if len(v) == 0:
        return []
    due = calendars.last_expected(s.calendar, asof, s.lag)
    late = calendars.expected_days(s.calendar, v.index.max(), due)
    n = max(len(late) - 1, 0) if v.index.max() <= due else 0
    return [_f(s, due, "stale", "ERROR" if n > 1 else "WARN", f"last value {v.index.max().date()}, due {due.date()} ({n} business day(s) late)")] if n else []


def frozen_k(v: pd.Series, s: Series) -> int | None:
    """Smallest run length k such that p**(k-1) < 1e-3, with p = P(move == 0) ~ step / (sigma * sqrt(2 pi)); None when p >= 1 (no test possible)."""
    x = moves(v, s).dropna()
    if len(x) < 30:
        return None
    sig_unit = 1.4826 * np.median(np.abs(x.iloc[-PARAMS["frozen_window"]:] - np.median(x.iloc[-PARAMS["frozen_window"]:])))
    step = s.step * 100 if s.kind == "rate" else s.step / float(v.iloc[-1])
    if sig_unit <= 0:
        return None
    p = step / (sig_unit * math.sqrt(2 * math.pi))
    return None if p >= 1 else max(2, math.ceil(1 + math.log(PARAMS["frozen_p"]) / math.log(p)))


def check_frozen(v, s):
    if s.frozen_exempt or s.kind == "param":
        return []
    out = []
    # local k: recomputed on a trailing window so a regime change (zero rates) does not trigger alerts
    runs = (v != v.shift()).cumsum()
    for _, g in v.groupby(runs):
        if len(g) < 3:
            continue
        hist = v[:g.index[0]]
        k = frozen_k(hist.iloc[-PARAMS["frozen_window"] - 1:], s) if len(hist) > 40 else None
        if k is not None and len(g) >= k:
            out.append(_f(s, g.index[-1], "frozen", "ERROR" if len(g) >= 2 * k else "WARN", f"{len(g)} identical values since {g.index[0].date()} (threshold {k})"))
    return out


def check_jumps(v, s):
    if s.kind == "param" or s.frozen_exempt or len(v) < 40:  # policy rates move by decision, in steps
        return []
    sc = jump_scores(v, s).dropna()
    out = []
    for d, z in sc.z[(sc.z.abs() > PARAMS["jump_warn"])].items():
        out.append(_f(s, d, "jump", "ERROR" if abs(z) > PARAMS["jump_error"] else "WARN", f"robust z = {z:+.1f}"))
    z = sc.z
    nxt = z.shift(-1)
    rt = (np.sign(z) != np.sign(nxt)) & (np.minimum(z.abs(), nxt.abs()) > PARAMS["jump_warn"])
    out += [_f(s, d, "round_trip", "ERROR", "move reversed the next day (bad quote corrected)") for d in z.index[rt]]
    return out


def svensson(tau: float, b0, b1, b2, b3, t1, t2):
    g = lambda u: (1 - np.exp(-u)) / u
    return b0 + b1 * g(tau / t1) + b2 * (g(tau / t1) - np.exp(-tau / t1)) + b3 * (g(tau / t2) - np.exp(-tau / t2))


MATURITY = {"3M": 0.25, "1Y": 1, "2Y": 2, "5Y": 5, "10Y": 10, "30Y": 30}


def check_curve(wide: pd.DataFrame, series: dict):
    """ECB spot rates recomputed from the Svensson parameters published the same day. A gap above 0.1 bp is an inconsistency."""
    need = [f"ECB_SV_{p}" for p in ("BETA0", "BETA1", "BETA2", "BETA3", "TAU1", "TAU2")]
    if not all(c in wide for c in need):
        return []
    p = wide[need].dropna()
    out = []
    for label, tau in MATURITY.items():
        col = f"ECB_YC_{label}"
        if col not in wide:
            continue
        y = wide[col].reindex(p.index).dropna()
        calc = svensson(tau, *[p.loc[y.index, c] for c in need])
        gap = ((calc - y).abs() * 100)
        out += [_f(series[col], d, "svensson", "ERROR", f"published {y[d]:.4f} vs recomputed {calc[d]:.4f} ({g:.2f} bp)") for d, g in gap[gap > PARAMS["svensson_tol_bp"]].items()]
    return out


def check_cross(v, other, s):
    """Same quantity from two providers, compared on common days."""
    j = pd.concat([v, other], axis=1, join="inner").dropna()
    if j.empty:
        return []
    gap = (j.iloc[:, 0] / j.iloc[:, 1] - 1).abs()
    return [_f(s, d, "cross_source", "WARN", f"differs {g:.2%} from the second source") for d, g in gap[gap > PARAMS["cross_tol"]].items()]


def run_all(wide: pd.DataFrame, series: dict, asof) -> pd.DataFrame:
    out = []
    for sid, s in series.items():
        if sid not in wide:
            out.append(_f(s, None, "no_data", "ERROR", "series is empty"))
            continue
        v = wide[sid].dropna()
        out += check_completeness(v, s, asof) + check_freshness(v, s, asof) + check_bounds(v, s)
        out += check_scale(v, s) + check_frozen(v, s) + check_jumps(v, s)
        if s.cross and s.cross in wide:
            out += check_cross(v, wide[s.cross].dropna(), s)
    out += check_curve(wide, series)
    cols = ["series", "date", "check", "severity", "detail"]
    return pd.DataFrame(out, columns=cols)


def load_wide(con) -> pd.DataFrame:
    df = con.execute("SELECT series, date, value FROM silver_latest").df()
    df["date"] = pd.to_datetime(df["date"])
    return df.pivot(index="date", columns="series", values="value").sort_index()
