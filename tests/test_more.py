"""Overrides, INFO handling, durable export, and property tests (hypothesis)."""
import numpy as np
import pandas as pd
from hypothesis import given, settings
from hypothesis import strategies as st

from mdq import catalog, gold, qc, store

S = catalog.load()
ONE = {"ECB_EURUSD": S["ECB_EURUSD"]}


def finding(sev="ERROR", check="jump", day="2025-11-07"):
    return pd.DataFrame([{"series": "X", "date": pd.Timestamp(day).date(), "check": check, "severity": sev, "detail": ""}])


def write_overrides(tmp_path, body):
    p = tmp_path / "o.yaml"
    p.write_text(body, encoding="utf-8")
    return p


GOOD = """overrides:
  - {series: ECB_EURUSD, date: 2025-11-07, check: jump, reason: "Checked against the ECB release, genuine move.", reviewer: bob, expires: 2025-12-01}
"""


def test_override_file_validation(tmp_path):
    assert gold.validate_overrides(write_overrides(tmp_path, GOOD), S) == []
    assert gold.validate_overrides(write_overrides(tmp_path, "overrides: []"), S) == []
    no_reviewer = GOOD.replace("reviewer: bob, ", "")
    assert "missing reviewer" in gold.validate_overrides(write_overrides(tmp_path, no_reviewer), S)[0]
    too_long = GOOD.replace("2025-12-01", "2026-06-01")
    assert "within 90 days" in gold.validate_overrides(write_overrides(tmp_path, too_long), S)[0]
    short = GOOD.replace("Checked against the ECB release, genuine move.", "ok")
    assert "too short" in gold.validate_overrides(write_overrides(tmp_path, short), S)[0]
    assert "unknown series" in gold.validate_overrides(write_overrides(tmp_path, GOOD.replace("ECB_EURUSD", "NOPE")), S)[0]
    assert "unknown check" in gold.validate_overrides(write_overrides(tmp_path, GOOD.replace("check: jump", "check: nope")), S)[0]


def test_expired_override_no_longer_applies(tmp_path):
    p = write_overrides(tmp_path, GOOD)
    assert gold.load_overrides(p, asof="2025-11-10") == {("ECB_EURUSD", "2025-11-07", "jump")}
    assert gold.load_overrides(p, asof="2025-12-02") == set()


def test_info_never_blocks_nor_colours_gold():
    f = finding("INFO", "jump")
    doc = gold.signoff(f, "2025-11-07", n_series=1)
    assert (doc["status"], doc["info"], doc["errors"], doc["warnings"]) == ("VALID", 1, 0, 0)
    w = pd.DataFrame({"ECB_EURUSD": [1.1, 1.1]}, index=pd.DatetimeIndex(["2025-11-06", "2025-11-07"]))
    g = gold.build_gold(w, ONE, f.assign(series="ECB_EURUSD"), "2025-11-07")
    assert set(g.qc_status) == {"OK"}


def test_export_restore_roundtrip_keeps_revisions_and_leaves_yahoo_out(tmp_path):
    con = store.connect(tmp_path / "a.duckdb")
    t = pd.Timestamp("2025-01-04")
    rows = [("ECB_EURUSD", "2025-01-02", 1.03, t), ("ECB_EURUSD", "2025-01-02", 1.05, t + pd.Timedelta(days=1)), ("YF_SPX", "2025-01-02", 5000.0, t)]
    con.executemany("INSERT INTO obs VALUES (?,?,?,?)", [(a, b, c, d.to_pydatetime()) for a, b, c, d in rows])
    path = tmp_path / "x" / "obs.parquet"
    assert store.export_obs(con, S, path) == 2
    con2 = store.connect(tmp_path / "b.duckdb")
    assert store.restore_obs(con2, path) == 2
    assert store.restore_obs(con2, path) == 0  # idempotent
    assert con2.execute("SELECT count(*) FROM revisions").fetchone()[0] == 1
    assert con2.execute("SELECT count(*) FROM obs WHERE series='YF_SPX'").fetchone()[0] == 0


def test_peer_fill_only_when_neighbours_explain_the_series():
    rng = np.random.default_rng(1)
    idx = pd.bdate_range("2012-01-02", periods=900)
    x = np.cumsum(rng.normal(0, 0.005, len(idx)))
    s = {k: S[k] for k in ("ECB_EURUSD", "YF_EURUSD")}
    w = pd.DataFrame({"ECB_EURUSD": 1.2 * np.exp(x), "YF_EURUSD": 1.2 * np.exp(x + rng.normal(0, 0.0005, len(idx)))}, index=idx)
    hole = idx[700]
    w.loc[hole, "ECB_EURUSD"] = np.nan
    g = gold.build_gold(w, s, qc.run_all(w, s, idx[-1]), idx[-1])
    row = g[(g.series == "ECB_EURUSD") & (g.date == hole.date())].iloc[0]
    assert row.fill_method == "peer_regression"
    assert abs(row.value - 1.2 * np.exp(x[700])) < abs(w["ECB_EURUSD"].iloc[699] - 1.2 * np.exp(x[700])) + 1e-3
    w["YF_EURUSD"] = 1.2 * np.exp(np.cumsum(rng.normal(0, 0.005, len(idx))))  # unrelated neighbour: the gate refuses
    g = gold.build_gold(w, s, qc.run_all(w, s, idx[-1]), idx[-1])
    assert g[(g.series == "ECB_EURUSD") & (g.date == hole.date())].iloc[0].fill_method == "last_value"


@settings(max_examples=40, deadline=None)
@given(st.lists(st.booleans(), min_size=8, max_size=60), st.integers(0, 2**31 - 1))
def test_property_gold_never_invents_beyond_five_days_and_keeps_observed_values(mask, seed):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2025-01-06", periods=len(mask))
    v = pd.Series(1.0 + rng.normal(0, 0.01, len(idx)), index=idx)[np.array(mask)]
    if v.empty:
        return
    g = gold.build_gold(v.to_frame("ECB_EURUSD"), ONE, pd.DataFrame(columns=["series", "date", "check", "severity", "detail"]), idx[-1])
    assert (g.age_days.dropna() >= 0).all()
    carried = (g.fill_method == "last_value").astype(int)
    assert carried.groupby((carried == 0).cumsum()).sum().max() <= gold.MAX_AGE  # longest unbroken carried-forward run
    obs = g[g.fill_method == "observed"]
    assert np.allclose(obs.value.values, v[v.index.isin(pd.to_datetime(obs.date))].values)
    run = (g.fill_method == "missing").astype(int)
    assert (g[run == 1].qc_status == "ERROR").all()


@settings(max_examples=25, deadline=None)
@given(st.integers(0, 2**31 - 1), st.integers(-6, 6))
def test_property_jump_findings_are_invariant_to_price_scale(seed, k):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2020-01-01", periods=400)
    v = pd.Series(1.2 * np.exp(np.cumsum(rng.normal(0, 0.005, len(idx)))), index=idx)
    v.iloc[300] *= 1.1
    s = S["ECB_EURUSD"]
    a = {(f["check"], f["date"]) for f in qc.check_jumps(v, s)}
    b = {(f["check"], f["date"]) for f in qc.check_jumps(v * 2.0**k, s)}
    assert a == b and a


def prices(n=600, seed=1):
    idx = pd.bdate_range("2020-01-01", periods=n)
    return pd.Series(1.2 * np.exp(np.cumsum(np.random.default_rng(seed).normal(0, 0.005, n))), index=idx)


def test_big_jump_blocks_only_when_latest_or_reversed():
    s = S["ECB_EURUSD"]
    step = prices()
    step.iloc[400:] *= 1.15  # a level shift that persists
    sev = {f["date"]: f["severity"] for f in qc.check_jumps(step, s) if f["check"] == "jump"}
    assert sev[step.index[400].date()] == "WARN"
    last = prices()
    last.iloc[-1] *= 1.15  # the latest value: nothing yet says it is a real move
    assert any(f["severity"] == "ERROR" and f["date"] == last.index[-1].date() for f in qc.check_jumps(last, s))


def test_frozen_check_survives_a_negative_price():
    v = prices() - 1.5  # WTI printed -37 in April 2020; the quoting step is relative to |price|
    assert qc.frozen_k(v, S["FRED_DCOILWTICO"]) is None or qc.frozen_k(v, S["FRED_DCOILWTICO"]) >= 1
    assert isinstance(qc.check_frozen(v, S["FRED_DCOILWTICO"]), list)


def test_cross_source_tolerance_grows_with_the_days_move():
    a = prices()
    b = a * 1.0
    b.iloc[100] *= 1.02  # 2 % gap on a quiet day: above the 1.2 % tolerance
    a.iloc[200:] *= 1.03  # both sources move 3 % on day 200 ...
    b.iloc[200:] *= 1.03
    b.iloc[200] *= 1.02  # ... and differ by 2 % that day only
    days = {f["date"] for f in qc.check_pair(a, b, S["YF_EURUSD"], "cross", "WARN")}
    assert a.index[100].date() in days and a.index[200].date() not in days
