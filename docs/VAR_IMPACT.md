# VaR impact of an undetected anomaly

Equal-weight portfolio of ECB_EURUSD, ECB_EURJPY, YF_SPX, YF_SX5E, YF_BTC (real daily prices). 400 random 500-day windows since 2014 per anomaly type; one anomaly of that type goes into one random series at a random day; 99% historical VaR and ES are computed with `riskhub_engine` before and after. Shown: relative change of VaR when the anomaly stays in (median, bootstrap 95 % interval of the median, 90th percentile of the absolute change) and the same for ES.

| Anomaly | VaR median change | 95 % interval | VaR 90th pct of abs change | ES median change | ES 90th pct of abs change |
|---|---|---|---|---|---|
| spike 5 sigma | +0.0% | +0.0% to +0.0% | 1.3% | +0.0% | 4.8% |
| spike 8 sigma | +0.0% | +0.0% to +0.0% | 1.4% | +0.0% | 14.9% |
| spike 20 sigma | +0.1% | +0.1% to +0.6% | 10.8% | +3.3% | 64.3% |
| x100 | +1.4% | +1.3% to +3.5% | 17.0% | +429.5% | 645.5% |
| frozen10 | +0.0% | +0.0% to +0.0% | 0.0% | +0.0% | 0.0% |
| shift1d | +0.0% | +0.0% to +0.0% | 0.0% | +0.0% | 0.0% |

How to read it: detection rates by anomaly type are in `docs/BENCH.md`; an anomaly that the checks catch is flagged, blocked or replaced by the gold fill and never reaches the VaR. The expected distortion of a given type is its change here times (1 - detection rate).

Limits: a 500-observation window and a 99 % level put the VaR at the 5th worst loss, so one extra large return moves ES more than VaR and a small anomaly moves neither; the portfolio is equal-weight, so a single-series error is diluted by five; the anomalies are synthetic (see the bench limits); a 1/x inversion and a missing day are not shown because they do not produce a large return in a price series.
