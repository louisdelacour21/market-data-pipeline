"""Run weekly against the live endpoints: a column rename or a changed URL fails here before it corrupts a daily run."""
import pandas as pd
import pytest

from mdq import catalog, connectors

S = catalog.load()
END = pd.Timestamp.now(tz="UTC").tz_localize(None).normalize()
START = END - pd.Timedelta(days=30)


@pytest.mark.contract
@pytest.mark.parametrize("sid", ["ECB_EURUSD", "ECB_YC_10Y", "ECB_SV_BETA0", "ECB_DFR"])
def test_ecb_endpoint_still_returns_values(sid):
    assert len(connectors.fetch_ecb(S[sid], START, END).df) > 0


@pytest.mark.contract
@pytest.mark.parametrize("sid", ["UST_3M", "UST_2Y", "UST_5Y", "UST_10Y", "UST_30Y"])
def test_treasury_columns_still_exist(sid):
    assert len(connectors.fetch_treasury(S[sid], START, END).df) > 0
