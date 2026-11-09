"""mdq backfill | daily | qc | report. `daily` = ingest the last 10 days, run the checks, write the sign-off and the report."""
import argparse
import sys

import pandas as pd

from . import catalog, gold, qc, report, store


def run_checks(con, S, asof):
    wide = qc.load_wide(con)
    f = qc.run_all(wide, S, asof)
    ov = gold.load_overrides()
    doc = gold.signoff(f, asof, ov, n_series=len(S))
    gold.write_signoff(doc)
    gold.build_gold(wide, S, f, asof, ov)
    con.execute("CREATE OR REPLACE TABLE gold AS SELECT * FROM g")
    con.execute("CREATE OR REPLACE TABLE qc_results AS SELECT * FROM f")
    report.build(doc, f, wide, S)
    return doc


def main(argv=None):
    ap = argparse.ArgumentParser(prog="mdq")
    ap.add_argument("cmd", choices=["backfill", "daily", "qc"])
    ap.add_argument("--start", default="2010-01-01")
    ap.add_argument("--asof", default=None)
    a = ap.parse_args(argv)
    S, con = catalog.load(), store.connect()
    asof = pd.Timestamp(a.asof or pd.Timestamp.now(tz="UTC").date())
    if a.cmd != "qc":
        start = a.start if a.cmd == "backfill" else asof - pd.Timedelta(days=10)
        print(store.ingest(con, S, start, asof))
    doc = run_checks(con, S, asof)
    print(f"{doc['date']}: {doc['status']} ({doc['errors']} errors, {doc['warnings']} warnings)")
    return 1 if doc["status"] == "BLOCKED" and a.cmd == "daily" else 0


if __name__ == "__main__":
    sys.exit(main())
