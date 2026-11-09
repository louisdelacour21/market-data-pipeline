"""Two real episodes through the checks: EUR/CHF on 15 January 2015 (the floor removal) and March 2020 (the Covid sell-off).

Runs the full checks on the whole history, lists what fired around each date and replays the sign-off day by day (the 7-day window of `gold.signoff`).
The checks are causal except the neighbour confirmation (same day), so the replay is a fair picture of what a reviewer would have seen. Writes docs/CASES.md.

    python scripts/cases.py
"""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, "src")
from mdq import catalog, gold, qc, store

ASOF = "2026-11-09"
CASES = [("EUR/CHF, 15 January 2015", "2015-01-13", "2015-01-22", ["ECB_EURCHF"],
          "The Swiss National Bank dropped its 1.20 floor: EUR/CHF fell about 15 % in a day, a real move that no model of 'normal' volatility expects.",
          "The day's move (-14.4 %, robust z = -210, by far the largest score in the history) is INFO: USD/CHF (`FRED_DEXSZUS`, z = -37) shows the same event, so it is a market move and never blocks. "
          "It is still listed in the report's confirmed moves, which is where a reviewer would see it; the sign-off stays WITH RESERVATIONS because of unrelated warnings elsewhere in the catalog. "
          "The one WARN on the series is the `frozen` check on 14 January: the floor held EUR/CHF at 1.2010 for five days, a true feature of the regime that looks like a stale feed, so it is a false alarm."),
         ("March 2020", "2020-03-09", "2020-03-27", None,
          "The Covid sell-off: record one-day moves across equities, oil, rates and credit proxies, all genuine.",
          "Four ERRORs, all on genuine moves: WTI jumped (z = -15.3 on 20 March, +11.0 on 23 March, flagged as reversing the next day) and the 3-month Treasury bill fell on 9 March (z = -8.1). "
          "WTI has weak neighbours in the catalog, so nothing confirms it and those ERRORs keep the sign-off BLOCKED on 12 of the 15 business days. "
          "Of the 77 WARN/ERROR findings 57 are `peer_residual`: in a crisis the neighbours move together violently and the residual check is at its noisiest, consistent with the higher false-alarm rate on 2020-2026 in `docs/CALIBRATION.md`. "
          "The 102 INFO are the moves that the neighbours confirmed and that therefore did not block. Whether the BLOCKED days are right is a judgement: "
          "the numbers were true, but a sign-off that waits for a human to look at a record oil move is the intended behaviour, and the cost is the reviewer's time on every one of those days.")]


def table(f):
    rows = ["| Date | Series | Check | Severity | Detail |", "|---|---|---|---|---|"]
    rows += [f"| {r.date} | {r.series} | {r.check} | {r.severity} | {r.detail[:110]} |" for r in f.itertuples()]
    return rows


def main():
    wide, S = qc.load_wide(store.connect()), catalog.load()
    f = qc.run_all(wide, S, ASOF)
    f["d"] = pd.to_datetime(f.date)
    md = ["# Case studies", "",
          "Two real episodes, run through the same checks as the daily job. For each: what fired, what the sign-off said day by day (replayed with the 7-day window of `gold.signoff`), "
          "and what a reviewer would do. Findings come from one run on the whole history, so the replay uses today's data (as-of backfill), not what was published on the day.", ""]
    for title, a, b, only, what, note in CASES:
        g = f[(f.d >= a) & (f.d <= b)]
        if only:
            g = g[g.series.isin(only)]
        sev = g[g.severity.isin(["WARN", "ERROR"])]
        days = pd.bdate_range(a, b)
        sign = [(d, gold.signoff(f[f.d <= d], d, n_series=len(S))) for d in days]
        md += [f"## {title}", "", what, "",
               f"Findings in {a} to {b}{' on ' + ', '.join(only) if only else ''}: {len(sev)} WARN/ERROR ({int((sev.severity == 'ERROR').sum())} ERROR), "
               f"{int((g.severity == 'INFO').sum())} INFO (jumps confirmed by a neighbour).", ""]
        md += table(sev if only else sev.groupby("check").head(4).sort_values(["date", "series"]))
        md += ["", "Sign-off replay (business days):", "", "| Day | Status | Errors | Warnings | Confirmed moves (INFO) |", "|---|---|---|---|---|"]
        md += [f"| {d.date()} | {s['status']} | {s['errors']} | {s['warnings']} | {s['info']} |" for d, s in sign]
        md += ["", note, ""]
    md += ["Reading. A genuine tail event is exactly what a data-quality check must not confuse with a bad tick, and also exactly when a wrong number does most harm. "
           "The checks cannot know the news: they separate a move that neighbouring series confirm (INFO, never blocking) from one they do not (WARN, or ERROR if it is the latest value or reverses the next day). "
           "An unconfirmed big move on the latest day blocks the sign-off until a reviewer records an override (`overrides/overrides.yaml`, with a reason, a reviewer and an expiry), "
           "which is the intended behaviour: a human looks before a risk number is published. The table above is the evidence of how often that happened on these two episodes."]
    Path("docs/CASES.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))


if __name__ == "__main__":
    main()
