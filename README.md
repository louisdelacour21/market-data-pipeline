# Market data pipeline with quality control

[![ci](https://github.com/louisdelacour21/market-data-pipeline/actions/workflows/ci.yml/badge.svg)](https://github.com/louisdelacour21/market-data-pipeline/actions/workflows/ci.yml)
[![daily](https://github.com/louisdelacour21/market-data-pipeline/actions/workflows/daily.yml/badge.svg)](https://github.com/louisdelacour21/market-data-pipeline/actions/workflows/daily.yml)
[![live report](https://img.shields.io/badge/live%20report-GitHub%20Pages-blue)](https://louisdelacour21.github.io/market-data-pipeline/)

A small, honest pipeline that pulls public market data (ECB, U.S. Treasury, FRED, Yahoo Finance), keeps every raw file, checks the data against its own
calendar, its neighbours and a second source, and signs off each day as `VALID`, `WITH RESERVATIONS` or `BLOCKED`. Everything runs on free tiers: DuckDB on a laptop,
GitHub Actions and GitHub Pages. The point of the repository is less the pipeline than the **measurement of the checks**: what they catch, what they wrongly raise,
and what an anomaly they miss would do to a VaR. Every number below links to the script and the raw file that produced it.

```mermaid
flowchart LR
    C[catalog/series.yaml<br/>41 series] --> K[connectors<br/>ECB, Treasury, FRED, Yahoo]
    K --> B[(bronze<br/>raw files + register)]
    B --> S[(silver<br/>append-only observations<br/>+ revisions)]
    S --> Q{{QC checks}}
    Q --> G[(gold<br/>value, fill_method, age, qc_status)]
    Q --> O[sign-off JSON<br/>VALID / RESERVATIONS / BLOCKED]
    O --> N[ntfy alert<br/>when BLOCKED]
    G --> R[report on GitHub Pages]
    S --> D[(data branch<br/>Parquet export)]
    V[overrides.yaml<br/>reviewed, expiring] --> O
```

## Results at a glance

| Question | Answer | Evidence |
|---|---|---|
| Does it catch injected anomalies? | big spikes, frozen runs, gaps, x100, holidays: 97-100 % out-of-sample; 3-sigma spikes 49 %, one-day shifts 52 % (strong on yields, weak on FX, equities, crypto) | [docs/BENCH.md](docs/BENCH.md) |
| Are the alerts any good on real data? | 76 % of the alerts are useful (data defect, market event or operational cause); only 1 % are genuine data defects, the rest of the useful ones are real market moves and calendar effects | [docs/LABELS.md](docs/LABELS.md) |
| Were the thresholds fitted on the test data? | no: cross-series settings chosen on 2010-2019, evaluated on 2020-2026 | [docs/CALIBRATION.md](docs/CALIBRATION.md) |
| Does a missed anomaly matter for risk? | not a small one; a scale error moves expected shortfall several-fold | [docs/VAR_IMPACT.md](docs/VAR_IMPACT.md) |
| Does the gap filler beat carrying the last value? | lower error on 19 of 20 series (bootstrap interval excludes a tie on 16); not on WTI | [docs/FILL.md](docs/FILL.md) |
| What happens in a real crisis? | EUR/CHF 2015 and March 2020 replayed day by day | [docs/CASES.md](docs/CASES.md) |
| Do the tests notice a wrong threshold? | 41 of 42 threshold mutants (each x0.25 and x4) are caught; `lag_min` x0.25 is not | [docs/MUTATION.md](docs/MUTATION.md) |

### What the labelled sample changed

A hand-labelled sample of 116 real alerts (12 per check, 2 to 6 for the rare ones) showed that the first version cried wolf: the sign-off was `BLOCKED` on **9.4 %** of business days, mostly on genuine market episodes.
Fixes made after that labelling, and their measured effect on the full history:

| Fix | Effect |
|---|---|
| cross-source tolerance grows with the day's move | cross-source alerts 79 to 28 |
| frozen test stricter (`p` from 1e-3 to 1e-4) | frozen alerts 67 to 27 |
| a big jump blocks only if it is the latest value or reversed the next day | jump ERRORs 129 to 19 |
| round-trip ERROR only when both legs are big | round-trip ERRORs 54 to 7 |
| a jump that a neighbour confirms becomes INFO and never blocks | confirmed moves stay in the report |
| **Total** | alerts 1865 to 1669; `BLOCKED` days 9.4 % to **2.2 %** |

These fixes were chosen after seeing the labels, so the "after" precision is not out-of-sample; the bench (below) is.

## Layers

| Layer | What it holds | Property |
|---|---|---|
| bronze | each raw response as a file, plus `snapshots(series, fetched_at, url, sha256, n_rows)` | immutable, replayable |
| silver | `obs(series, date, value, fetched_at)`; a value is re-inserted only if it changes | idempotent; a changed value is a **revision**, kept next to the original (`revisions` view) |
| gold | one row per series and expected day: `value`, `fill_method`, `source_date`, `age_days`, `qc_status` | rebuilt from silver, deterministic |

`qc_status` is `OK`, `WARN`, `ERROR`, `FILLED` or `OVERRIDDEN`. Other tables: `incidents` (a source failure is a row, not a crash) and `qc_results`.

## Catalog

`catalog/series.yaml` is the single source of truth: 41 series (ECB FX, policy rate, spot curve and Svensson parameters; Treasury par yields; FRED H.15 yields, FX and oil;
Yahoo indices, FX and crypto). Each has a code, a kind (rate, price, param), unit, calendar, publication lag, quoting step, bounds, licence, and optionally a mirror, a second source and peers.

| Source | Licence | In the public report and the `data` branch |
|---|---|---|
| ECB Data Portal | free, cite ECB | yes |
| U.S. Treasury | public domain | yes |
| FRED (Federal Reserve H.15 and others) | public domain | yes |
| Yahoo Finance | personal use only | **no**: used for checks, never redistributed |

## The checks (`src/mdq/qc.py`)

1. **Schema, units, uniqueness**: connectors fail loudly on a missing column; an empty answer is an incident.
2. **Scale break**: ratio to the previous value above 20 (prices only).
3. **Completeness against the series' own calendar**: SIFMA is not NYSE (Columbus Day), TARGET is not the U.S. calendar, Good Friday.
4. **Freshness**: last expected date = last business day on or before the run date minus the publication lag.
5. **Frozen values**: shortest run `k` with `p^(k-1) < 1e-4`, where `p = P(move == 0)` follows from the quoting step and the volatility of the last 60 observations. Policy rate exempt.
6. **Jumps**: robust score `z = (move - median) / max(1.4826 MAD over 250 obs, quoting step, floor)`. WARN above 5; ERROR above 8 only if it is the latest value or reversed the next day. A `round_trip` is a move that reverses.
7. **Bounds**: rates in [-2, 25] %, prices above 0, per-series limits.
8. **Two sources of the same series**: a mirror (same origin, tight tolerance, ERROR) or a cross source (independent fixing, tolerance grows with the day's move, WARN); ECB spot rates recomputed from the published Svensson parameters (gap above 0.1 bp is an inconsistency).
9. **Neighbours**: `peer_residual` (a move the neighbouring series do not explain) and `lag_shift` (a block that matches the neighbours' previous day, the signature of a late publication). A jump that a neighbour also shows is a market move: INFO, reported, never blocking.

**Fill order when a day is missing:** the declared second source; then a regression on the neighbours' move, only the day right after an observed value, only when the correlation gate passes, beta from past data (declared `peer_regression` in gold); then the last value, never beyond 5 business days; beyond that the hole is an ERROR, not a guess.

## Sign-off

`mdq daily` writes `signoff/YYYY-MM-DD.json`. The day is `BLOCKED` while any ERROR of the last 7 days has no reviewed entry in `overrides/overrides.yaml`.
An override needs a series, a date, a check, a reason of at least 15 characters, a reviewer and an expiry at most 90 days after the date; CI validates the file. `WITH RESERVATIONS` means warnings only.
A free [ntfy](https://ntfy.sh) push alert fires when the day is `BLOCKED` (set the secret `MDQ_NTFY_TOPIC`; off otherwise).

## Durability

The CI cache of the store is evicted after 7 days without a run. The daily job therefore also exports the observations (ECB, Treasury, FRED; never Yahoo) to Parquet on an orphan `data` branch
and restores from it when the cache is empty. See [docs/RUNBOOK.md](docs/RUNBOOK.md).

## How good are the checks? ([docs/BENCH.md](docs/BENCH.md))

Known anomalies were injected into real series, 15 per type and series in 2012-2019 and 30 in 2020-2026, with the series and its neighbours run through the full checks.
Detection is a new WARN or ERROR on the injected series in the injected window. The cross-series settings were chosen on 2010-2019 ([docs/CALIBRATION.md](docs/CALIBRATION.md)); 2020-2026 is the out-of-sample column, with Wilson 95 % intervals.
Out-of-sample results (2020-2026, 8 series): spikes of 8 sigma or more, frozen runs, gaps, x100, inverted quotes and values on holidays are caught 97-100 % of the time;
5-sigma spikes 83 % (78-88 %), 3-sigma spikes 49 % (42-55 %) and one-day-shifted blocks 52 % (45-58 %). The first version, before cross-series checks, caught 49 %, 4 % and 7 % of the last three.
The average hides a split: on the yield curve (UST 2Y/10Y, ECB 10Y), where neighbours explain each other, 3-sigma spikes and shifts are caught 100 %; on EUR/JPY, EUR/USD, S&P 500 and bitcoin they are caught 3-23 %
(3-sigma spikes 3-13 %), because those neighbours explain little. The per-series raw counts are in `docs/bench-raw.csv`.

## Run it

```bash
pip install -e ".[dev]"
mdq backfill --start 2010-01-01   # a few minutes for ECB and Treasury
mdq qc                            # checks, gold, sign-off, site/index.html
pytest -q                         # 45 tests, no network (9 more are live contract tests)
pytest -q -m contract             # live endpoints, runs weekly in CI
python scripts/bench.py           # about 40 minutes on 20 cores
pip install riskhub-engine && python scripts/var_impact.py
```

Workflows: `ci` (ruff, override validation, tests), `daily` (23:37 and 04:47 UTC, off-peak minutes: sign-off committed, `data` branch refreshed, report published), `backfill`, `contract` (weekly).

## Limits you should know

- **Same author.** The checks, the bench and the labels are by the same author: self-review, not independent validation (SR 11-7 would want a second person). The labels come from the data and memory of market events, not from the sources' corrections; 2026 cannot be verified.
- **Not point-in-time.** The 2010 backfill of ECB and Treasury is "as of the day it was fetched", not what was known then. Only revisions seen since the first fetch are recorded. FRED vintages are not used.
- **Fixes chosen after seeing the labels.** The "after" precision is not out-of-sample.
- **Weak neighbours.** Equities, crypto and WTI get little cross-series protection, so small spikes on them are essentially invisible by construction. Treasury yields (`UST_*`) and FRED H.15 series (`FRED_DGS*`) share the Federal Reserve origin, so FRED mirrors Treasury, it is not an independent second source.
- **Still noisy.** `lag_shift` had 0 useful alerts of 12 sampled (a time-zone offset looks like a one-day shift) and its 12 sampled real alerts were all noise (the bench shift recall comes from injected data); the 6 sampled cross-source alerts that survived the fix were all noise; `frozen` kept 1 useful of 7. They stay WARN, never blocking.
- **Crisis days block.** During March 2020 the sign-off was `BLOCKED` on 12 of 15 business days on genuine oil and Treasury-bill moves with no confirming neighbour ([docs/CASES.md](docs/CASES.md)). That is the intended behaviour, at the cost of reviewer time.
- **Regression fill.** Better than the last value on 19 of 20 series (clearly on 16), a tie on WTI, and refused by its own gate on six series; the backtest hides random days, not real outages, and crises flatter it.
- **Tests pin thresholds, not logic.** The mutation test only moves numbers; a flipped comparison is not covered, and `lag_min` is unpinned because it only matters when the shifted block has a negative same-day correlation.
- **Incremental QC is not implemented.** The checks recompute over the whole history in about 13 seconds; not worth the complexity at 41 series.
- **Cache.** The 7-day CI cache eviction is mitigated by the Parquet export, but raw files from before an eviction are lost, and Yahoo history is not exported.
- On the run date itself, same-day series (Treasury, Asian indices) can legitimately be late: a WARN, not an error.
- No GIF or video of the report yet.
