import sys
import time

sys.path.insert(0, "src")
from mdq import catalog, qc, store

con = store.connect(); S = catalog.load(); w = qc.load_wide(con)
t = time.time(); r = qc.run_all(w, S, "2026-11-09"); print(round(time.time() - t, 1), "s")
print(r.groupby(["check", "severity"]).size())
print(r[r.severity == "ERROR"].groupby("series").size().sort_values(ascending=False).head(15))
print(r[r.check.isin(["svensson", "stale", "scale_break", "bounds"])].head(12).to_string())
