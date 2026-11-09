"""Calibration grid for the cross-series checks, run on the development period (2010-2019) and, only for reporting, on the test period (2020-2026).

For each setting of peer_warn and of the lag-shift gate it counts false alarms per 1000 observations on the untouched series and the recall of injected
3 sigma / 5 sigma spikes and 10-day one-day shifts, 20 injections per type and series. Prints the table kept in docs/calibration-raw.txt; the choice is in docs/CALIBRATION.md.

    python scripts/calibrate.py > docs/calibration-raw.txt     # about 5 minutes
"""
import math
import sys
import time

sys.path.insert(0, "src")
import numpy as np

from mdq import catalog, qc, store

con = store.connect(); S = catalog.load(); w = qc.load_wide(con)
NB = catalog.neighbors(S)
rng = np.random.default_rng(7)
IDS = ["ECB_EURUSD", "UST_10Y", "UST_2Y", "ECB_YC_10Y", "ECB_YC_5Y", "YF_SPX", "YF_SX5E", "YF_BTC", "FRED_DCOILWTICO"]
def local_sigma(v, s, i):
    x = qc.moves(v.iloc[max(0, i - 250):i], s).dropna()
    return 1.4826 * np.median(np.abs(x - np.median(x)))
def positions(v, lo, hi, n=20):
    idx = np.flatnonzero((v.index >= lo) & (v.index <= hi)); idx = idx[(idx > 300) & (idx < len(v) - 40)]
    out = []
    for i in rng.permutation(idx):
        if all(abs(i - j) > 30 for j in out): out.append(int(i))
        if len(out) == n: break
    return out
GRID = [{"peer_warn": a, "lag_window": lw, "lag_gain": g, "lag_min": m} for a in (5, 6, 8, 10) for lw, g, m in ((10, 0.9, 0.6), (10, 1.2, 0.7), (20, 0.8, 0.6), (20, 1.0, 0.7))]
PER = {"dev": ("2010-06-01", "2019-12-31"), "test": ("2020-01-01", "2026-12-31")}
def flags(s, ps, cfg):
    old = {k: qc.PARAMS[k] for k in cfg}; qc.PARAMS.update(cfg)
    try: return {(str(f["date"]), f["check"]) for f in qc.peer_findings(s, ps)}
    finally: qc.PARAMS.update(old)
# stats[cfg_idx][period] = dict
stats = [{p: {"n": 0, "fa_r": 0, "fa_l": 0, "s3": [0, 0], "s5": [0, 0], "sh": [0, 0]} for p in PER} for _ in GRID]
t0 = time.time()
for sid in IDS:
    s = S[sid]; v = w[sid].dropna()
    ps0 = qc.peer_scores(sid, NB[sid], w, S)
    base = [flags(s, ps0, c) for c in GRID]
    for per, (lo, hi) in PER.items():
        m = (ps0.index >= lo) & (ps0.index <= hi)
        for ci, c in enumerate(GRID):
            st = stats[ci][per]; st["n"] += m.sum()
            for d, ch in base[ci]:
                if lo <= d <= hi: st["fa_r" if ch == "peer_residual" else "fa_l"] += 1
        for kind in ("s3", "s5", "sh"):
            for i in positions(v, lo, hi):
                vv = v.copy()
                if kind != "sh":
                    k = int(kind[1]); sg = local_sigma(v, s, i); sign = rng.choice([-1, 1])
                    vv.iloc[i] = vv.iloc[i] + sign * k * sg / 100 if s.kind == "rate" else vv.iloc[i] * math.exp(sign * k * sg)
                    win = {str(v.index[i].date())}; chk = "peer_residual"
                else:
                    vv.iloc[i:i+10] = v.iloc[i-1:i+9].to_numpy()
                    win = {str(d.date()) for d in v.index[i:i+10]}; chk = "lag_shift"
                ww = w.copy(); ww[sid] = vv
                ps = qc.peer_scores(sid, NB[sid], ww, S)
                for ci, c in enumerate(GRID):
                    new = flags(s, ps, c) - base[ci]
                    stats[ci][per][kind][1] += 1; stats[ci][per][kind][0] += any(d in win and ch == chk for d, ch in new)
    print(sid, round(time.time() - t0), "s", flush=True)
for ci, c in enumerate(GRID):
    for per in PER:
        st = stats[ci][per]
        print(f"pw={c['peer_warn']} lw={c['lag_window']} g={c['lag_gain']} m={c['lag_min']} {per}: FAres {1000*st['fa_r']/st['n']:.2f} FAlag {1000*st['fa_l']/st['n']:.2f} | spike3 {st['s3'][0]}/{st['s3'][1]} spike5 {st['s5'][0]}/{st['s5'][1]} shift {st['sh'][0]}/{st['sh'][1]}")
