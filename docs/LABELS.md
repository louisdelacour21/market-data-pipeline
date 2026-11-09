# Hand-labelled alert sample

116 real WARN/ERROR alerts, drawn at random (seed 11) with 12 per check from the 1865 that the first version of the checks raised on the full history (2010 to 2026-11-09). Each one was looked at with the five surrounding values and the move of its neighbours, then given one label:

| Label | Meaning |
|---|---|
| D | data defect: the value is wrong, late, missing or stale in the source |
| M | genuine market event: the value is right, the alert is a true move worth a look |
| C | operational cause on our side: calendar, holiday mismatch, publication lag, as-of artefact |
| N | noise: the alert has no reason to exist (two correct values that differ by construction, a quoting artefact) |
| U | unresolved: could not decide from the data at hand |

An alert is **useful** when it is D, M or C: a reviewer who opens it learns something real. Precision is useful / sampled.

The labelling showed three noisy checks (cross source, frozen, lag shift) and a sign-off that blocked on real market episodes. Fixes made after the labelling (see the README): the cross-source allowance grows with the day's move, the frozen test is stricter (p 1e-3 to 1e-4), a big jump blocks only when it is the latest value or reversed the next day, and a jump is confirmed as a market move by a neighbour on the same or an adjacent day. The columns after the fixes use the labelled alerts that the fixed checks still raise.

| Check | Alerts before | Alerts after | Sampled | Precision before | Sampled kept | D | M | C | N | U | Precision after | 95 % interval |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| cross_source | 79 | 28 | 12 | 0% | 6 | 0 | 0 | 0 | 6 | 0 | **0%** | 0% - 39% |
| frozen | 67 | 27 | 12 | 8% | 7 | 1 | 0 | 0 | 6 | 0 | **14%** | 3% - 51% |
| jump | 645 | 556 | 12 | 100% | 10 | 0 | 10 | 0 | 0 | 0 | **100%** | 72% - 100% |
| lag_shift | 54 | 54 | 12 | 0% | 12 | 0 | 0 | 0 | 12 | 0 | **0%** | 0% - 24% |
| missing | 410 | 410 | 12 | 58% | 12 | 0 | 0 | 7 | 0 | 5 | **58%** | 32% - 81% |
| peer_residual | 299 | 299 | 12 | 83% | 12 | 0 | 10 | 0 | 0 | 2 | **83%** | 55% - 95% |
| round_trip | 54 | 38 | 12 | 67% | 8 | 0 | 5 | 0 | 0 | 3 | **62%** | 31% - 86% |
| scale_break | 2 | 2 | 2 | 100% | 2 | 0 | 2 | 0 | 0 | 0 | **100%** | 34% - 100% |
| stale | 15 | 15 | 12 | 100% | 12 | 0 | 0 | 12 | 0 | 0 | **100%** | 76% - 100% |
| svensson | 6 | 6 | 6 | 100% | 6 | 6 | 0 | 0 | 0 | 0 | **100%** | 61% - 100% |
| unexpected | 234 | 234 | 12 | 75% | 12 | 0 | 0 | 9 | 0 | 3 | **75%** | 47% - 91% |

**Population-weighted** (each check weighted by its share of all alerts): before the fixes 74% useful counting every U as noise (90% counting every U as useful), 1865 alerts; after the fixes 76% (94%), 1669 alerts. Genuine data defects were 1% of the first version's alerts: on the real sources the checks mostly find real market moves and calendar effects, and the injected-anomaly bench (`docs/BENCH.md`) is what measures defect detection.

The false-alarm rate is `1 - precision`. The reasons for every label are in `docs/labels.csv` (column `why`).

Limits. The labels are by the same author as the checks (self-review, not independent). They come from the data plus my memory of market events, not from the sources' own corrections; events in 2026 cannot be verified. With 12 per check each interval is wide and the population-weighted figure inherits that width. The fixes were chosen after seeing these labels, so the 'after' precision is not out-of-sample; the checks that were not changed (lag shift, missing, unexpected) keep their before value. The `stale` alerts depend on the as-of date.
