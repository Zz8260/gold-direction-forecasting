# Market trends

Plot each group of market series over its available date range using the stored CSV labels.
Use the original dates and available observations.
Run from the project root with `Rscript --vanilla data/raw/plot.R`.
The output directory contains a Markdown overview, its R Markdown source, and five PNG figures.
This script uses knitr spin syntax. The `#'` comments are prose and `#+` starts a code chunk.



## 1. Global equity index trends

Set each index to **100** on the first date with a close for all six markets.
Each series shows relative changes in its local-currency price index.
Markets with the same date label can close at different times.

![](01_equity_indices.png)

## 2. US Treasury yields

Both maturities share an axis in annual percent.
A value of **4.25%** represents the annualized market yield.

![](02_treasury_yields.png)

## 3. Daily average gold price

Gold is the provider's UTC daily average in USD per troy ounce.

![](03_gold_price.png)

## 4. US Dollar Index (DXY)

DXY is shown in daily closing index points.

![](04_dollar_index.png)

## 5. Cboe Volatility Index (VIX)

VIX is shown separately in volatility index points.

![](05_vix.png)

## Data coverage

Missing counts come from the source CSVs and can reflect dates introduced by an outer join.
The table shows the full source coverage, while the equity chart starts on the common base date.
The charts connect available observations and break the line at gaps longer than seven days.

|Indicator        |Unit                    |Start      |End        | Valid| Missing|
|:----------------|:-----------------------|:----------|:----------|-----:|-------:|
|Gold             |USD / troy oz           |2010-01-01 |2025-12-31 |  5064|       0|
|Hang Seng        |Index points            |2010-01-04 |2025-12-31 |  3938|      91|
|CSI 300          |Index points            |2010-01-04 |2025-12-31 |  3886|     106|
|Nikkei 225       |Index points            |2010-01-04 |2025-12-30 |  3913|     117|
|STOXX Europe 600 |Index points            |2010-01-04 |2025-12-30 |  4013|      58|
|Nasdaq-100       |Index points            |2010-01-04 |2025-12-31 |  4025|     149|
|S&P 500          |Index points            |2010-01-04 |2025-12-31 |  4024|      58|
|VIX              |Volatility index points |2010-01-04 |2025-12-31 |  4051|     123|
|DXY              |Index points            |2010-01-04 |2025-12-31 |  4025|     892|
|2-year Treasury  |% per annum             |2010-01-04 |2025-12-31 |  4001|     486|
|10-year Treasury |% per annum             |2010-01-04 |2025-12-31 |  4001|     486|


