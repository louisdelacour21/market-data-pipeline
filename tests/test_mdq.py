import numpy as np
import pandas as pd
import pytest

from mdq import calendars, catalog, connectors, gold, qc, store

S = catalog.load()
RNG = np.random.default_rng(0)
EMPTY = pd.DataFrame(columns=["series", "date", "check", "severity", "detail"])


def walk(n=600, kind="price", start="2020-01-01"):
    idx = pd.bdate_range(start, periods=n)
    x = np.cumsum(RNG.normal(0, 0.05 if kind == "rate" else 0.005, n))
    return pd.Series(1.2 * np.exp(x) if kind == "price" else 1.0 + x, index=idx)


def like(sid, **kw):
    return S[sid].model_copy(update=kw)


def test_calendars_sifma_is_not_nyse():
    d = pd.Timestamp("2025-10-13")  # Columbus Day
    assert d in calendars.expected_days("XNYS", d, d)
    assert d not in calendars.expected_days("SIFMAUS", d, d)


def test_calendars_target_holidays():
    for d in ("2025-04-18", "2025-05-01", "2025-12-26"):  # Good Friday, Labour Day, 26 Dec
        assert pd.Timestamp(d) not in calendars.expected_days("TARGET", d, d)
    j = pd.Timestamp("2025-06-19")  # Juneteenth: a US-only holiday
    assert j in calendars.expected_days("TARGET", j, j)
    assert j not in calendars.expected_days("SIFMAUS", j, j)


def test_last_expected_applies_lag():
    assert calendars.last_expected("TARGET", "2025-11-10", 1) == pd.Timestamp("2025-11-07")


def test_clean_walk_has_no_jump_or_scale_errors():
    v, s = walk(), S["ECB_EURUSD"]
    assert qc.check_scale(v, s) == []
    assert [f for f in qc.check_jumps(v, s) if f["severity"] == "ERROR"] == []


def test_spike_and_round_trip_are_found():
    s = S["ECB_EURUSD"]
    bad = walk()
    bad.iloc[400] *= 1.15
    out = qc.check_jumps(bad, s)
    assert any(f["check"] == "jump" and f["severity"] == "ERROR" and f["date"] == bad.index[400].date() for f in out)
    assert any(f["check"] == "round_trip" for f in out)


def test_scale_break_x100():
    v = walk()
    v.iloc[300] *= 100
    assert qc.check_scale(v, S["ECB_EURUSD"])[0]["date"] == v.index[300].date()


def test_scale_check_ignores_rates():
    v = pd.Series([0.01, 0.5, 0.02], index=pd.bdate_range("2024-01-01", periods=3))
    assert qc.check_scale(v, S["UST_3M"]) == []


def test_frozen_run_is_flagged_but_policy_rate_is_exempt():
    v = walk()
    v.iloc[300:312] = v.iloc[300]
    assert any(f["check"] == "frozen" for f in qc.check_frozen(v, S["ECB_EURUSD"]))
    assert qc.check_frozen(v, S["ECB_DFR"]) == []


def test_frozen_k_grows_with_coarser_quoting():
    v = walk()
    assert qc.frozen_k(v, like("ECB_EURUSD", step=1e-3)) >= qc.frozen_k(v, like("ECB_EURUSD", step=1e-6))


def test_bounds():
    v = pd.Series([1.0, 3.0], index=pd.bdate_range("2024-01-01", periods=2))
    assert len(qc.check_bounds(v, S["ECB_EURUSD"])) == 1


def test_completeness_flags_value_on_closed_day():
    idx = pd.DatetimeIndex(["2025-04-16", "2025-04-17", "2025-04-18", "2025-04-22"])  # Good Friday present
    f = qc.check_completeness(pd.Series(1.1, index=idx), S["ECB_EURUSD"], "2025-04-22")
    assert [(x["check"], x["date"].day) for x in f] == [("unexpected", 18)]  # Easter Monday the 21st is closed too, so not missing


def test_freshness_flags_late_series():
    v = pd.Series(1.1, index=pd.bdate_range("2025-11-03", "2025-11-05"))
    assert qc.check_freshness(v, S["ECB_EURUSD"], "2025-11-10")[0]["severity"] == "ERROR"


def svensson_wide(shift_bp=0.0):
    idx = pd.bdate_range("2024-01-01", periods=5)
    p = {"BETA0": 3.0, "BETA1": -1.0, "BETA2": 2.0, "BETA3": -0.5, "TAU1": 2.0, "TAU2": 8.0}
    w = pd.DataFrame({f"ECB_SV_{k}": v for k, v in p.items()}, index=idx)
    for lab, tau in qc.MATURITY.items():
        w[f"ECB_YC_{lab}"] = qc.svensson(tau, *p.values())
    w.loc[idx[2], "ECB_YC_10Y"] += shift_bp / 100
    return w


def test_svensson_recompute_consistent_then_broken():
    assert qc.check_curve(svensson_wide(), S) == []
    assert [f["series"] for f in qc.check_curve(svensson_wide(0.5), S)] == ["ECB_YC_10Y"]


def test_cross_source():
    a = walk()
    b = a * 1.0
    b.iloc[10] *= 1.05
    assert len(qc.check_pair(a, b, S["YF_EURUSD"], "cross", "WARN")) == 1
    assert len(qc.check_pair(a, b, S["YF_EURUSD"], "mirror", "ERROR")) == 1  # 5 % is far above the mirror tolerance too


def fake_fetcher(values):
    def f(s, start, end):
        df = pd.DataFrame({"date": pd.to_datetime(list(values)), "value": list(values.values())})
        return connectors.Fetch("fake", str(values).encode(), df)
    return f


def test_ingest_is_idempotent_and_revisions_are_kept(tmp_path):
    con = store.connect(tmp_path / "t.duckdb")
    one = {"ECB_EURUSD": S["ECB_EURUSD"]}
    t0 = pd.Timestamp("2025-01-04")
    fe = {"ecb": fake_fetcher({"2025-01-02": 1.03, "2025-01-03": 1.04})}
    assert store.ingest(con, one, "2025-01-01", "2025-01-04", now=t0, fetchers=fe) == {"ECB_EURUSD": 2}
    assert store.ingest(con, one, "2025-01-01", "2025-01-04", now=t0 + pd.Timedelta(days=1), fetchers=fe) == {"ECB_EURUSD": 0}
    fe = {"ecb": fake_fetcher({"2025-01-02": 1.05, "2025-01-03": 1.04})}
    assert store.ingest(con, one, "2025-01-01", "2025-01-04", now=t0 + pd.Timedelta(days=2), fetchers=fe) == {"ECB_EURUSD": 1}
    assert con.execute("SELECT count(*) FROM revisions").fetchone()[0] == 1
    assert con.execute("SELECT value FROM silver_latest WHERE date='2025-01-02'").fetchone()[0] == 1.05


def test_source_failure_becomes_incident_not_exception(tmp_path):
    con = store.connect(tmp_path / "t.duckdb")

    def boom(s, a, b):
        raise connectors.SourceError("HTTP 429")

    out = store.ingest(con, {"ECB_EURUSD": S["ECB_EURUSD"]}, "2025-01-01", "2025-01-04", fetchers={"ecb": boom})
    assert "incident" in out["ECB_EURUSD"]
    assert con.execute("SELECT count(*) FROM incidents").fetchone()[0] == 1


def test_empty_ecb_file_gives_empty_frame():
    assert connectors.fetch_ecb(S["ECB_EURUSD"], "2025-01-01", "2025-01-02", get=lambda u: b"").df.empty


def test_treasury_parses_and_skips_blank_cells():
    csv = b"Date,3 Mo,2 Yr\n11/07/2025,4.0,3.5\n11/10/2025,,\n"
    f = connectors.fetch_treasury(S["UST_2Y"], "2025-11-01", "2025-11-30", get=lambda u: csv)
    assert list(f.df.value) == [3.5]


def test_treasury_missing_column_is_an_error():
    with pytest.raises(connectors.SourceError):
        connectors.fetch_treasury(S["UST_2Y"], "2025-11-01", "2025-11-30", get=lambda u: b"Date,3 Mo\n11/07/2025,4.0\n")


def mini_wide():
    idx = pd.DatetimeIndex(["2025-11-03", "2025-11-04", "2025-11-06", "2025-11-07"])  # the 5th is missing
    return pd.DataFrame({"ECB_EURUSD": [1.1, 1.1, 1.12, 1.12]}, index=idx)


def test_gold_fills_with_last_value_records_age_and_is_deterministic():
    s = {"ECB_EURUSD": S["ECB_EURUSD"]}
    w = mini_wide()
    f = qc.run_all(w, s, "2025-11-07")
    g = gold.build_gold(w, s, f, "2025-11-07")
    row = g[g.date == pd.Timestamp("2025-11-05").date()].iloc[0]
    assert (row.fill_method, row.age_days, row.qc_status) == ("last_value", 1, "FILLED")
    assert gold.build_gold(w, s, f, "2025-11-07").equals(g)


def test_no_fill_beyond_five_business_days():
    s = {"ECB_EURUSD": S["ECB_EURUSD"]}
    w = pd.DataFrame({"ECB_EURUSD": [1.1]}, index=pd.DatetimeIndex(["2025-11-03"]))
    g = gold.build_gold(w, s, EMPTY, "2025-11-17")
    assert (g.fill_method == "last_value").sum() == 5
    assert g.iloc[-1].qc_status == "ERROR"


def test_signoff_blocked_until_override():
    d = pd.Timestamp("2025-11-07").date()
    f = pd.DataFrame([{"series": "X", "date": d, "check": "jump", "severity": "ERROR", "detail": "z"}])
    assert gold.signoff(f, "2025-11-07")["status"] == "BLOCKED"
    assert gold.signoff(f, "2025-11-07", {("X", "2025-11-07", "jump")})["status"] == "VALID"
    old = f.assign(date=pd.Timestamp("2024-01-01").date())
    assert gold.signoff(old, "2025-11-07")["status"] == "VALID"  # outside the window: stays in the report


def test_signoff_reservations():
    d = pd.Timestamp("2025-11-07").date()
    f = pd.DataFrame([{"series": "X", "date": d, "check": "missing", "severity": "WARN", "detail": ""}])
    assert gold.signoff(f, "2025-11-07")["status"] == "WITH RESERVATIONS"
