# Anomaly bench

Real series (ECB_EURUSD, ECB_EURJPY, UST_10Y, YF_SPX), 2020-2026, 40 injections per type and series, thresholds fixed in `qc.PARAMS` (not tuned on this data).
A detection is a new WARN or ERROR finding on the series inside the injected window. 95 % Wilson intervals.

| Anomaly | Injected | Caught | Recall | 95 % interval |
|---|---|---|---|---|
| spike 3 sigma | 160 | 7 | 4% | 2% - 9% |
| spike 5 sigma | 160 | 78 | 49% | 41% - 56% |
| spike 8 sigma | 160 | 158 | 99% | 96% - 100% |
| spike 12 sigma | 160 | 159 | 99% | 97% - 100% |
| spike 20 sigma | 160 | 159 | 99% | 97% - 100% |
| frozen5 | 160 | 160 | 100% | 98% - 100% |
| frozen10 | 160 | 159 | 99% | 97% - 100% |
| gap | 160 | 160 | 100% | 98% - 100% |
| x100 | 120 | 120 | 100% | 97% - 100% |
| inverted | 40 | 40 | 100% | 91% - 100% |
| shift1d | 160 | 11 | 7% | 4% - 12% |
| holiday | 160 | 160 | 100% | 98% - 100% |

Findings already present on the untouched real series (not counted as detections):

- ECB_EURUSD: 15 findings over 4316 observations (3 per 1000)
- ECB_EURJPY: 17 findings over 4316 observations (4 per 1000)
- UST_10Y: 11 findings over 4215 observations (3 per 1000)
- YF_SPX: 67 findings over 4239 observations (16 per 1000)

Limits: the injected series are real, so natural events (March 2020) sit in the baseline; spikes are scaled to the trailing robust scale of the series; the author of the bench is the author of the checks (self-review, not independent validation).
