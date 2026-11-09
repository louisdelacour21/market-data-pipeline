# Anomaly bench

Checks version `ff89b435d8` (sha1 of `src/mdq/qc.py`), data as of 2026-11-09. Real series (ECB_EURUSD, ECB_EURJPY, UST_10Y, UST_2Y, ECB_YC_10Y, YF_SPX, YF_BTC, FRED_DCOILWTICO). Anomalies are injected into the real data, then the unchanged checks run on the series together with its neighbours.
A detection is a new WARN or ERROR finding on the series inside the injected window; confirmed market moves (INFO) never count. 95 % Wilson intervals.

**Out-of-sample.** The thresholds and gates of the cross-series checks were chosen on 2010-2019 only (`docs/CALIBRATION.md`). The test column (2020-2026, which includes March 2020 and 2022) was never used to choose them.

| Anomaly | Dev 2012-2019 | Test 2020-2026 | Test 95 % interval | First version (no cross-series checks) |
|---|---|---|---|---|
| spike 3 sigma | 52% (63/120) | **49%** (117/240) | 42% - 55% | 4% |
| spike 5 sigma | 78% (93/120) | **83%** (200/240) | 78% - 88% | 49% |
| spike 8 sigma | 99% (119/120) | **98%** (235/240) | 95% - 99% | same |
| spike 12 sigma | 99% (119/120) | **99%** (237/240) | 96% - 100% | same |
| spike 20 sigma | 100% (120/120) | **99%** (237/240) | 96% - 100% | same |
| frozen5 | 100% (120/120) | **100%** (240/240) | 98% - 100% | same |
| frozen10 | 99% (119/120) | **100%** (240/240) | 98% - 100% | same |
| gap | 100% (120/120) | **100%** (240/240) | 98% - 100% | same |
| x100 | 100% (75/75) | **100%** (150/150) | 98% - 100% | same |
| shift1d | 46% (55/120) | **52%** (124/240) | 45% - 58% | 7% |
| holiday | 100% (120/120) | **100%** (240/240) | 98% - 100% | same |
| inverted | 100% (15/15) | **97%** (29/30) | 83% - 99% | same |

Findings already present on the untouched real series (not counted as detections), WARN and ERROR, per 1000 observations:

| Series | Dev | Test |
|---|---|---|
| ECB_EURUSD | 5.4 | 2.8 |
| ECB_EURJPY | 2.4 | 6.8 |
| UST_10Y | 2.0 | 4.7 |
| UST_2Y | 3.5 | 8.8 |
| ECB_YC_10Y | 5.4 | 4.6 |
| YF_SPX | 12.4 | 13.3 |
| YF_BTC | 26.9 | 6.8 |
| FRED_DCOILWTICO | 32.6 | 38.6 |
| **all** | **11.2** | **10.5** |

Limits: the injected series are real, so natural events sit in the baseline and are not counted; spikes are scaled to the trailing robust scale of the series; the bench and the checks have the same author (self-review, not independent validation); a detection on a 3 sigma spike is only possible when a neighbour explains the series well, so equity and crypto series, whose neighbours are weak, stay low by construction.
