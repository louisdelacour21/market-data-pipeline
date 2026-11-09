# Threshold mutation test

Each numeric threshold of `qc.PARAMS` is multiplied by 0.25 and by 4.0 and the fast test suite is run (`scripts/mutation_check.py`). A mutant is killed when a test fails.

**41 of 42 mutants killed.**

| Parameter | Value | x0.25 | x4 |
|---|---|---|---|
| `jump_warn` | 5.0 | killed | killed |
| `jump_error` | 8.0 | killed | killed |
| `jump_window` | 250 | killed | killed |
| `s_min.rate` | 1.0 | killed | killed |
| `s_min.price` | 0.0005 | killed | killed |
| `frozen_p` | 0.0001 | killed | killed |
| `frozen_window` | 60 | killed | killed |
| `scale_ratio` | 20.0 | killed | killed |
| `cross_tol` | 0.012 | killed | killed |
| `cross_move_k` | 0.75 | killed | killed |
| `svensson_tol_bp` | 0.1 | killed | killed |
| `peer_warn` | 6.0 | killed | killed |
| `peer_window` | 250 | killed | killed |
| `peer_min_corr` | 0.5 | killed | killed |
| `lag_max_struct` | 0.15 | killed | killed |
| `corroborate_z` | 4.0 | killed | killed |
| `lag_window` | 10 | killed | killed |
| `lag_gain` | 0.9 | killed | killed |
| `lag_min` | 0.6 | survived | killed |
| `mirror_tol_bp` | 0.5 | killed | killed |
| `mirror_tol_rel` | 0.0005 | killed | killed |

Survivors, thresholds that no test pins: `lag_min`.

Limits: only threshold mutants, not mutants of the code (a flipped comparison or a dropped line); a surviving mutant may still be exercised by the bench and the labelled sample, which are not unit tests; killing a mutant says a test notices the change, not that the test's expectation is right.
