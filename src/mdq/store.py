"""DuckDB store. bronze: immutable raw files + a snapshot register. silver: append-only observations with the date they became known.

A value is re-inserted only when it changes, so ingesting the same snapshot twice adds nothing (idempotent) and a later row for the same
(series, date) is a revision, kept next to the original.
"""
import hashlib
from pathlib import Path

import duckdb
import pandas as pd

from .catalog import Series
from .connectors import FETCHERS, Fetch

ROOT = Path(__file__).resolve().parents[2]
DB = ROOT / "data" / "mdq.duckdb"

SCHEMA = """
CREATE TABLE IF NOT EXISTS snapshots (series VARCHAR, fetched_at TIMESTAMP, url VARCHAR, sha256 VARCHAR, n_rows INTEGER, path VARCHAR);
CREATE TABLE IF NOT EXISTS obs (series VARCHAR, date DATE, value DOUBLE, fetched_at TIMESTAMP);
CREATE TABLE IF NOT EXISTS incidents (series VARCHAR, logged_at TIMESTAMP, message VARCHAR);
CREATE OR REPLACE VIEW silver_latest AS
  SELECT series, date, arg_max(value, fetched_at) AS value, max(fetched_at) AS known_at FROM obs GROUP BY series, date;
CREATE OR REPLACE VIEW revisions AS
  SELECT series, date, value, fetched_at,
         lag(value) OVER (PARTITION BY series, date ORDER BY fetched_at) AS previous
  FROM obs QUALIFY previous IS NOT NULL;
"""


def connect(path=DB) -> duckdb.DuckDBPyConnection:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(path))
    con.execute(SCHEMA)
    return con


def write_bronze(con, s: Series, f: Fetch, now: pd.Timestamp, root: Path = ROOT / "data" / "bronze") -> Path:
    p = root / s.id / f"{now:%Y%m%dT%H%M%S}.csv"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(f.raw)
    con.execute("INSERT INTO snapshots VALUES (?,?,?,?,?,?)", [s.id, now.to_pydatetime(), f.url, hashlib.sha256(f.raw).hexdigest(), len(f.df), str(p)])
    return p


def upsert(con, series: str, df: pd.DataFrame, now: pd.Timestamp) -> int:
    """Insert new points and changed points; return how many rows were added."""
    if df.empty:
        return 0
    cur = con.execute("SELECT date, value FROM silver_latest WHERE series=?", [series]).df()
    m = df.merge(cur, on="date", how="left", suffixes=("", "_old"))
    changed = m[m.value_old.isna() | ((m.value - m.value_old).abs() > 1e-12)]
    if changed.empty:
        return 0
    rows = pd.DataFrame({"series": series, "date": changed.date.dt.date, "value": changed.value, "fetched_at": now})
    con.register("new_rows", rows)
    con.execute("INSERT INTO obs SELECT * FROM new_rows")
    con.unregister("new_rows")
    return len(rows)


def export_obs(con, series: dict, path) -> int:
    """Full observation history (revisions included) of the series whose licence allows redistribution, as one Parquet file.
    Yahoo data is personal-use only and stays out; it is cheap to re-fetch."""
    ids = [sid for sid, s in series.items() if s.source != "yahoo"]
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    con.execute("COPY (SELECT * FROM obs WHERE series IN (SELECT unnest(?)) ORDER BY series, date, fetched_at) TO ? (FORMAT PARQUET)", [ids, str(path)])
    return con.execute("SELECT count(*) FROM read_parquet(?)", [str(path)]).fetchone()[0]


def restore_obs(con, path) -> int:
    """Load an export into an empty store; rows already present are not duplicated."""
    n = con.execute("SELECT count(*) FROM obs").fetchone()[0]
    con.execute("INSERT INTO obs SELECT * FROM read_parquet(?) p WHERE NOT EXISTS (SELECT 1 FROM obs o WHERE o.series=p.series AND o.date=p.date AND o.fetched_at=p.fetched_at)", [str(path)])
    return con.execute("SELECT count(*) FROM obs").fetchone()[0] - n


def ingest(con, series: dict, start, end, now=None, only=None, fetchers=FETCHERS, cache=None) -> dict:
    """Fetch every series. A source failure becomes an incident row, never an exception: the quality report must still be produced."""
    now = pd.Timestamp(now) if now is not None else pd.Timestamp.now(tz="UTC").tz_localize(None).floor("s")
    out = {}
    for sid, s in series.items():
        if only and sid not in only:
            continue
        try:
            f = fetchers[s.source](s, start, end)
            write_bronze(con, s, f, now)
            out[sid] = upsert(con, sid, f.df, now)
        except Exception as e:  # noqa: BLE001 - recorded as an incident
            con.execute("INSERT INTO incidents VALUES (?,?,?)", [sid, now.to_pydatetime(), f"{type(e).__name__}: {str(e)[:200]}"])
            out[sid] = f"incident: {type(e).__name__}"
    return out
