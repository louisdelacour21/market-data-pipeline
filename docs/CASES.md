# Case studies

Two real episodes, run through the same checks as the daily job. For each: what fired, what the sign-off said day by day (replayed with the 7-day window of `gold.signoff`), and what a reviewer would do. Findings come from one run on the whole history, so the replay uses today's data (as-of backfill), not what was published on the day.

## EUR/CHF, 15 January 2015

The Swiss National Bank dropped its 1.20 floor: EUR/CHF fell about 15 % in a day, a real move that no model of 'normal' volatility expects.

Findings in 2015-01-13 to 2015-01-22 on ECB_EURCHF: 1 WARN/ERROR (0 ERROR), 4 INFO (jumps confirmed by a neighbour).

| Date | Series | Check | Severity | Detail |
|---|---|---|---|---|
| 2015-01-14 | ECB_EURCHF | frozen | WARN | 5 identical values since 2015-01-08 (threshold 5) |

Sign-off replay (business days):

| Day | Status | Errors | Warnings | Confirmed moves (INFO) |
|---|---|---|---|---|
| 2015-01-13 | WITH RESERVATIONS | 0 | 4 | 0 |
| 2015-01-14 | WITH RESERVATIONS | 0 | 5 | 0 |
| 2015-01-15 | WITH RESERVATIONS | 0 | 10 | 2 |
| 2015-01-16 | WITH RESERVATIONS | 0 | 9 | 5 |
| 2015-01-19 | WITH RESERVATIONS | 0 | 9 | 5 |
| 2015-01-20 | WITH RESERVATIONS | 0 | 9 | 7 |
| 2015-01-21 | WITH RESERVATIONS | 0 | 12 | 11 |
| 2015-01-22 | WITH RESERVATIONS | 0 | 15 | 12 |

The day's move (-14.4 %, robust z = -210, by far the largest score in the history) is INFO: USD/CHF (`FRED_DEXSZUS`, z = -37) shows the same event, so it is a market move and never blocks. It is still listed in the report's confirmed moves, which is where a reviewer would see it; the sign-off stays WITH RESERVATIONS because of unrelated warnings elsewhere in the catalog. The one WARN on the series is the `frozen` check on 14 January: the floor held EUR/CHF at 1.2010 for five days, a true feature of the regime that looks like a stale feed, so it is a false alarm.

## March 2020

The Covid sell-off: record one-day moves across equities, oil, rates and credit proxies, all genuine.

Findings in 2020-03-09 to 2020-03-27: 77 WARN/ERROR (4 ERROR), 102 INFO (jumps confirmed by a neighbour).

| Date | Series | Check | Severity | Detail |
|---|---|---|---|---|
| 2020-03-09 | ECB_EURSGD | jump | WARN | robust z = +5.8 |
| 2020-03-09 | FRED_DGS3MO | round_trip | WARN | move reversed the next day (bad quote corrected) |
| 2020-03-13 | ECB_EURJPY | jump | WARN | robust z = +5.2 |
| 2020-03-16 | ECB_YC_5Y | peer_residual | WARN | move +9.849 vs 1.841 expected from neighbours (z = +8.0) |
| 2020-03-17 | YF_EURUSD | cross_source | WARN | differs 1.65% from the cross source |
| 2020-03-18 | YF_HSI | jump | WARN | robust z = -5.2 |
| 2020-03-19 | ECB_YC_2Y | peer_residual | WARN | move +11.73 vs 5.716 expected from neighbours (z = +6.0) |
| 2020-03-20 | ECB_YC_10Y | peer_residual | WARN | move -14.13 vs -2.208 expected from neighbours (z = -7.2) |
| 2020-03-20 | ECB_YC_5Y | peer_residual | WARN | move -9.879 vs -2.187 expected from neighbours (z = -7.7) |
| 2020-03-20 | FRED_DCOILWTICO | round_trip | ERROR | move reversed the next day (bad quote corrected) |
| 2020-03-20 | YF_HSI | round_trip | WARN | move reversed the next day (bad quote corrected) |
| 2020-03-23 | ECB_EURSGD | jump | WARN | robust z = +6.0 |
| 2020-03-23 | FRED_DCOILWTICO | round_trip | WARN | move reversed the next day (bad quote corrected) |

Sign-off replay (business days):

| Day | Status | Errors | Warnings | Confirmed moves (INFO) |
|---|---|---|---|---|
| 2020-03-09 | BLOCKED | 1 | 27 | 28 |
| 2020-03-10 | BLOCKED | 1 | 30 | 31 |
| 2020-03-11 | BLOCKED | 1 | 28 | 32 |
| 2020-03-12 | BLOCKED | 1 | 29 | 41 |
| 2020-03-13 | BLOCKED | 1 | 32 | 48 |
| 2020-03-16 | BLOCKED | 1 | 31 | 49 |
| 2020-03-17 | WITH RESERVATIONS | 0 | 32 | 38 |
| 2020-03-18 | WITH RESERVATIONS | 0 | 31 | 44 |
| 2020-03-19 | WITH RESERVATIONS | 0 | 32 | 49 |
| 2020-03-20 | BLOCKED | 2 | 32 | 45 |
| 2020-03-23 | BLOCKED | 3 | 34 | 39 |
| 2020-03-24 | BLOCKED | 3 | 37 | 38 |
| 2020-03-25 | BLOCKED | 3 | 31 | 34 |
| 2020-03-26 | BLOCKED | 3 | 28 | 28 |
| 2020-03-27 | BLOCKED | 3 | 26 | 29 |

Four ERRORs, all on genuine moves: WTI jumped (z = -15.3 on 20 March, +11.0 on 23 March, flagged as reversing the next day) and the 3-month Treasury bill fell on 9 March (z = -8.1). WTI has weak neighbours in the catalog, so nothing confirms it and those ERRORs keep the sign-off BLOCKED on 12 of the 15 business days. Of the 77 WARN/ERROR findings 57 are `peer_residual`: in a crisis the neighbours move together violently and the residual check is at its noisiest, consistent with the higher false-alarm rate on 2020-2026 in `docs/CALIBRATION.md`. The 102 INFO are the moves that the neighbours confirmed and that therefore did not block. Whether the BLOCKED days are right is a judgement: the numbers were true, but a sign-off that waits for a human to look at a record oil move is the intended behaviour, and the cost is the reviewer's time on every one of those days.

Reading. A genuine tail event is exactly what a data-quality check must not confuse with a bad tick, and also exactly when a wrong number does most harm. The checks cannot know the news: they separate a move that neighbouring series confirm (INFO, never blocking) from one they do not (WARN, or ERROR if it is the latest value or reverses the next day). An unconfirmed big move on the latest day blocks the sign-off until a reviewer records an override (`overrides/overrides.yaml`, with a reason, a reviewer and an expiry), which is the intended behaviour: a human looks before a risk number is published. The table above is the evidence of how often that happened on these two episodes.
