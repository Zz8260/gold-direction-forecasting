# Gold Direction Forecasting

This project tests whether global equity indices and US macroeconomic indicators improve forecasts of the direction of the next observed daily average gold price. It compares an empirical baseline, logistic regression, L1 and L2 regularization, and XGBoost using time-ordered training, validation, and test sets.

On the 2022–2025 test set, the screened equity model reached **45.01% accuracy**, compared with **43.11%** for gold plus macroeconomic inputs and **54.28%** for gold history alone. Its log loss was higher than both baselines.

- [Research report](R/report.html) and [R Markdown source](R/report.Rmd)
- [Research presentation](outputs/pdf/gold_direction_presentation.pdf) and [LaTeX source](outputs/pdf/gold_direction_presentation.tex)

## Reproduce the report

Install Python 3.12, R, and Pandoc. RStudio can supply Pandoc. Run these commands from the project root with the included data.

```sh
python3.12 -m pip install -r R/requirements-report.txt
Rscript --vanilla -e 'install.packages(c("rmarkdown", "knitr"), repos="https://cloud.r-project.org")'
Rscript --vanilla R/render_report.R
```

The renderer runs the models, writes the evaluation tables to [`R/report_outputs/`](R/report_outputs/), and produces the self-contained report. Download `R/report.html` to read it in a browser. On macOS, XGBoost also requires the OpenMP runtime. See [the report workflow](R/README.md) for the rendering options.

## Project structure

| Folder | Purpose |
| --- | --- |
| [`R/`](R/README.md) | Report source, rendering entry point, and canonical model and evaluation scripts. |
| [`R/report_outputs/`](R/report_outputs/) | Predictions, scores, confusion counts, coefficients, tuning results, and other inputs to the rendered report. |
| [`data/raw/`](data/README.md#raw-market-series) | Source market observations and metadata for gold, equity indices, the dollar index, volatility, and Treasury yields. |
| [`data/data_capture/`](data/data_capture/README.md) | Downloaders, parsers, and tools for standardizing and extending source files. |
| [`data/processed/`](data/README.md#model-datasets) | Feature-generation notebook, per-series transformations, and the chronological modeling CSVs. |
| [`outputs/`](outputs/README.md) | Exploratory modeling notebooks, standalone market charts, and presentation files. |
| [`reports/`](reports/README.md) | Audit records for source coverage, cross-provider checks, and the historical data extension. |
| [`tests/`](tests/README.md) | Offline checks for downloader parsing, file integrity, and history extension. |
