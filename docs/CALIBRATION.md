# Calibration of the cross-series checks

Two checks use the neighbours of a series (peers in the catalog, such as EUR/USD for EUR/JPY or the other tenors for a yield):

- `peer_residual` flags a move that the neighbours' moves do not explain (residual z above `peer_warn`);
- `lag_shift` flags a block of moves that match the neighbours' *previous* day better than the same day, the signature of a block published one day late.

Their settings were chosen on **2010-2019 only**. The grid (`scripts/calibrate.py`, raw output in `docs/calibration-raw.txt`) was run on 9 series
(EUR/USD, UST 10Y and 2Y, ECB 10Y and 5Y, S&P 500, Euro Stoxx 50, bitcoin, WTI) with 20 injections per type and series (180 per cell).
The 2020-2026 columns were printed by the same run for the record. They did not enter the choice, and the bench (`docs/BENCH.md`) reports 2020-2026 as its out-of-sample column.

## What the grid says

False alarms are WARNs per 1000 observations on the untouched real series. Recall is the share of injected anomalies that the check alone flags (the jump check is not counted here).

### `peer_warn` (z threshold of `peer_residual`)

| peer_warn | False alarms dev | False alarms test | 3 sigma spike recall dev | 5 sigma spike recall dev |
|---|---|---|---|---|
| 5 | 4.91 | 9.24 | 63/180 (35 %) | 151/180 (84 %) |
| **6 (shipped)** | **2.50** | **6.53** | **40/180 (22 %)** | **128/180 (71 %)** |
| 8 | 0.80 | 2.71 | 5/180 (3 %) | 69/180 (38 %) |
| 10 | 0.25 | 1.60 | 0/180 (0 %) | 31/180 (17 %) |

Going from 5 to 6 halves the false alarms (4.9 to 2.5 per 1000) and costs 13 points of recall on a 5 sigma spike. 8 and above gives up the cross-series check almost entirely.
6 was kept as the point where a reviewer sees about one false alarm per 400 observations on one series while the check still catches most 5 sigma spikes.
It is a judgement, not an optimum: no cost model says what a false alarm costs against a missed spike.

### Lag-shift gate (window, gain, minimum correlation)

Shown with `peer_warn = 6`; the lag grid does not depend on it.

| window / gain / min r | False alarms dev | False alarms test | Shift recall dev |
|---|---|---|---|
| **10 / 0.9 / 0.6 (shipped)** | **0.45** | **0.99** | **58/180 (32 %)** |
| 10 / 1.2 / 0.7 | 0.10 | 0.31 | 22/180 (12 %) |
| 20 / 0.8 / 0.6 | 0.00 | 0.37 | 4/180 (2 %) |
| 20 / 1.0 / 0.7 | 0.00 | 0.18 | 0/180 (0 %) |

A longer window or a stricter gain removes the false alarms and the detections together: a 10-day shifted block is only just longer than the window, so a 20-day window never sees it as a block.
The shipped setting is the only one in the grid that detects a shift often enough to be worth running, at under one false alarm per 1000 observations on injected data.

## What the grid does not say

- **Real data is noisier than the injected test.** The same lag setting had 0.45 false alarms per 1000 on the untouched series here, but 0 of 12 sampled real `lag_shift` alerts were useful in the hand-labelled sample (`docs/LABELS.md`):
  a legitimate lag between two markets (a Tokyo close against a New York close) looks like a one-day shift. The check stays as a WARN, never blocking, and its recall on a shift is about 30 %.
- **The test period is worse than the dev period** on every row (6.5 against 2.5 false alarms per 1000 at `peer_warn = 6`). 2020-2026 holds March 2020 and 2022, where neighbours move together violently, so residuals widen. A threshold chosen on 2010-2019 will under-alarm that kind of regime.
- **Grid cells are correlated.** The 20 injections per type and series share the same series and the same background, so the intervals on 180 injections are narrower than the information they carry.
- **Weak neighbours.** For equities and bitcoin the neighbours explain little, so the correlation gate (`peer_min_corr`) often refuses the check: these series get no cross-series protection.
