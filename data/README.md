# Market data and feature preparation

## Raw market series

[`raw/`](raw/) contains each series as `<name>_raw.csv` with an adjacent `<name>_raw.json` describing the provider, units, coverage, and file checksum. Gold is a daily average in USD per troy ounce. Equity indices, DXY, and VIX are index levels. Treasury yields are annual percentages. Market date labels identify observations, while release and close times govern when an observation becomes available.

The report uses the packaged CSVs. The [capture guide](data_capture/README.md) describes the original providers and tooling. Historical IMF snapshots provide monthly background data and are separate from the daily model.

## Model datasets

[`processed/data_processing.ipynb`](processed/data_processing.ipynb) builds lagged returns, equity dispersion, transformed macroeconomic inputs, and the sign of the next gold return. It joins observations on their shared market dates and writes the following report inputs.

| Split | Observation years | Model use |
| --- | --- | --- |
| [`training_set/`](processed/training_set/) | 2010–2017 | Fit models and estimate the correlation screen. |
| [`validating_set/`](processed/validating_set/) | 2018–2021 | Select penalties, tree settings, and stopping rounds. |
| [`testing_set/`](processed/testing_set/) | 2022–2025 | Evaluate forecasts on later dates. |

Each split contains a `combined_returns.csv`. The other CSVs in [`processed/`](processed/) are per-series transformations. See the report for the full variable definitions and the interpretation of shared date labels.

The processed column `target_return` records the log return to the next available gold observation. The models convert positive values to the up class and group zero and negative values as down or flat. The report renderer reads the three packaged splits directly.
