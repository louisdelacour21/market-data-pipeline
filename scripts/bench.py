"""Anomaly bench: inject known anomalies into real series, measure how many the unchanged checks catch.

Thresholds are the ones in qc.PARAMS. The peer and lag gates and thresholds were fixed on 2010-2019 only (docs/CALIBRATION.md); the
test period 2020-2026 was not used to choose them. Injections are at least 30 business days apart, a detection = a new WARN/ERROR
finding on the injected series inside the injected window, found by running the full set of checks on the series together with its
neighbours (peers, cross source, mirror). INFO findings are not detections. Writes docs/BENCH.md.

    python scripts/bench.py            # about 15 minutes on 20 cores
"""
import hashlib
import math
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, "src")
from mdq import catalog, qc, store

SERIES = ["ECB_EURUSD", "ECB_EURJPY", "UST_10Y", "UST_2Y", "ECB_YC_10Y", "YF_SPX", "YF_BTC", "FRED_DCOILWTICO"]
PERIODS = {"dev": ("2012-01-01", "2019-12-31", 15), "test": ("2020-01-01", "2026-12-31", 30)}  # name: first day, last day, injections per type
ASOF = "2026-11-09"
KINDS = [("spike", k) for k in (3, 5, 8, 12, 20)] + [("frozen5", None), ("frozen10", None), ("gap", None), ("x100", None), ("inverted", None),
                                                      ("shift1d", None), ("holiday", None)]
V1 = {"spike 3 sigma": "4%", "spike 5 sigma": "49%", "shift1d": "7%"}  # first version of the checks (no peers), 4 series, 2020-2026
_W = _S = None


def wilson(k, n, z=1.96):
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return c - h, c + h


def local_sigma(v, s, i):
    x = qc.moves(v.iloc[max(0, i - 250):i], s).dropna()
    return 1.4826 * np.median(np.abs(x - np.median(x)))


def positions(v, lo, hi, n, rng):
    cand = np.arange(300, len(v) - 40)
    cand = cand[(v.index[cand] >= pd.Timestamp(lo)) & (v.index[cand] <= pd.Timestamp(hi))]
    out = []
    for i in rng.permutation(cand):
        if all(abs(i - j) > 30 for j in out):
            out.append(int(i))
        if len(out) == n:
            break
    return sorted(out)


def inject(kind, v, s, i, k, rng):
    """Returns (series with the anomaly, dates of the injected window)."""
    v = v.copy()
    if kind == "spike":
        sig, sign = local_sigma(v, s, i), rng.choice([-1, 1])
        v.iloc[i] = v.iloc[i] + sign * k * sig / 100 if s.kind == "rate" else v.iloc[i] * math.exp(sign * k * sig)
        return v, [v.index[i]]
    if kind in ("frozen5", "frozen10"):
        n = 5 if kind == "frozen5" else 10
        v.iloc[i:i + n] = v.iloc[i]
        return v, list(v.index[i:i + n])
    if kind == "gap":
        return v.drop(v.index[i]), [v.index[i]]
    if kind == "x100":
        v.iloc[i] *= 100
        return v, [v.index[i]]
    if kind == "inverted":
        v.iloc[i] = 1 / v.iloc[i]
        return v, [v.index[i]]
    if kind == "shift1d":  # a block published one day late: each value is the previous day's
        v.iloc[i:i + 10] = v.iloc[i - 1:i + 9].to_numpy()
        return v, list(v.index[i:i + 10])
    if kind == "holiday":  # a value on a closed day
        d = v.index[i] + pd.Timedelta(days=1)
        while d in v.index or d.weekday() < 5:
            d += pd.Timedelta(days=1)
        v.loc[d] = v.iloc[i]
        return v.sort_index(), [d]
    raise ValueError(kind)


def init(wide, series):
    global _W, _S
    _W, _S = wide, series


def local(sid):
    """The series, its neighbours, its second sources and, for the ECB curve, the whole curve with its parameters."""
    s, nb = _S[sid], catalog.neighbors(_S)
    ids = {sid, *nb.get(sid, []), *(o for o in (s.mirror, s.cross) if o)}
    if sid.startswith("ECB_YC_"):
        ids |= {c for c in _S if c.startswith(("ECB_YC_", "ECB_SV_"))}
    ids = sorted(i for i in ids if i in _W)
    return {i: _S[i] for i in ids}, _W[ids]


def findings(sid, v, sub, w):
    w = w.reindex(w.index.union(v.index)).copy()
    w[sid] = v
    f = qc.run_all(w, sub, ASOF)
    f = f[(f.series == sid) & f.severity.isin(["WARN", "ERROR"])]
    return {(str(r.date), r.check) for r in f.itertuples()}


def task(args):
    sid, period, seed = args
    lo, hi, n = PERIODS[period]
    rng = np.random.default_rng(seed)
    sub, w = local(sid)
    v = _W[sid].dropna()
    base = findings(sid, v, sub, w)
    inwin = [d for d, _ in base if lo <= d <= hi]
    nobs = int(((v.index >= lo) & (v.index <= hi)).sum())
    rows = []
    pos = positions(v, lo, hi, n, rng)
    for kind, k in KINDS:
        s = _S[sid]
        if kind == "x100" and s.kind != "price" or kind == "inverted" and sid != "ECB_EURUSD":
            continue
        hit = 0
        for i in pos:
            inj, window = inject(kind, v, s, i, k, rng)
            new = findings(sid, inj, sub, w) - base
            days = {str(d.date()) for d in window}
            hit += any(d in days for d, _ in new)
        rows.append({"series": sid, "period": period, "anomaly": kind if k is None else f"spike {k} sigma", "n": len(pos), "caught": hit})
    return rows, (sid, period, len(inwin), nobs)


def table(df, name):
    g = df[df.period == name].groupby("anomaly", sort=False)[["n", "caught"]].sum().astype(int)
    g["recall"] = g.caught / g.n
    g[["lo", "hi"]] = [wilson(c, n) for c, n in zip(g.caught, g.n)]
    return g


def main():
    wide, S = qc.load_wide(store.connect()), catalog.load()
    jobs = [(sid, p, 1000 * i + j) for i, sid in enumerate(SERIES) for j, p in enumerate(PERIODS)]
    res, t0 = [], time.time()
    with ProcessPoolExecutor(min(len(jobs), 20), initializer=init, initargs=(wide, S)) as ex:
        for fut in as_completed([ex.submit(task, j) for j in jobs]):
            res.append(fut.result())
            print(f"{len(res)}/{len(jobs)} jobs done after {time.time() - t0:.0f} s", flush=True)
    df = pd.DataFrame([r for rows, _ in res for r in rows])
    base = pd.DataFrame([b for _, b in res], columns=["series", "period", "findings", "obs"])
    dev, test = table(df, "dev"), table(df, "test")
    md = ["# Anomaly bench", "",
          f"Checks version `{hashlib.sha1(Path('src/mdq/qc.py').read_bytes()).hexdigest()[:10]}` (sha1 of `src/mdq/qc.py`), data as of {ASOF}. "
          f"Real series ({', '.join(SERIES)}). Anomalies are injected into the real data, then the unchanged checks run on the series together with its neighbours.",
          "A detection is a new WARN or ERROR finding on the series inside the injected window; confirmed market moves (INFO) never count. 95 % Wilson intervals.", "",
          "**Out-of-sample.** The thresholds and gates of the cross-series checks were chosen on 2010-2019 only (`docs/CALIBRATION.md`). "
          "The test column (2020-2026, which includes March 2020 and 2022) was never used to choose them.", "",
          "| Anomaly | Dev 2012-2019 | Test 2020-2026 | Test 95 % interval | First version (no cross-series checks) |", "|---|---|---|---|---|"]
    md += [f"| {a} | {dev.loc[a].recall:.0%} ({dev.loc[a].caught}/{dev.loc[a].n}) | **{r.recall:.0%}** ({r.caught}/{r.n}) | {r.lo:.0%} - {r.hi:.0%} | {V1.get(a, 'same')} |"
           for a, r in test.iterrows()]
    md += ["", "Findings already present on the untouched real series (not counted as detections), WARN and ERROR, per 1000 observations:", "",
           "| Series | Dev | Test |", "|---|---|---|"]
    for sid in SERIES:
        c = {p: base[(base.series == sid) & (base.period == p)].iloc[0] for p in PERIODS}
        md.append(f"| {sid} | {1000 * c['dev'].findings / c['dev'].obs:.1f} | {1000 * c['test'].findings / c['test'].obs:.1f} |")
    tot = {p: base[base.period == p] for p in PERIODS}
    md.append(f"| **all** | **{1000 * tot['dev'].findings.sum() / tot['dev'].obs.sum():.1f}** | **{1000 * tot['test'].findings.sum() / tot['test'].obs.sum():.1f}** |")
    md += ["", "Limits: the injected series are real, so natural events sit in the baseline and are not counted; spikes are scaled to the trailing robust scale of the series; "
           "the bench and the checks have the same author (self-review, not independent validation); a detection on a 3 sigma spike is only possible when a neighbour "
           "explains the series well, so equity and crypto series, whose neighbours are weak, stay low by construction."]
    Path("docs").mkdir(exist_ok=True)
    Path("docs/BENCH.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    df.to_csv("docs/bench-raw.csv", index=False)
    print("\n".join(md))


if __name__ == "__main__":
    main()
