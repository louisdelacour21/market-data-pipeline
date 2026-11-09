"""Gold layer and daily sign-off. gold = one row per (series, expected day) with how the value was obtained and how far to trust it.

Fill order, stopping at the first that works: a second source (mirror or cross) on that day, then a regression on the declared neighbours
(only the day right after an observed value, only for pairs whose neighbours explain the series), then the last value carried forward
(at most MAX_AGE business days). Nothing is filled beyond that: a hole is reported, not hidden.
"""
import json
import math
from datetime import date as _date
from pathlib import Path

import pandas as pd
import yaml

from . import calendars, catalog, qc

MAX_AGE = 5
ROOT = Path(__file__).resolve().parents[2]
OVERRIDES = ROOT / "overrides" / "overrides.yaml"
SIGNOFF = ROOT / "signoff"
WINDOW_DAYS = 7  # a daily sign-off judges findings from the last week; older ones stay in the report
MAX_OVERRIDE_DAYS = 90  # an override is a decision with an end date, not a permanent mute
CHECKS = {"bounds", "scale_break", "missing", "unexpected", "stale", "frozen", "jump", "round_trip", "svensson",
          "cross_source", "mirror", "peer_residual", "lag_shift", "no_data"}


def validate_overrides(path=OVERRIDES, series=None) -> list[str]:
    """Problems of the override file, one string each (empty = valid). Run in CI: a bad entry fails the build instead of silently muting a check."""
    d = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    out = []
    for i, o in enumerate(d.get("overrides") or []):
        tag = f"override #{i + 1}"
        missing = [k for k in ("series", "date", "check", "reason", "reviewer", "expires") if not str(o.get(k) or "").strip()]
        if missing:
            out.append(f"{tag}: missing {', '.join(missing)}")
            continue
        if series is not None and o["series"] not in series:
            out.append(f"{tag}: unknown series {o['series']}")
        if o["check"] not in CHECKS:
            out.append(f"{tag}: unknown check {o['check']}")
        try:
            day, end = pd.Timestamp(o["date"]), pd.Timestamp(o["expires"])
        except ValueError:
            out.append(f"{tag}: date and expires must be ISO dates")
            continue
        if end < day or (end - day).days > MAX_OVERRIDE_DAYS:
            out.append(f"{tag}: expires must be within {MAX_OVERRIDE_DAYS} days after the date")
        if len(str(o["reason"]).strip()) < 15:
            out.append(f"{tag}: the reason is too short to be reviewed")
    return out


def load_overrides(path=OVERRIDES, asof=None) -> set:
    """Active overrides as (series, date, check). One that expired no longer applies: the finding comes back."""
    d = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    today = pd.Timestamp(asof) if asof is not None else pd.Timestamp(_date.today())
    return {(o["series"], str(o["date"]), o["check"]) for o in d.get("overrides") or [] if pd.Timestamp(o["expires"]) >= today}


def peer_estimate(sid, nb, wide, series) -> pd.Series:
    """Value the neighbours imply on the days the series is missing: previous value moved by beta x the neighbours' composite move.
    Empty when the neighbours do not explain the series (same correlation gate as the peer check)."""
    s = series[sid]
    ps = qc.peer_scores(sid, nb, wide, series)
    p = qc._composite(nb, wide, series)
    if ps is None or p is None or not qc.pair_ok(ps)[0]:
        return pd.Series(dtype=float)
    v, beta = wide[sid].dropna(), ps.beta.dropna()
    out = {}
    for d in p.index.difference(v.index):
        before = v.index[v.index < d]
        b = beta.asof(d)
        if len(before) == 0 or pd.isna(b):
            continue
        x = b * p[d]
        out[d] = v[before[-1]] + x / 100 if s.kind == "rate" else v[before[-1]] * math.exp(x)
    return pd.Series(out, dtype=float)


def build_gold(wide: pd.DataFrame, series: dict, findings: pd.DataFrame, asof, overrides=frozenset(), peer_fill=True) -> pd.DataFrame:
    rank = ["OK", "OVERRIDDEN", "WARN", "ERROR"]
    sev = {}
    for r in findings.dropna(subset=["date"]).itertuples():
        if r.severity not in rank:  # INFO: a confirmed market move, the value is fine
            continue
        level = "OVERRIDDEN" if (r.series, str(r.date), r.check) in overrides else r.severity
        key = (r.series, str(r.date))
        sev[key] = max(sev.get(key, "OK"), level, key=rank.index)
    nbmap = catalog.neighbors(series)
    rows = []
    for sid, s in series.items():
        if s.kind == "param" or sid not in wide:
            continue
        v = wide[sid].dropna()
        days = calendars.expected_days(s.calendar, v.index.min(), calendars.last_expected(s.calendar, asof, s.lag))
        second = {o: wide[o].dropna() for o in (s.mirror, s.cross) if o and o in wide}
        est = peer_estimate(sid, nbmap.get(sid, []), wide, series) if peer_fill and nbmap.get(sid) and len(days.difference(v.index)) else pd.Series(dtype=float)
        last_val, last_day, n_since = None, None, 0
        for d in days:
            status = sev.get((sid, str(d.date())), "OK")
            other = next((o[d] for o in second.values() if d in o.index), None)
            if d in v.index:
                val, how, src = v[d], "observed", d
                last_val, last_day, n_since = val, d, 0
            elif other is not None:
                val, how, src = other, "second_source", d
                status = "FILLED" if status in ("OK", "WARN") else status
            elif d in est.index and last_val is not None and n_since == 0:
                val, how, src = est[d], "peer_regression", last_day
                status = "FILLED" if status in ("OK", "WARN") else status
            elif last_val is not None and n_since + 1 <= MAX_AGE:
                n_since += 1
                val, how, src = last_val, "last_value", last_day
                status = "FILLED" if status in ("OK", "WARN") else status
            else:
                n_since += 1
                val, how, src, status = None, "missing", None, "ERROR"
            rows.append((sid, d.date(), val, how, src.date() if src is not None else None, (d - src).days if src is not None else None, status))
    return pd.DataFrame(rows, columns=["series", "date", "value", "fill_method", "source_date", "age_days", "qc_status"])


def signoff(findings: pd.DataFrame, asof, overrides=frozenset(), n_series=0) -> dict:
    """VALID / WITH RESERVATIONS / BLOCKED. BLOCKED while an ERROR in the window has no reviewed override. INFO never counts."""
    asof = pd.Timestamp(asof)
    f = findings.copy()
    f["d"] = pd.to_datetime(f["date"])
    recent = f[f.d.isna() | (f.d >= asof - pd.Timedelta(days=WINDOW_DAYS))]
    ov = recent.apply(lambda r: (r.series, str(r.date), r.check) in overrides, axis=1) if len(recent) else pd.Series(dtype=bool)
    live = recent[~ov] if len(recent) else recent
    errors, warns, infos = live[live.severity == "ERROR"], live[live.severity == "WARN"], live[live.severity == "INFO"]
    status = "BLOCKED" if len(errors) else "WITH RESERVATIONS" if len(warns) else "VALID"
    brief = lambda d: [{"series": r.series, "date": str(r.date), "check": r.check, "detail": r.detail} for r in d.head(50).itertuples()]
    return {"date": str(asof.date()), "status": status, "series": n_series, "window_days": WINDOW_DAYS,
            "errors": len(errors), "warnings": len(warns), "info": len(infos), "overridden": int(ov.sum()) if len(recent) else 0,
            "blocking": brief(errors), "reservations": brief(warns)}


def write_signoff(doc: dict, root=SIGNOFF) -> Path:
    Path(root).mkdir(parents=True, exist_ok=True)
    p = Path(root) / f"{doc['date']}.json"
    p.write_text(json.dumps(doc, indent=2), encoding="utf-8")
    return p
