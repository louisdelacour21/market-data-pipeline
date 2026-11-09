"""Quality checks. Every check takes one series (values indexed by date) and returns findings: (series, date, check, severity, detail).

Severities: ERROR blocks the sign-off, WARN adds a reservation, INFO is a market move that a neighbouring series confirms (reported, never blocking).
Thresholds live in PARAMS so the calibration script and the tests can override them.
"""
import math
import warnings

import numpy as np
import pandas as pd

from . import calendars, catalog
from .catalog import Series

PARAMS = {
    "jump_warn": 5.0, "jump_error": 8.0, "jump_window": 250,
    "s_min": {"rate": 1.0, "price": 5e-4},  # floors of the jump scale: 1 bp for rates, 5 bp of return for prices
    "frozen_p": 1e-4, "frozen_window": 60,  # 1e-3 gave 67 alerts on the history, 10 of 12 sampled were noise; 1e-4 gives 27 and keeps 5-day freezes at 80 %
    "scale_ratio": 20.0,
    "cross_tol": 0.012, "cross_move_k": 0.75,  # independent fixing vs ECB 14:15 CET: about 8 h apart, 4 x 0.5 % x sqrt(8/24); plus 0.75 x the other source's move that day
    "svensson_tol_bp": 0.1,
    "peer_warn": 6.0, "peer_window": 250, "peer_min_corr": 0.5, "lag_max_struct": 0.15,  # residual of a move after regressing on the neighbours' moves
    "corroborate_z": 4.0,  # a jump is a market move (INFO) when a neighbour moved this much the same day
    "lag_window": 10, "lag_gain": 0.9, "lag_min": 0.6,  # moves matching the neighbours' previous day better than the same day
    "mirror_tol_bp": 0.5, "mirror_tol_rel": 5e-4,
}


def _f(s, d, check, sev, detail):
    return {"series": s.id, "date": pd.Timestamp(d).date() if d is not None else None, "check": check, "severity": sev, "detail": detail}


def moves(v: pd.Series, s: Series) -> pd.Series:
    """Rates and spreads move in bp; prices, indices, FX and crypto in log return (undefined across a sign change: NaN, left to the bounds and scale checks)."""
    if s.kind == "rate":
        return v.diff() * 100
    ratio = v / v.shift()
    return np.log(ratio.where(ratio > 0))


def rolling_mad(x: pd.Series, window: int, min_periods: int = 30) -> pd.Series:
    """Median absolute deviation of the `window` values before each point (the point itself excluded); NaN until `min_periods` are known."""
    a = np.concatenate([np.full(window - 1, np.nan), x.shift().to_numpy(float)])
    w = np.lib.stride_tricks.sliding_window_view(a, window)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        med = np.nanmedian(w, axis=1)
        mad = np.nanmedian(np.abs(w - med[:, None]), axis=1)
    mad[np.sum(~np.isnan(w), axis=1) < min_periods] = np.nan
    return pd.Series(mad, index=x.index)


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
    """Factor-100 style breaks, on prices only: rates can sit near zero or below, where a ratio means nothing. A sign change is a break too."""
    if s.kind != "price":
        return []
    r = (v / v.shift()).dropna()
    bad = r[(r > PARAMS["scale_ratio"]) | (r < 1 / PARAMS["scale_ratio"])]
    return [_f(s, d, "scale_break", "ERROR", f"ratio to previous value {x:.3g}") for d, x in bad.items()]


def check_completeness(v, s, asof):
    if len(v) == 0:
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
    step = s.step * 100 if s.kind == "rate" else s.step / abs(float(v.iloc[-1]))  # abs: WTI settled at -36.98 in April 2020
    if sig_unit <= 0 or step <= 0:
        return None
    p = step / (sig_unit * math.sqrt(2 * math.pi))
    return None if p >= 1 else max(2, math.ceil(1 + math.log(PARAMS["frozen_p"]) / math.log(p)))


def check_frozen(v, s):
    if s.frozen_exempt or s.kind == "param" or len(v) < 3:
        return []
    out, a = [], v.to_numpy()
    starts = np.flatnonzero(np.r_[True, a[1:] != a[:-1]])
    lengths = np.diff(np.r_[starts, len(a)])
    # local k: recomputed on a trailing window so a regime change (zero rates) does not trigger alerts; only runs of 3+ can matter
    for i, n in zip(starts[lengths >= 3], lengths[lengths >= 3]):
        if i + 1 <= 40:
            continue
        k = frozen_k(v.iloc[max(0, i - PARAMS["frozen_window"]):i + 1], s)
        if k is not None and n >= k:
            out.append(_f(s, v.index[i + n - 1], "frozen", "ERROR" if n >= 2 * k else "WARN", f"{n} identical values since {v.index[i].date()} (threshold {k})"))
    return out


def check_jumps(v, s):
    if s.kind == "param" or s.frozen_exempt or len(v) < 40:  # policy rates move by decision, in steps
        return []
    sc = jump_scores(v, s).dropna()
    z = sc.z
    nxt = z.shift(-1)
    both = np.minimum(z.abs(), nxt.abs())
    rt = (np.sign(z) != np.sign(nxt)) & (both > PARAMS["jump_warn"])
    # A bad quote does not survive its next day, a market move does. A big jump therefore blocks only when it is the latest value (cannot be
    # confirmed yet) or was reversed the next day by a comparable move; one that persisted is a WARN to read, not a reason to stop the desk.
    out = []
    for d, x in z[z.abs() > PARAMS["jump_warn"]].items():
        blocking = abs(x) > PARAMS["jump_error"] and (d == v.index[-1] or bool(rt[d]))
        out.append(_f(s, d, "jump", "ERROR" if blocking else "WARN", f"robust z = {x:+.1f}" + ("" if blocking or abs(x) <= PARAMS["jump_error"] else ", persisted the next day")))
    out += [_f(s, d, "round_trip", "ERROR" if both[d] > PARAMS["jump_error"] else "WARN", "move reversed the next day (bad quote corrected)") for d in z.index[rt]]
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


def check_pair(v, other, s, name, severity):
    """Same quantity from two providers on their common days. A `mirror` (copy of the same upstream) must agree to the quoting precision;
    a `cross` (independent fixing) only within the timing gap."""
    j = pd.concat([v, other], axis=1, join="inner").dropna()
    if j.empty:
        return []
    if name == "mirror" and s.kind == "rate":
        gap = (j.iloc[:, 0] - j.iloc[:, 1]).abs() * 100
        bad, fmt = gap > PARAMS["mirror_tol_bp"], lambda g: f"{g:.2f} bp"
    else:
        gap = (j.iloc[:, 0] / j.iloc[:, 1] - 1).abs()
        # two fixings hours apart legitimately differ more on a day the market moved: the allowance grows with the day's move, taken as the
        # smaller of the two sources' moves so that a bad quote in either one cannot excuse itself
        mv = (j / j.shift() - 1).abs().min(axis=1).fillna(0)
        tol = PARAMS["mirror_tol_rel"] if name == "mirror" else PARAMS["cross_tol"] + PARAMS["cross_move_k"] * mv
        bad, fmt = gap > tol, lambda g: f"{g:.2%}"
    return [_f(s, d, "cross_source" if name == "cross" else "mirror", severity, f"differs {fmt(g)} from the {name} source") for d, g in gap[bad].items()]


def _composite(nb, wide, series):
    """Average of the neighbours' moves, each in units of its own robust scale; the regression beta absorbs the overall scale."""
    cols = []
    for n in nb:
        if n not in wide:
            continue
        m = moves(wide[n].dropna(), series[n]).dropna()
        mad = 1.4826 * np.median(np.abs(m - m.median())) if len(m) else 0
        if mad > 0:
            cols.append(m / mad)
    return pd.concat(cols, axis=1).mean(axis=1) if cols else None


def peer_scores(sid, nb, wide, series):
    """Move of a series, its neighbours' composite move, a rolling beta (past data only) and the residual with its robust z."""
    s = series[sid]
    p = _composite(nb, wide, series)
    if p is None:
        return None
    x = moves(wide[sid].dropna(), s)
    j = pd.concat([x.rename("x"), p.rename("p")], axis=1).dropna()
    if len(j) < 100:
        return None
    cap = lambda c: c.clip(-6 * 1.4826 * c.abs().median(), 6 * 1.4826 * c.abs().median())
    xw, pw = cap(j.x), cap(j.p)  # winsorised for the fit only, so past spikes do not tilt beta
    w = PARAMS["peer_window"]
    beta = (xw.rolling(w, min_periods=60).cov(pw) / pw.rolling(w, min_periods=60).var()).shift()
    e = j.x - beta * j.p
    scale = np.maximum(1.4826 * rolling_mad(e, w), PARAMS["s_min"][s.kind])
    return pd.DataFrame({"x": j.x, "p": j.p, "beta": beta, "e": e, "z": e / scale})


def pair_ok(ps) -> tuple[bool, bool]:
    """Gates of a series/neighbours pair, fixed on 2010-2019 only so the later years stay out-of-sample: (1) the neighbours must explain the series at all,
    (2) no structural one-day lead/lag (fixings hours apart would trigger the lag test by design)."""
    dev = ps.loc[:"2019-12-31"] if (ps.index <= "2019-12-31").sum() >= 250 else ps
    c0, c1 = dev.x.corr(dev.p), dev.x.corr(dev.p.shift())
    resid = bool(abs(c0) >= PARAMS["peer_min_corr"])
    return resid, resid and bool(abs(c1) < PARAMS["lag_max_struct"])


def check_peers(sid, nb, wide, series):
    """Two tests against the neighbours: the residual of the move (catches a spike too small for the series' own scale) and the lag test
    (catches a block of values shifted by one day, whose own moves look normal)."""
    s = series[sid]
    if s.kind == "param" or s.frozen_exempt or sid not in wide:
        return []
    ps = peer_scores(sid, nb, wide, series)
    return [] if ps is None else peer_findings(s, ps)


def peer_findings(s, ps):
    resid_ok, lag_ok = pair_ok(ps)
    if not resid_ok:
        return []
    z = ps.z.dropna()
    out = [_f(s, d, "peer_residual", "WARN", f"move {ps.x[d]:+.4g} vs {ps.beta[d] * ps.p[d]:.4g} expected from neighbours (z = {x:+.1f})") for d, x in z[z.abs() > PARAMS["peer_warn"]].items()]
    if not lag_ok:
        return out
    lw = PARAMS["lag_window"]
    c0, c1 = ps.x.rolling(lw).corr(ps.p), ps.x.rolling(lw).corr(ps.p.shift())
    hit = (c1 - c0 > PARAMS["lag_gain"]) & (c1 > PARAMS["lag_min"])
    out += [_f(s, d, "lag_shift", "WARN", f"last {lw} moves match the neighbours' previous day (r = {c1[d]:.2f}) better than the same day (r = {c0[d]:.2f})") for d in ps.index[hit]]
    return out


def corroborate(findings: list, nbmap: dict, zs: dict) -> list:
    """A jump that an independent neighbour also shows the same day is a market move, not a data error: INFO, kept in the report."""
    out = []
    for f in findings:
        if f["check"] in ("jump", "round_trip") and f["severity"] in ("WARN", "ERROR"):
            d = pd.Timestamp(f["date"])
            seen = []
            for n in nbmap.get(f["series"], []):
                if n not in zs:
                    continue
                zn = zs[n]
                i = zn.index.searchsorted(d)
                near = zn.iloc[max(0, i - 1):i + 2]  # same day and the adjacent ones: the closes are hours apart across time zones
                near = near[(near.index >= d - pd.Timedelta(days=3)) & (near.index <= d + pd.Timedelta(days=3))]
                if len(near) and near.abs().max() > PARAMS["corroborate_z"]:
                    seen.append((n, near.loc[near.abs().idxmax()]))
            if seen:
                f = {**f, "severity": "INFO", "detail": f["detail"] + "; market move, also on " + ", ".join(f"{n} (z={z:+.1f})" for n, z in seen)}
        out.append(f)
    return out


def run_all(wide: pd.DataFrame, series: dict, asof) -> pd.DataFrame:
    out, zs, nbmap = [], {}, catalog.neighbors(series)
    for sid, s in series.items():
        if sid in wide and s.kind != "param" and not s.frozen_exempt and wide[sid].notna().sum() >= 40:
            zs[sid] = jump_scores(wide[sid].dropna(), s).dropna().z
    for sid, s in series.items():
        if sid not in wide:
            out.append(_f(s, None, "no_data", "ERROR", "series is empty"))
            continue
        v = wide[sid].dropna()
        out += check_completeness(v, s, asof) + check_freshness(v, s, asof) + check_bounds(v, s)
        out += check_scale(v, s) + check_frozen(v, s) + check_jumps(v, s) + check_peers(sid, nbmap.get(sid, []), wide, series)
        for name, sev in (("mirror", "ERROR"), ("cross", "WARN")):
            o = getattr(s, name)
            if o and o in wide:
                out += check_pair(v, wide[o].dropna(), s, name, sev)
    out += check_curve(wide, series)
    cols = ["series", "date", "check", "severity", "detail"]
    return pd.DataFrame(corroborate(out, nbmap, zs), columns=cols)


def load_wide(con) -> pd.DataFrame:
    df = con.execute("SELECT series, date, value FROM silver_latest").df()
    df["date"] = pd.to_datetime(df["date"])
    return df.pivot(index="date", columns="series", values="value").sort_index()
