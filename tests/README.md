# Offline tests

These tests exercise the downloader parsers, date and value validation, raw snapshot handling, and history extension. Tests use fixtures and temporary directories.

Install `requests` in the Python environment and run from the project root.

```sh
python3.12 -m pip install requests
python3.12 -m unittest discover -s tests -v
```

To run only the backfill and record-preservation tests, narrow discovery to the history extension module.

```sh
python3.12 -m unittest discover -s tests -p 'test_extend_raw_history.py' -v
```
