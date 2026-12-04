# Data history audit

The JSON files in this folder document the extension of the market series to 2010. Each `history_extension_*.json` records the outcome of a run, including the providers used, added observations, overlap checks, and any data that could not be retrieved or validated. [`raw_history_extension_verification.json`](raw_history_extension_verification.json) summarizes the final coverage and checks on the existing records.

These files describe the acquisition history. The [research report](../R/report.html) contains the model analysis and evaluation.

For an individual series, use `source_report` in the final verification file to identify its acquisition record. The `original_records_byte_preserved` field records the check on pre-extension observations. The `new_csv_sha256` value identifies the resulting CSV.
