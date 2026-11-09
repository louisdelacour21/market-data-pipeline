# Market data pipeline with quality control

A small, honest pipeline that pulls public market data (ECB, U.S. Treasury, Yahoo Finance), keeps every raw file, checks the data
with eight families of tests, and signs off each day as `VALID`, `WITH RESERVATIONS` or `BLOCKED`.
Everything runs on free tiers: DuckDB on a laptop, GitHub Actions and GitHub Pages.

```
catalog/series.yaml  ->  connectors  ->  bronze (raw files + register)  ->  silver (append-only observations)
                                                                              |
                                      sign-off JSON  <-  gold (value, fill_method, source_date, age_days, qc_status)  <-  QC
```

## Layers

| Layer | What it holds | Property |
|---|---|---|
| bronze | each raw response as a file, plus `snapshots(series, fetched_at, url, sha256, n_rows)` | immutable, replayable |
| silver | `obs(series, date, value, fetched_at)`; a value is re-inserted only if it changes | idempotent; a changed value is a **revision**, kept next to the original (`revisions` view) |
| gold | one row per series and expected day: `value`, `fill_method`, `source_date`, `age_days`, `qc_status` | rebuilt from silver, deterministic |

`qc_status` is `OK`, `WARN`, `ERROR`, `FILLED` or `OVERRIDDEN`.

## Catalog

`catalog/series.yaml` is the single source of truth: 30 series (ECB FX, policy rate, spot curve and Svensson parameters; Treasury par yields;
Yahoo indices, FX and crypto). Each has a code, a kind (rate, price, param), unit, calendar, publication lag, quoting step, bounds and licence.

| Source | Licence | In the public report |
|---|---|---|
| ECB Data Portal | free, cite ECB | yes |
| U.S. Treasury | public domain | yes |
| Yahoo Finance | personal use only | **no**: used for checks, never redistributed |

## The eight checks (`src/mdq/qc.py`)

1. **Schema, units, uniqueness**: connectors fail loudly on a missing column; an empty answer is an incident, not a crash.
2. **Scale break**: ratio to the previous value above 20 (prices only; ratios mean nothing for rates near zero).
3. **Completeness against the series' own calendar**: SIFMA is not NYSE (Columbus Day), TARGET is not the U.S. calendar (Juneteenth), Good Friday.
4. **Freshness**: last expected date = last business day on or before the run date minus the publication lag.
5. **Frozen values**: shortest run `k` with `p^(k-1) < 1e-3`, where `p = P(move == 0)` follows from the quoting step and the recent volatility. Policy rate exempt.
6. **Jumps**: robust score `z = (move - median) / max(1.4826 MAD over 250 obs, quoting step, floor)`. WARN above 5, ERROR above 8; a move that reverses the next day is a `round_trip` ERROR.
7. **Bounds**: rates in [-2, 25] %, prices above 0, per-series limits.
8. **Cross-source and curve consistency**: Yahoo EUR/USD against the ECB fixing (1.2 %); ECB spot rates recomputed from the published Svensson parameters (gap above 0.1 bp = inconsistency).

Fill order when a day is missing: the declared second source, then the last value, never beyond 5 business days; beyond that the hole is an ERROR, not a guess.

## Sign-off

`mdq daily` writes `signoff/YYYY-MM-DD.json`. The day is `BLOCKED` while any ERROR of the last 7 days has no reviewed entry in
`overrides/overrides.yaml` (added through a pull request). `WITH RESERVATIONS` means warnings only. Older findings stay in the report.

## How good are the checks? ([docs/BENCH.md](docs/BENCH.md))

Known anomalies were injected into real series (2020-2026, 40 per type and series), with thresholds fixed by design and not tuned on this data.
Spikes of 8 sigma or more, frozen runs, gaps, factor-100 errors, inverted quotes and values on holidays are caught (about 99-100 %).
The weak spots are published, not hidden: **3-sigma spikes (4 %) and one-day-shifted blocks (7 %) are essentially invisible**, 5-sigma spikes are caught about half the time.
Confidence intervals are in the table.

## Run it

```bash
pip install -e ".[dev]"
mdq backfill --start 2010-01-01   # about 3.5 minutes for ECB and Treasury, 8 s for Yahoo
mdq qc                            # about 13 s: checks, gold, sign-off, site/index.html
pytest -q                         # 23 tests, no network
pytest -q -m contract             # live endpoints, runs weekly in CI
```

Workflows: `ci` (tests, lint), `daily` (23:37 and 04:47 UTC, off-peak minutes: sign-off committed, report published), `backfill`, `contract` (weekly).

## Limits you should know

- **Not point-in-time.** The 2010 backfill is "as of the day it was fetched", not what was known then. Only revisions seen since the first fetch are recorded.
- **No second source for Treasury yields yet** (FRED needs a free key); real market events such as March 2020 therefore stay ERROR until a reviewer adds an override.
- No regression fill on a peer series, no backtest of fill errors: only second source and last value.
- Cached store in CI (`actions/cache`) can be evicted after 7 days without a run; the daily job then backfills again, which loses the raw-file history.
- The checks and the bench have the same author: a self-review, not an independent validation in the SR 11-7 sense.
- On the run date itself, same-day series (Treasury, Asian indices) can legitimately be late: a WARN, not an error.
