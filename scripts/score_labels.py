"""Score the hand-labelled alert sample: precision per check with a Wilson interval, before and after the noise fixes.

The sample was drawn and labelled on the first version of the checks, stratified by check (12 per check). Every alert the fixed checks still
raise is also in the first version's set, so the labelled alerts that survive are a stratified random sample of the fixed checks' alerts.
Overall figures re-weight each check by its share of all alerts. Labels are in docs/labels.csv (rubric in the output). Writes docs/LABELS.md.

    python scripts/score_labels.py [findings_before.pkl]     # the pickle holds the first version's findings, to count them
"""
import math
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, "src")
from mdq import catalog, qc, store

ASOF = "2026-11-09"
USEFUL = {"D", "M", "C"}  # a reviewer who opens the alert learns something real: a data defect, a genuine market event, an operational cause
BEFORE_COUNTS = {"cross_source": 79, "frozen": 67, "jump": 645, "lag_shift": 54, "missing": 410, "peer_residual": 299, "round_trip": 54,
                 "scale_break": 2, "stale": 15, "svensson": 6, "unexpected": 234}  # WARN+ERROR per check on the first version, as of 2026-11-09


def wilson(k, n, z=1.96):
    if n == 0:
        return 0.0, 1.0
    p, d = k / n, 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return c - h, c + h


def main(out="docs/LABELS.md"):
    lab = pd.read_csv("docs/labels.csv")
    f = qc.run_all(qc.load_wide(store.connect()), catalog.load(), ASOF)
    f = f[f.severity.isin(["WARN", "ERROR"])]
    pop = f.groupby("check").size()
    alive = set(zip(f.series, f.date.astype(str), f.check, strict=True))
    lab["kept"] = [(r.series, r.date, r.check) in alive for r in lab.itertuples()]
    tb, ta = sum(BEFORE_COUNTS.values()), int(pop.sum())
    rows, est = [], {k: 0.0 for k in ("b_w", "b_u", "a_w", "a_u", "b_d")}
    for chk, g in lab.groupby("check"):
        k = g[g.kept]
        n0, n1, wb, wa = len(g), len(k), BEFORE_COUNTS[chk] / tb, pop.get(chk, 0) / ta
        c0, c1 = g.label.value_counts(), k.label.value_counts()
        u0, u1 = sum(c0.get(x, 0) for x in USEFUL), sum(c1.get(x, 0) for x in USEFUL)
        est["b_w"] += wb * u0 / n0
        est["b_u"] += wb * (u0 + c0.get("U", 0)) / n0
        est["b_d"] += wb * c0.get("D", 0) / n0
        if n1:
            est["a_w"] += wa * u1 / n1
            est["a_u"] += wa * (u1 + c1.get("U", 0)) / n1
        lo, hi = wilson(u1, n1)
        rows.append(f"| {chk} | {BEFORE_COUNTS[chk]} | {pop.get(chk, 0)} | {n0} | {u0 / n0:.0%} | {n1} | {c1.get('D', 0)} | {c1.get('M', 0)} | {c1.get('C', 0)} | "
                    f"{c1.get('N', 0)} | {c1.get('U', 0)} | **{u1 / n1 if n1 else 0:.0%}** | {lo:.0%} - {hi:.0%} |")
    md = ["# Hand-labelled alert sample", "",
          f"{len(lab)} real WARN/ERROR alerts, drawn at random (seed 11) with 12 per check from the {tb} that the first version of the checks raised on the full history "
          f"(2010 to {ASOF}). Each one was looked at with the five surrounding values and the move of its neighbours, then given one label:", "",
          "| Label | Meaning |", "|---|---|",
          "| D | data defect: the value is wrong, late, missing or stale in the source |",
          "| M | genuine market event: the value is right, the alert is a true move worth a look |",
          "| C | operational cause on our side: calendar, holiday mismatch, publication lag, as-of artefact |",
          "| N | noise: the alert has no reason to exist (two correct values that differ by construction, a quoting artefact) |",
          "| U | unresolved: could not decide from the data at hand |", "",
          "An alert is **useful** when it is D, M or C: a reviewer who opens it learns something real. Precision is useful / sampled.", "",
          "The labelling showed three noisy checks (cross source, frozen, lag shift) and a sign-off that blocked on real market episodes. Fixes made after the labelling "
          "(see the README): the cross-source allowance grows with the day's move, the frozen test is stricter (p 1e-3 to 1e-4), a big jump blocks only when it is the latest value "
          "or reversed the next day, and a jump is confirmed as a market move by a neighbour on the same or an adjacent day. The columns after the fixes use the labelled "
          "alerts that the fixed checks still raise.", "",
          "| Check | Alerts before | Alerts after | Sampled | Precision before | Sampled kept | D | M | C | N | U | Precision after | 95 % interval |", "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    md += rows
    md += ["", f"**Population-weighted** (each check weighted by its share of all alerts): before the fixes {est['b_w']:.0%} useful counting every U as noise "
           f"({est['b_u']:.0%} counting every U as useful), {tb} alerts; after the fixes {est['a_w']:.0%} ({est['a_u']:.0%}), {ta} alerts. "
           f"Genuine data defects were {est['b_d']:.0%} of the first version's alerts: on the real sources the checks mostly find real market moves and calendar effects, "
           "and the injected-anomaly bench (`docs/BENCH.md`) is what measures defect detection.", "",
          "The false-alarm rate is `1 - precision`. The reasons for every label are in `docs/labels.csv` (column `why`).", "",
          "Limits. The labels are by the same author as the checks (self-review, not independent). They come from the data plus my memory of market events, "
          "not from the sources' own corrections; events in 2026 cannot be verified. With 12 per check each interval is wide and the population-weighted "
          "figure inherits that width. The fixes were chosen after seeing these labels, so the 'after' precision is not out-of-sample; the checks that were not changed "
          "(lag shift, missing, unexpected) keep their before value. The `stale` alerts depend on the as-of date."]
    Path(out).write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))


if __name__ == "__main__":
    main()
