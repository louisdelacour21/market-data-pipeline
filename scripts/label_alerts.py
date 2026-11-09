"""Draw a stratified, seeded sample of the real WARN/ERROR alerts and print what a reviewer sees for each one.

    python scripts/label_alerts.py            # prints the sample with context; labels live in docs/labels.csv
"""
import sys

import pandas as pd

sys.path.insert(0, "src")
from mdq import catalog, qc, store

PER_CHECK, SEED = 12, 11


def sample(f):
    f = f[f.severity.isin(["WARN", "ERROR"])].copy()
    f["date"] = pd.to_datetime(f.date)
    parts = [g.sample(min(PER_CHECK, len(g)), random_state=SEED) for _, g in f.groupby("check")]
    return pd.concat(parts).sort_values(["check", "series", "date"]).reset_index(drop=True)


def context(r, wide, nb):
    v = wide[r.series].dropna()
    i = v.index.searchsorted(r.date)
    near = v.iloc[max(0, i - 2):i + 3]
    mv = ", ".join(f"{d:%m-%d}:{x:.4g}" for d, x in near.items())
    nbs = []
    for o in nb.get(r.series, [])[:3]:
        w = wide[o].dropna()
        if r.date in w.index and w.index.get_loc(r.date) > 0:
            j = w.index.get_loc(r.date)
            nbs.append(f"{o}:{100 * (w.iloc[j] / w.iloc[j - 1] - 1):+.1f}%")
    return mv, " ".join(nbs)


def main():
    wide, S = qc.load_wide(store.connect()), catalog.load()
    f = qc.run_all(wide, S, "2026-11-09")
    nb, s = catalog.neighbors(S), sample(f)
    s.insert(0, "id", range(1, len(s) + 1))
    s.to_csv("docs/sample-raw.csv", index=False)
    for r in s.itertuples():
        mv, nbs = context(r, wide, nb)
        print(f"{r.id:3d} {r.check:13s} {r.severity:5s} {r.series:18s} {r.date:%Y-%m-%d} | {r.detail[:90]} | {mv} | {nbs}")
    print(len(f[f.severity.isin(["WARN", "ERROR"])]), "alerts in total,", len(s), "sampled")


if __name__ == "__main__":
    main()
