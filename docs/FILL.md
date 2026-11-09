# Peer-regression fill: backtest

120 real observed days per series since 2020-01-01 are hidden (isolated days only), filled by `gold.peer_estimate` (previous value moved by beta x the neighbours' move, beta from past data, only when the neighbour correlation gate passes) and compared with the truth and with carrying the last value. Errors in basis points (of level for prices, of yield for rates). Ratio = RMSE(fill) / RMSE(last value); below 1 the regression is better; interval = bootstrap 95 % over days.

| Series | Days filled | RMSE fill (bp) | RMSE last value (bp) | Ratio | 95 % interval |
|---|---|---|---|---|---|
| ECB_EURUSD | 114 | 33.2 | 48.5 | **0.69** | 0.59 - 0.81 |
| ECB_YC_10Y | 112 | 3.0 | 5.3 | **0.57** | 0.45 - 0.71 |
| ECB_YC_1Y | 112 | 2.2 | 3.9 | **0.58** | 0.51 - 0.65 |
| ECB_YC_2Y | 110 | 2.3 | 5.0 | **0.47** | 0.41 - 0.55 |
| ECB_YC_30Y | 113 | 3.5 | 4.5 | **0.76** | 0.65 - 0.91 |
| ECB_YC_5Y | 113 | 2.6 | 5.1 | **0.51** | 0.35 - 0.69 |
| FRED_DCOILBRENTEU | 109 | 251.6 | 430.1 | **0.59** | 0.33 - 0.78 |
| FRED_DCOILWTICO | 112 | 433.1 | 423.6 | **1.02** | 0.45 - 1.22 |
| FRED_DEXUSEU | 110 | 30.6 | 46.1 | **0.66** | 0.55 - 0.81 |
| UST_10Y | 114 | 3.5 | 5.5 | **0.62** | 0.45 - 0.85 |
| UST_2Y | 111 | 3.4 | 5.6 | **0.61** | 0.51 - 0.73 |
| UST_30Y | 108 | 3.4 | 4.9 | **0.69** | 0.62 - 0.78 |
| UST_5Y | 110 | 2.1 | 6.0 | **0.34** | 0.29 - 0.42 |
| YF_BTC | 109 | 201.9 | 641.2 | **0.31** | 0.21 - 0.69 |
| YF_ETH | 115 | 225.0 | 368.7 | **0.61** | 0.50 - 0.72 |
| YF_EURUSD | 112 | 38.8 | 45.2 | **0.86** | 0.77 - 0.96 |
| YF_HSI | 100 | 126.7 | 141.9 | **0.89** | 0.81 - 0.99 |
| YF_N225 | 104 | 138.3 | 146.7 | **0.94** | 0.86 - 1.04 |
| YF_SPX | 109 | 134.1 | 141.7 | **0.95** | 0.75 - 1.18 |
| YF_SX5E | 104 | 113.3 | 133.7 | **0.85** | 0.70 - 1.07 |

No fill (the gate refuses, so the gold layer carries the last value): ECB_YC_3M, UST_3M, ECB_EURCHF, ECB_EURGBP, FRED_DEXSZUS, FRED_DEXUSUK.

Limits: a day is hidden at random, not at the moment a source really fails; in a crisis the neighbours move with the series, which flatters the regression; the fill is declared in the gold layer (`fill_method = peer_regression`) so a consumer can exclude it.
