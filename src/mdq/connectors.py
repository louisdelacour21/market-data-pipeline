"""One function per source: fetch(series, start, end) -> Fetch. The HTTP layer is injectable so tests run on recorded responses."""
import functools
import io
from dataclasses import dataclass

import httpx
import pandas as pd
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from .catalog import Series

ECB = "https://data-api.ecb.europa.eu/service/data/{code}?startPeriod={start}&endPeriod={end}&format=csvdata"
UST = ("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/{year}/all"
       "?type=daily_treasury_yield_curve&field_tdr_date_value={year}&page&_format=csv")
FRED = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={code}&cosd={start}&coed={end}"
ALFRED = "https://alfred.stlouisfed.org/graph/alfredgraph.csv?id={code}&vintage_date={vintage}&cosd={start}&coed={end}"


class SourceError(Exception):
    pass


@dataclass
class Fetch:
    url: str
    raw: bytes
    df: pd.DataFrame  # columns: date (Timestamp), value (float)


@retry(retry=retry_if_exception_type((httpx.TransportError, SourceError)), stop=stop_after_attempt(4), wait=wait_exponential(min=2, max=30), reraise=True)
def http_get(url: str) -> bytes:
    # FRED's edge stalls custom User-Agents from cloud IPs (GitHub runners time out); httpx's default passes
    ua = {} if "stlouisfed.org" in url else {"User-Agent": "mdq/0.1 (market data quality pipeline)"}
    r = httpx.get(url, timeout=60, follow_redirects=True, headers=ua)
    if r.status_code == 429 or r.status_code >= 500:
        raise SourceError(f"HTTP {r.status_code} for {url}")
    if r.status_code == 404:
        return b""  # the ECB answers 404 when a window holds no observation
    r.raise_for_status()
    return r.content


_cached_get = functools.lru_cache(maxsize=64)(http_get)  # the Treasury file holds every maturity: fetch each year once per run


def _frame(date, value) -> pd.DataFrame:
    df = pd.DataFrame({"date": pd.to_datetime(date), "value": pd.to_numeric(value, errors="coerce")}).dropna()
    return df.sort_values("date").reset_index(drop=True)


def fetch_ecb(s: Series, start, end, get=http_get) -> Fetch:
    url = ECB.format(code=s.code, start=pd.Timestamp(start).date(), end=pd.Timestamp(end).date())
    raw = get(url)
    if not raw.strip():
        return Fetch(url, raw, _frame([], []))
    t = pd.read_csv(io.BytesIO(raw), usecols=["TIME_PERIOD", "OBS_VALUE"])
    return Fetch(url, raw, _frame(t.TIME_PERIOD, t.OBS_VALUE))


def fetch_fred(s: Series, start, end, get=http_get) -> Fetch:
    """FRED's public CSV endpoint needs no key. A '.' marks a missing day and is dropped by the numeric coercion."""
    url = FRED.format(code=s.code, start=pd.Timestamp(start).date(), end=pd.Timestamp(end).date())
    raw = get(url)
    if not raw.strip():
        return Fetch(url, raw, _frame([], []))
    t = pd.read_csv(io.BytesIO(raw))
    if s.code not in t.columns:
        raise SourceError(f"column {s.code!r} missing in FRED file")
    return Fetch(url, raw, _frame(t["observation_date"], t[s.code]))


def fetch_vintage(code: str, vintage, start, end, get=http_get) -> pd.DataFrame:
    """The series as FRED's archive (ALFRED) knew it on `vintage`: the point-in-time view."""
    url = ALFRED.format(code=code, vintage=pd.Timestamp(vintage).date(), start=pd.Timestamp(start).date(), end=pd.Timestamp(end).date())
    raw = get(url)
    if not raw.strip():
        return _frame([], [])
    t = pd.read_csv(io.BytesIO(raw))
    return _frame(t["observation_date"], t.iloc[:, 1])


def fetch_treasury(s: Series, start, end, get=_cached_get) -> Fetch:
    """One CSV per year holds every maturity; the FRED-style '.' or an empty cell for a holiday is dropped."""
    frames, raws, urls = [], [], []
    for year in range(pd.Timestamp(start).year, pd.Timestamp(end).year + 1):
        url = UST.format(year=year)
        raw = get(url)
        if not raw.strip():
            continue
        t = pd.read_csv(io.BytesIO(raw))
        if s.code not in t.columns:
            raise SourceError(f"column {s.code!r} missing in Treasury file {year}")
        frames.append(_frame(pd.to_datetime(t["Date"], format="%m/%d/%Y"), t[s.code]))
        raws.append(raw)
        urls.append(url)
    df = pd.concat(frames, ignore_index=True) if frames else _frame([], [])
    return Fetch(";".join(urls), b"\n".join(raws), df[(df.date >= pd.Timestamp(start)) & (df.date <= pd.Timestamp(end))].reset_index(drop=True))


def yf_download(ticker: str, start, end) -> pd.DataFrame:
    import yfinance as yf
    return yf.download(ticker, start=str(start), end=str((pd.Timestamp(end) + pd.Timedelta(days=1)).date()), progress=False, auto_adjust=False, multi_level_index=False)


def fetch_yahoo(s: Series, start, end, download=yf_download) -> Fetch:
    d = download(s.code, pd.Timestamp(start).date(), pd.Timestamp(end).date())
    if d is None or d.empty:
        return Fetch(f"yahoo:{s.code}", b"", _frame([], []))
    raw = d.to_csv().encode()
    return Fetch(f"yahoo:{s.code}", raw, _frame(d.index, d["Close"]))


FETCHERS = {"ecb": fetch_ecb, "treasury": fetch_treasury, "yahoo": fetch_yahoo, "fred": fetch_fred}
