"""mdq backfill | daily | qc | export | restore | check-overrides. `daily` = ingest the last 10 days, run the checks, write the sign-off and the report."""
import argparse
import os
import sys
import urllib.request

import pandas as pd

from . import catalog, gold, qc, report, store


def run_checks(con, S, asof):
    wide = qc.load_wide(con)
    f = qc.run_all(wide, S, asof)
    ov = gold.load_overrides(asof=asof)
    doc = gold.signoff(f, asof, ov, n_series=len(S))
    gold.write_signoff(doc)
    g = gold.build_gold(wide, S, f, asof, ov)
    con.execute("CREATE OR REPLACE TABLE gold AS SELECT * FROM g")
    con.execute("CREATE OR REPLACE TABLE qc_results AS SELECT * FROM f")
    report.build(doc, f, wide, S, g=g, con=con)
    return doc


def notify(doc):
    """Free push alert (ntfy.sh, no account) when the day is BLOCKED. Off unless MDQ_NTFY_TOPIC is set; a failed alert never fails the run."""
    topic = os.environ.get("MDQ_NTFY_TOPIC")
    if not topic or doc["status"] != "BLOCKED":
        return
    first = "; ".join(f"{b['series']} {b['check']}" for b in doc["blocking"][:3])
    req = urllib.request.Request(f"https://ntfy.sh/{topic}", data=f"{doc['errors']} blocking finding(s): {first}".encode(),
                                 headers={"Title": f"mdq {doc['date']}: BLOCKED", "Priority": "high"})
    try:
        urllib.request.urlopen(req, timeout=10).close()
    except OSError as e:
        print(f"ntfy alert failed: {e}")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="mdq")
    ap.add_argument("cmd", choices=["backfill", "daily", "qc", "export", "restore", "check-overrides"])
    ap.add_argument("--start", default="2010-01-01")
    ap.add_argument("--asof", default=None)
    ap.add_argument("--file", default="data-export/obs.parquet")
    a = ap.parse_args(argv)
    S = catalog.load()
    if a.cmd == "check-overrides":
        bad = gold.validate_overrides(series=S)
        print("\n".join(bad) or "overrides.yaml: valid")
        return 1 if bad else 0
    con = store.connect()
    if a.cmd == "export":
        print(f"{store.export_obs(con, S, a.file)} rows -> {a.file}")
        return 0
    if a.cmd == "restore":
        print(f"{store.restore_obs(con, a.file)} rows restored from {a.file}")
        return 0
    asof = pd.Timestamp(a.asof or pd.Timestamp.now(tz="UTC").date())
    if a.cmd != "qc":
        start = a.start if a.cmd == "backfill" else asof - pd.Timedelta(days=10)
        print(store.ingest(con, S, start, asof))
    doc = run_checks(con, S, asof)
    print(f"{doc['date']}: {doc['status']} ({doc['errors']} errors, {doc['warnings']} warnings, {doc['info']} confirmed market moves)")
    notify(doc)
    return 1 if doc["status"] == "BLOCKED" and a.cmd == "daily" else 0


if __name__ == "__main__":
    sys.exit(main())
