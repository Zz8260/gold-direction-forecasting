# Offline tests

These tests exercise the downloader parsers, date and value validation, raw snapshot handling, and history extension. Tests use fixtures and temporary directories.

Install `requests` in the Python environment and run from the project root.

```sh
python3.12 -m pip install requests
python3.12 -m unittest discover -s tests -v
```
