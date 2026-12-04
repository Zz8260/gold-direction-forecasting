# Research report and model pipeline

- [`report.Rmd`](report.Rmd) documents the data, descriptive statistics, model design, and results.
- [`render_report.R`](render_report.R) renders the report and runs the Python model pipeline as part of the build.
- [`report_models.py`](report_models.py) fits and evaluates the models using the prepared training, validation, and test files.
- [`global_indices.py`](global_indices.py) defines the features and the training-only correlation screen.
- [`report_outputs/`](report_outputs/) contains the generated metrics, predictions, coefficients, tuning results, and model artifacts consumed by the report.

Build the report from the project root following the [setup instructions](../README.md#reproduce-the-report). Set `REPORT_PYTHON` to select a different Python executable. Open or download [`report.html`](report.html) for the rendered report with embedded figures.

## Read the evaluation tables

Start with [`metrics.csv`](report_outputs/metrics.csv) for accuracy, balanced accuracy, and log loss by model and split. [`confusion_counts.csv`](report_outputs/confusion_counts.csv) shows the four counts behind the direction scores. Use [`selected_C.csv`](report_outputs/selected_C.csv) and [`validation_xgb_trials.csv`](report_outputs/validation_xgb_trials.csv) to trace the model settings selected on validation data.
