"""Gold layer and daily sign-off. gold = one row per (series, expected day) with how the value was obtained and how far to trust it.

Fill order, stopping at the first that works: the series' declared second source, then the last value carried forward (at most MAX_AGE business days).
Nothing is filled beyond that: a hole is reported, not hidden. Shortcut: no regression on a peer series yet.
"""
import json
from pathlib import Path

import pandas as pd
import yaml

from . import calendars

MAX_AGE = 5
ROOT = Path(__file__).resolve().parents[2]
OVERRIDES = ROOT / "overrides" / "overrides.yaml"
SIGNOFF = ROOT / "signoff"
WINDOW_DAYS = 7  # a daily sign-off judges findings from the last week; older ones stay in the report


def load_overrides(path=OVERRIDES) -> set:
    d = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    return {(o["series"], str(o["date"]), o["check"]) for o in d.get("overrides") or []}


def build_gold(wide: pd.DataFrame, series: dict, findings: pd.DataFrame, asof, overrides=frozenset()) -> pd.DataFrame:
    rank = ["OK", "OVERRIDDEN", "WARN", "ERROR"]
    sev = {}
    for r in findings.dropna(subset=["date"]).itertuples():
        level = "OVERRIDDEN" if (r.series, str(r.date), r.check) in overrides else r.severity
        key = (r.series, str(r.date))
        sev[key] = max(sev.get(key, "OK"), level, key=rank.index)
    rows = []
    for sid, s in series.items():
        if s.kind == "param" or sid not in wide:
            continue
        v = wide[sid].dropna()
        days = calendars.expected_days(s.calendar, v.index.min(), calendars.last_expected(s.calendar, asof, s.lag))
        other = wide[s.cross].dropna() if s.cross and s.cross in wide else pd.Series(dtype=float)
        last_val, last_day, n_since = None, None, 0
        for d in days:
            status = sev.get((sid, str(d.date())), "OK")
            if d in v.index:
                val, how, src = v[d], "observed", d
                last_val, last_day, n_since = val, d, 0
            elif d in other.index:
                val, how, src = other[d], "second_source", d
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
    """VALID / WITH RESERVATIONS / BLOCKED. BLOCKED while an ERROR in the window has no reviewed override."""
    asof = pd.Timestamp(asof)
    f = findings.copy()
    f["d"] = pd.to_datetime(f["date"])
    recent = f[f.d.isna() | (f.d >= asof - pd.Timedelta(days=WINDOW_DAYS))]
    ov = recent.apply(lambda r: (r.series, str(r.date), r.check) in overrides, axis=1) if len(recent) else pd.Series(dtype=bool)
    live = recent[~ov] if len(recent) else recent
    errors, warns = live[live.severity == "ERROR"], live[live.severity == "WARN"]
    status = "BLOCKED" if len(errors) else "WITH RESERVATIONS" if len(warns) else "VALID"
    brief = lambda d: [{"series": r.series, "date": str(r.date), "check": r.check, "detail": r.detail} for r in d.head(50).itertuples()]
    return {"date": str(asof.date()), "status": status, "series": n_series, "window_days": WINDOW_DAYS,
            "errors": len(errors), "warnings": len(warns), "overridden": int(ov.sum()) if len(recent) else 0,
            "blocking": brief(errors), "reservations": brief(warns)}


def write_signoff(doc: dict, root=SIGNOFF) -> Path:
    Path(root).mkdir(parents=True, exist_ok=True)
    p = Path(root) / f"{doc['date']}.json"
    p.write_text(json.dumps(doc, indent=2), encoding="utf-8")
    return p
