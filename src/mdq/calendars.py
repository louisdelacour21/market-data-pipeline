"""Expected observation dates per calendar. SIFMA is not NYSE: on Columbus Day the exchange is open and the Treasury publishes nothing."""
import functools

import holidays
import pandas as pd
import pandas_market_calendars as mcal


@functools.cache
def _days(cal: str, start: str, end: str) -> tuple:
    s, e = pd.Timestamp(start), pd.Timestamp(end)
    if cal == "TARGET":
        hol = set(holidays.financial_holidays("ECB", years=range(s.year, e.year + 1)))
        return tuple(x for x in pd.bdate_range(s, e) if x.date() not in hol)
    if cal == "USFED":  # Fed H.10 and EIA publish on weekdays that are not U.S. federal holidays
        hol = set(holidays.US(years=range(s.year, e.year + 1)))
        return tuple(x for x in pd.bdate_range(s, e) if x.date() not in hol)
    if cal == "WEEKDAY":
        return tuple(pd.bdate_range(s, e))
    if cal == "ALLDAYS":
        return tuple(pd.date_range(s, e))
    return tuple(pd.DatetimeIndex(mcal.get_calendar(cal).valid_days(s, e)).tz_localize(None))


def expected_days(cal: str, start, end) -> pd.DatetimeIndex:
    return pd.DatetimeIndex(_days(cal, str(pd.Timestamp(start).date()), str(pd.Timestamp(end).date())))


def last_expected(cal: str, asof, lag: int = 0):
    """Last date that should be available on `asof`, given a publication delay of `lag` business days."""
    asof = pd.Timestamp(asof)
    days = expected_days(cal, asof - pd.Timedelta(days=20), asof)
    return days[-1 - lag] if len(days) > lag else days[0]
