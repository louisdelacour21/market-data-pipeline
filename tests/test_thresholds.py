"""Each test pins one threshold of qc.PARAMS: it passes just below the limit and fails just above (scripts/mutation_check.py moves every threshold by x0.25 and x4)."""
import numpy as np
import pandas as pd

from mdq import catalog, qc

S = catalog.load()
PRICE = S["YF_EURUSD"].model_copy(update={"step": 1e-9})
RATE = S["UST_10Y"].model_copy(update={"step": 1e-9})
N, AT = 200, 100


def level_shift(kind, sigma, z, scale_floor=None, at=AT, n=N):
    """Gaussian moves of std `sigma` (robust scale ~sigma, or the floor if larger), one extra move worth z robust scales at `at`, persisting afterwards."""
    idx = pd.bdate_range("2020-01-01", periods=n)
    r = np.random.default_rng(7).normal(0, sigma, n)
    r[at] = z * max(sigma, scale_floor or 0)
    if kind == "price":
        return pd.Series(1.1 * np.exp(np.cumsum(r)), index=idx)
    return pd.Series(4.0 + np.cumsum(r) / 100, index=idx)  # rate: r in bp


def flags(v, s, check="jump", sev=None):
    return [f for f in qc.check_jumps(v, s) if f["check"] == check and (sev is None or f["severity"] == sev)]


def test_jump_warn_threshold():
    assert flags(level_shift("price", 0.01, 3.0), PRICE) == []
    assert len(flags(level_shift("price", 0.01, 8.0), PRICE, sev="WARN")) == 1


def test_jump_error_threshold_only_blocks_the_latest_or_reversed_value():
    last = level_shift("price", 0.01, 5.5, at=N - 1)
    assert flags(last, PRICE)[0]["severity"] == "WARN"  # z = 7.0 < 8 (the scale of this noise sample is 0.8 sigma)
    last = level_shift("price", 0.01, 12.0, at=N - 1)
    assert flags(last, PRICE)[0]["severity"] == "ERROR"
    assert flags(level_shift("price", 0.01, 12.0), PRICE)[0]["severity"] == "WARN"  # persisted, not the latest


def test_price_floor_of_the_jump_scale():
    # noise far below the 5 bp floor: the floor is the scale, so a 20 bp move is z = 4 and a 30 bp move z = 6
    assert flags(level_shift("price", 1e-6, 4.0, scale_floor=5e-4), PRICE) == []
    assert len(flags(level_shift("price", 1e-6, 6.0, scale_floor=5e-4), PRICE)) == 1


def test_rate_floor_of_the_jump_scale():
    assert flags(level_shift("rate", 1e-4, 4.0, scale_floor=1.0), RATE) == []  # 4 bp
    assert len(flags(level_shift("rate", 1e-4, 6.0, scale_floor=1.0), RATE)) == 1  # 6 bp


def test_scale_ratio_threshold():
    idx = pd.bdate_range("2024-01-01", periods=4)
    assert qc.check_scale(pd.Series([1.0, 1.0, 10.0, 10.0], index=idx), PRICE) == []
    assert len(qc.check_scale(pd.Series([1.0, 1.0, 30.0, 30.0], index=idx), PRICE)) == 1
    assert len(qc.check_scale(pd.Series([30.0, 30.0, 1.0, 1.0], index=idx), PRICE)) == 1


def test_frozen_k_is_pinned():
    # fixed +-1 % moves: robust sigma 1.4826 %, quoting step 1e-4 on a price near 1.1
    idx = pd.bdate_range("2020-01-01", periods=120)
    v = pd.Series(1.1 * np.exp(np.cumsum(np.where(np.arange(120) % 2 == 0, 0.01, -0.01))), index=idx)
    s = PRICE.model_copy(update={"step": 1e-2})
    p = 1e-2 / abs(float(v.iloc[-1])) / (1.4826 * 0.01 * np.sqrt(2 * np.pi))
    assert qc.frozen_k(v, s) == int(np.ceil(1 + np.log(1e-4) / np.log(p)))
    assert qc.frozen_k(v, s) == 8


def svensson_wide(shift_bp):
    idx = pd.bdate_range("2024-01-01", periods=5)
    p = {"BETA0": 3.0, "BETA1": -1.0, "BETA2": 2.0, "BETA3": -0.5, "TAU1": 2.0, "TAU2": 8.0}
    w = pd.DataFrame({f"ECB_SV_{k}": v for k, v in p.items()}, index=idx)
    for lab, tau in qc.MATURITY.items():
        w[f"ECB_YC_{lab}"] = qc.svensson(tau, *p.values())
    w.loc[idx[2], "ECB_YC_10Y"] += shift_bp / 100
    return w


def test_svensson_tolerance():
    assert qc.check_curve(svensson_wide(0.05), S) == []
    assert len(qc.check_curve(svensson_wide(0.2), S)) == 1


def test_mirror_tolerance_rate_and_price():
    a = pd.Series(4.0 + 0.001 * np.arange(30), index=pd.bdate_range("2024-01-01", periods=30))
    b = a.copy()
    b.iloc[10] += 0.003  # 0.3 bp
    assert qc.check_pair(a, b, RATE, "mirror", "ERROR") == []
    b.iloc[10] = a.iloc[10] + 0.008  # 0.8 bp
    assert len(qc.check_pair(a, b, RATE, "mirror", "ERROR")) == 1
    p = pd.Series(1.1, index=a.index)
    q = p.copy()
    q.iloc[10] *= 1 + 2e-4
    assert qc.check_pair(p, q, PRICE, "mirror", "ERROR") == []
    q.iloc[10] = p.iloc[10] * (1 + 1e-3)
    assert len(qc.check_pair(p, q, PRICE, "mirror", "ERROR")) == 1


def test_cross_tolerance_on_a_quiet_day():
    p = pd.Series(1.1, index=pd.bdate_range("2024-01-01", periods=30))
    q = p.copy()
    q.iloc[10] *= 1.006
    assert qc.check_pair(p, q, PRICE, "cross", "WARN") == []
    q.iloc[10] = p.iloc[10] * 1.02
    assert len(qc.check_pair(p, q, PRICE, "cross", "WARN")) == 1


def test_corroboration_threshold():
    d = pd.Timestamp("2024-03-05")
    f = [{"series": "A", "date": d, "check": "jump", "severity": "WARN", "detail": ""}]
    idx = pd.bdate_range("2024-03-01", periods=7)
    assert qc.corroborate(f, {"A": ["B"]}, {"B": pd.Series(3.0, index=idx)})[0]["severity"] == "WARN"
    assert qc.corroborate(f, {"A": ["B"]}, {"B": pd.Series(6.0, index=idx)})[0]["severity"] == "INFO"


def peers(corr_x, n=400, seed=5, block=False, lagged=0.0):
    """Synthetic peer_scores table: x follows the neighbours' composite p with correlation ~corr_x, beta = 1, residual z known."""
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2012-01-02", periods=n)
    p = pd.Series(rng.normal(0, 1, n), index=idx)
    x = corr_x * p + np.sqrt(1 - corr_x ** 2) * pd.Series(rng.normal(0, 1, n), index=idx) + lagged * p.shift().fillna(0)
    if block:
        x.iloc[300:310] = p.iloc[299:309].to_numpy()
    z = pd.Series(rng.normal(0, 0.3, n), index=idx)
    z.iloc[200], z.iloc[250] = 7.0, 4.0
    return pd.DataFrame({"x": x, "p": p, "beta": 1.0, "e": 0.0, "z": z})


def test_peer_residual_threshold_and_gate():
    got = [f for f in qc.peer_findings(PRICE, peers(0.8)) if f["check"] == "peer_residual"]
    assert [f["date"] for f in got] == [peers(0.8).index[200].date()]  # 7 passes peer_warn, 4 does not
    assert qc.peer_findings(PRICE, peers(0.3)) == []  # neighbours explain too little: the check refuses


def test_lag_shift_gates():
    lag = [f for f in qc.peer_findings(PRICE, peers(0.8, block=True)) if f["check"] == "lag_shift"]
    assert len(lag) == 2, lag  # the shifted block of 10 moves, seen at its last two windows
    structural = [f for f in qc.peer_findings(PRICE, peers(0.6, block=True, lagged=0.6)) if f["check"] == "lag_shift"]
    assert structural == []  # a standing one-day lead/lag between the two series disables the test
