"""What an undetected anomaly does to a risk number: 99 % historical VaR and ES of an equal-weight portfolio, with and without one anomaly in the window.

Real daily prices (EUR/USD, EUR/JPY, S&P 500, Euro Stoxx 50, bitcoin), a 500-day window ending at a random date since 2014, one anomaly injected into one
random series at a random day of the window. VaR and ES come from `riskhub_engine` (the Risk Hub library, `pip install riskhub-engine`). The table gives the
relative change of VaR and ES when the anomaly stays in. Detection rates are in docs/BENCH.md. Writes docs/VAR_IMPACT.md.

    python scripts/var_impact.py
"""
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from riskhub_engine import market

sys.path.insert(0, "src")
from mdq import qc, store

SERIES = ["ECB_EURUSD", "ECB_EURJPY", "YF_SPX", "YF_SX5E", "YF_BTC"]
WINDOW, N, CONF, SEED, BOOT = 500, 400, 0.99, 3, 2000
KINDS = ["spike 5 sigma", "spike 8 sigma", "spike 20 sigma", "x100", "frozen10", "shift1d"]


def risk(px):
    r = np.log(px).diff().dropna().to_numpy()
    h = market.historical(r.mean(axis=1), CONF)
    return float(h["var"]), float(h["es"])


def corrupt(px, kind, j, i, sig, sign):
    """Column j of the price window `px`, anomaly at row i; sig is the daily log-return sigma of that column."""
    px = px.copy()
    if kind.startswith("spike"):
        px.iloc[i, j] *= math.exp(sign * float(kind.split()[1]) * sig)
    elif kind == "x100":
        px.iloc[i, j] *= 100
    elif kind == "frozen10":
        px.iloc[i:i + 10, j] = px.iloc[i, j]
    elif kind == "shift1d":
        px.iloc[i:i + 10, j] = px.iloc[i - 1:i + 9, j].to_numpy()
    return px


def boot(x, rng):
    m = [np.median(x[rng.integers(0, len(x), len(x))]) for _ in range(BOOT)]
    return np.percentile(m, [2.5, 97.5])


def main():
    wide = qc.load_wide(store.connect())[SERIES].dropna()
    wide = wide[wide.index >= "2010-01-01"]
    rng = np.random.default_rng(SEED)
    ends = np.arange(WINDOW + 260, len(wide))
    ends = ends[wide.index[ends] >= pd.Timestamp("2014-01-01")]
    rows = []
    for kind in KINDS:
        dv, de = [], []
        for e in rng.choice(ends, N):
            px = wide.iloc[e - WINDOW:e].copy()
            v0, e0 = risk(px)
            j, i = int(rng.integers(0, len(SERIES))), int(rng.integers(20, WINDOW - 20))
            sig = float(np.log(px.iloc[:, j]).diff().std())
            v1, e1 = risk(corrupt(px, kind, j, i, sig, int(rng.choice([-1, 1]))))
            dv.append(v1 / v0 - 1)
            de.append(e1 / e0 - 1)
        dv, de = np.array(dv), np.array(de)
        lo, hi = boot(dv, rng)
        rows.append(f"| {kind} | {np.median(dv):+.1%} | {lo:+.1%} to {hi:+.1%} | {np.percentile(np.abs(dv), 90):.1%} | {np.median(de):+.1%} | {np.percentile(np.abs(de), 90):.1%} |")
    md = ["# VaR impact of an undetected anomaly", "",
          f"Equal-weight portfolio of {', '.join(SERIES)} (real daily prices). {N} random {WINDOW}-day windows since 2014 per anomaly type; one anomaly of that type goes into one random series at a random day; "
          f"{CONF:.0%} historical VaR and ES are computed with `riskhub_engine` before and after. Shown: relative change of VaR when the anomaly stays in (median, bootstrap 95 % interval of the median, "
          "90th percentile of the absolute change) and the same for ES.", "",
          "| Anomaly | VaR median change | 95 % interval | VaR 90th pct of abs change | ES median change | ES 90th pct of abs change |", "|---|---|---|---|---|---|"] + rows
    md += ["", "How to read it: detection rates by anomaly type are in `docs/BENCH.md`; an anomaly that the checks catch is flagged, blocked or replaced by the gold fill and never reaches the VaR. "
           "The expected distortion of a given type is its change here times (1 - detection rate).", "",
           "Limits: a 500-observation window and a 99 % level put the VaR at the 5th worst loss, so one extra large return moves ES more than VaR and a small anomaly moves neither; "
           "the portfolio is equal-weight, so a single-series error is diluted by five; the anomalies are synthetic (see the bench limits); a 1/x inversion and a missing day are not shown because they do not "
           "produce a large return in a price series."]
    Path("docs/VAR_IMPACT.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))


if __name__ == "__main__":
    main()
