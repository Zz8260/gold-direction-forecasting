# Research report and model pipeline

- [`report.Rmd`](report.Rmd) documents the data, descriptive statistics, model design, and results.
- [`render_report.R`](render_report.R) renders the report and runs the Python model pipeline as part of the build.
- [`report_models.py`](report_models.py) fits and evaluates the models using the prepared training, validation, and test files.
- [`global_indices.py`](global_indices.py) defines the features and the training-only correlation screen.
- [`report_outputs/`](report_outputs/) contains the generated metrics, predictions, coefficients, tuning results, and model artifacts consumed by the report.

Build the report from the project root following the [setup instructions](../README.md#reproduce-the-report). Set `REPORT_PYTHON` to select a different Python executable. Open or download [`report.html`](report.html) for the rendered report with embedded figures.
