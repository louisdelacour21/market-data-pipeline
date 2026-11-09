"""Anomaly bench: inject known anomalies into real series (2020-2026), measure how many the unchanged checks catch.

Thresholds are the ones in qc.PARAMS, fixed by design before this run; they were not tuned on this data. One anomaly type per run,
injections at least 30 business days apart, a detection = a new WARN/ERROR finding of the series inside the injected window.
Writes docs/BENCH.md.
"""
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, "src")
from mdq import catalog, qc, store

N = 40
SERIES = ["ECB_EURUSD", "ECB_EURJPY", "UST_10Y", "YF_SPX"]
ASOF = "2026-11-09"
rng = np.random.default_rng(42)


def wilson(k, n, z=1.96):
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return c - h, c + h


def local_sigma(v, s, i):
    x = qc.moves(v.iloc[max(0, i - 250):i], s).dropna()
    return 1.4826 * np.median(np.abs(x - np.median(x)))


def positions(v):
    cand = np.arange(300, len(v) - 40)
    cand = cand[v.index[cand] >= pd.Timestamp("2020-01-01")]
    out = []
    for i in rng.permutation(cand):
        if all(abs(i - j) > 30 for j in out):
            out.append(int(i))
        if len(out) == N:
            break
    return sorted(out)


def inject(kind, v, s, i, k=None):
    """Returns (series, window of dates)."""
    v = v.copy()
    if kind == "spike":
        sig = local_sigma(v, s, i)
        sign = rng.choice([-1, 1])
        v.iloc[i] = v.iloc[i] + sign * k * sig / 100 if s.kind == "rate" else v.iloc[i] * math.exp(sign * k * sig)
        return v, [v.index[i]]
    if kind == "frozen5" or kind == "frozen10":
        n = 5 if kind == "frozen5" else 10
        v.iloc[i:i + n] = v.iloc[i]
        return v, list(v.index[i:i + n])
    if kind == "gap":
        d = v.index[i]
        return v.drop(d), [d]
    if kind == "x100":
        v.iloc[i] *= 100
        return v, [v.index[i]]
    if kind == "inverted":
        v.iloc[i] = 1 / v.iloc[i]
        return v, [v.index[i]]
    if kind == "shift1d":
        v.iloc[i:i + 10] = v.iloc[i - 1:i + 9].to_numpy()
        return v, list(v.index[i:i + 10])
    if kind == "holiday":
        d = v.index[i] + pd.Timedelta(days=1)
        while d in v.index or d.weekday() < 5:
            d += pd.Timedelta(days=1)
        v.loc[d] = v.iloc[i]
        return v.sort_index(), [d]
    raise ValueError(kind)


def findings(v, s):
    w = pd.DataFrame({s.id: v})
    f = qc.run_all(w, {s.id: s}, ASOF)
    f = f[f.severity.isin(["WARN", "ERROR"])]
    return {(str(r.date), r.check) for r in f.itertuples()}


def main():
    con = store.connect()
    wide = qc.load_wide(con)
    S = catalog.load()
    kinds = [("spike", k) for k in (3, 5, 8, 12, 20)] + [("frozen5", None), ("frozen10", None), ("gap", None), ("x100", None), ("inverted", None), ("shift1d", None), ("holiday", None)]
    rows, base_rate = [], []
    for sid in SERIES:
        s, v = S[sid], wide[sid].dropna()
        base = findings(v, s)
        base_rate.append((sid, len(base), len(v)))
        pos = positions(v)
        for kind, k in kinds:
            if kind == "x100" and s.kind != "price" or kind == "inverted" and sid not in ("ECB_EURUSD",):
                continue
            hit = 0
            for i in pos:
                w, window = inject(kind, v, s, i, k)
                new = findings(w, s) - base
                days = {str(d.date()) for d in window}
                hit += any(d in days for d, _ in new)
            rows.append({"series": sid, "anomaly": kind if k is None else f"spike {k} sigma", "n": len(pos), "caught": hit})
    df = pd.DataFrame(rows)
    g = df.groupby("anomaly", sort=False)[["n", "caught"]].sum().reset_index()
    g["recall"] = g.caught / g.n
    g[["lo", "hi"]] = [wilson(c, n) for c, n in zip(g.caught, g.n)]
    md = ["# Anomaly bench", "", f"Real series ({', '.join(SERIES)}), 2020-2026, {N} injections per type and series, thresholds fixed in `qc.PARAMS` (not tuned on this data).",
          "A detection is a new WARN or ERROR finding on the series inside the injected window. 95 % Wilson intervals.", "",
          "| Anomaly | Injected | Caught | Recall | 95 % interval |", "|---|---|---|---|---|"]
    md += [f"| {r.anomaly} | {r.n} | {r.caught} | {r.recall:.0%} | {r.lo:.0%} - {r.hi:.0%} |" for r in g.itertuples()]
    md += ["", "Findings already present on the untouched real series (not counted as detections):", ""]
    md += [f"- {sid}: {n} findings over {m} observations ({1000 * n / m:.0f} per 1000)" for sid, n, m in base_rate]
    md += ["", ("Limits: the injected series are real, so natural events (March 2020) sit in the baseline; spikes are scaled to the trailing robust scale of the series; "
           "the author of the bench is the author of the checks (self-review, not independent validation).")]
    Path("docs").mkdir(exist_ok=True)
    Path("docs/BENCH.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))


if __name__ == "__main__":
    main()
