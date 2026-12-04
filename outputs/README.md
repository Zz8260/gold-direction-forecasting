# Notebooks, figures, and presentation

| Item | Purpose |
| --- | --- |
| [`Baseline.ipynb`](Baseline.ipynb) | Fit the unpenalized gold, macroeconomic, and global equity logistic baselines. |
| [`L1_L2_enhanced.ipynb`](L1_L2_enhanced.ipynb) | Compare regularization using the screened inputs, validation log loss, and final coefficients. |
| [`XGBoost_enhanced.ipynb`](XGBoost_enhanced.ipynb) | Train the screened XGBoost specification and inspect predictions and diagnostics. |
| [`charts/`](charts/) | Standalone level and trend figures and their [market overview](charts/market_trends.md). |
| [`pdf/`](pdf/) | Research presentation in [PDF](pdf/gold_direction_presentation.pdf) with its [Beamer source](pdf/gold_direction_presentation.tex). |
| [`xgboost/`](xgboost/) | Outputs from a separate XGBoost experiment, including its fitted model, predictions, and selection results. |

For the report's model comparisons and tuning results, use [`R/report_outputs/`](../R/report_outputs/). Regenerate the standalone market figures with `Rscript --vanilla data/raw/plot.R` from the project root.

The [gold price chart](charts/03_gold_price.png) shows the observed price level over time. The [XGBoost learning curve](xgboost/learning_curve.csv) records training and validation performance by round for the separate notebook experiment. The presentation summarizes the report's results and can be opened directly as a PDF.
