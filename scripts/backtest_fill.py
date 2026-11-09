"""Backtest of the peer-regression fill: hide real observed days, fill them, compare with the truth and with carrying the last value.

Only isolated days are hidden (the day before is observed), which is the only case the gold layer fills by regression. Errors are
in basis points of the level for prices and in basis points of yield for rates. Writes docs/FILL.md.

    python scripts/backtest_fill.py
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, "src")
from mdq import catalog, gold, qc, store

N_HIDE, START, SEED, BOOT = 120, "2020-01-01", 7, 2000


def errors(sid, nb, wide, series, rng):
    s, v = series[sid], wide[sid].dropna()
    days = v.index[(v.index >= START) & (np.arange(len(v)) > 300)]
    days = rng.permutation(days)[:N_HIDE]
    hidden = set(days)
    holed = wide.copy()
    holed.loc[days, sid] = np.nan
    est = gold.peer_estimate(sid, nb, holed, series)
    rows = []
    for d in est.index.intersection(days):
        before = v.index[v.index < d][-1]
        if before in hidden:
            continue  # the day before was hidden too: not a regression-fill case
        t, e, p = v[d], est[d], v[before]
        k = 100 if s.kind == "rate" else 1e4 / t  # rates are in %: bp of yield; prices: bp of level
        rows.append((sid, d, abs(e - t) * k, abs(p - t) * k))
    return rows, len(days)


def boot_ratio(a, b, rng):
    """Bootstrap 95 % interval of RMSE(fill) / RMSE(last value), resampling the days."""
    n, r = len(a), []
    for _ in range(BOOT):
        i = rng.integers(0, n, n)
        r.append(np.sqrt(np.mean(a[i] ** 2) / np.mean(b[i] ** 2)))
    return np.percentile(r, [2.5, 97.5])


def main():
    wide, S = qc.load_wide(store.connect()), catalog.load()
    nbmap, rng, out = catalog.neighbors(S), np.random.default_rng(SEED), []
    gated = []
    for sid in S:
        if S[sid].kind == "param" or sid not in wide or not nbmap.get(sid):
            continue
        rows, _ = errors(sid, nbmap[sid], wide, S, rng)
        (out.extend(rows) if rows else gated.append(sid))
    df = pd.DataFrame(out, columns=["series", "date", "fill_err", "last_err"])
    df.to_csv("docs/fill-raw.csv", index=False)
    md = ["# Peer-regression fill: backtest", "",
          f"{N_HIDE} real observed days per series since {START} are hidden (isolated days only), filled by `gold.peer_estimate` (previous value moved by beta x the "
          "neighbours' move, beta from past data, only when the neighbour correlation gate passes) and compared with the truth and with carrying the last value. "
          "Errors in basis points (of level for prices, of yield for rates). Ratio = RMSE(fill) / RMSE(last value); below 1 the regression is better; interval = bootstrap 95 % over days.", "",
          "| Series | Days filled | RMSE fill (bp) | RMSE last value (bp) | Ratio | 95 % interval |", "|---|---|---|---|---|---|"]
    for sid, g in df.groupby("series"):
        a, b = g.fill_err.to_numpy(), g.last_err.to_numpy()
        lo, hi = boot_ratio(a, b, rng)
        md.append(f"| {sid} | {len(g)} | {np.sqrt(np.mean(a**2)):.1f} | {np.sqrt(np.mean(b**2)):.1f} | **{np.sqrt(np.mean(a**2) / np.mean(b**2)):.2f}** | {lo:.2f} - {hi:.2f} |")
    md += ["", f"No fill (the gate refuses, so the gold layer carries the last value): {', '.join(gated) or 'none'}.", "",
           "Limits: a day is hidden at random, not at the moment a source really fails; in a crisis the neighbours move with the series, which flatters the regression; "
           "the fill is declared in the gold layer (`fill_method = peer_regression`) so a consumer can exclude it."]
    Path("docs/FILL.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))


if __name__ == "__main__":
    main()
