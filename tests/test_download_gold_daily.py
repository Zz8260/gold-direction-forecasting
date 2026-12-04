"""Test the gold downloader with offline fixtures and temporary output directories."""

import csv
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest


script = Path(__file__).resolve().parents[1] / "data" / "data_capture" / "download_functions.py"
spec = importlib.util.spec_from_file_location("gold_downloader", script)
downloader = importlib.util.module_from_spec(spec)
spec.loader.exec_module(downloader)


class DailyGoldDateTests(unittest.TestCase):
    def test_supported_date_formats(self):
        for value in (
            "2020-01-01",
            "2020-01-01 00:00:00",
            "2020-01-01T00:00:00Z",
            "2020-01-01T08:00:00+08:00",
        ):
            with self.subTest(value=value):
                self.assertEqual(downloader.parse_api_day(value).isoformat(), "2020-01-01")

    def test_timestamp_response_saved_without_changing_raw_values(self):
        rows = [
            {"day": "2020-01-01 00:00:00", "avg_price": 1520.25},
            {"day": "2020-01-02 00:00:00", "avg_price": 1530.5},
        ]
        body = json.dumps(rows).encode("utf-8")
        with tempfile.TemporaryDirectory() as directory:
            paths = downloader.save_gold_data(rows, body, {}, directory)
            self.assertEqual(paths[0].read_bytes(), body)
            with paths[1].open(newline="", encoding="utf-8") as file:
                saved = list(csv.DictReader(file))
            self.assertEqual(saved[0]["day"], rows[0]["day"])
            self.assertEqual(float(saved[0]["avg_price"]), rows[0]["avg_price"])
            metadata = json.loads(paths[2].read_text(encoding="utf-8"))
            self.assertEqual(metadata["actual_start"], "2020-01-01")
            self.assertEqual(metadata["actual_end"], "2020-01-02")

    def test_same_day_in_different_formats_is_rejected(self):
        rows = [
            {"day": "2020-01-01", "avg_price": 1520.25},
            {"day": "2020-01-01 00:00:00", "avg_price": 1530.5},
        ]
        with tempfile.TemporaryDirectory() as directory:
            body = json.dumps(rows).encode()
            with self.assertRaisesRegex(ValueError, "duplicate"):
                downloader.save_gold_data(rows, body, {}, directory)
            root = Path(directory)
            self.assertEqual(list(root.glob("*.csv")), [])
            raw_path = next(p for p in root.glob("*.json") if not p.name.endswith("_metadata.json"))
            self.assertEqual(raw_path.read_bytes(), body)
            metadata_path = next(root.glob("*_metadata.json"))
            self.assertEqual(json.loads(metadata_path.read_text())["validation_status"], "failed")

    def test_numeric_string_price_is_saved_unchanged(self):
        rows = [{"day": "2020-01-01 00:00:00", "avg_price": "1520.2500000000001"}]
        body = json.dumps(rows).encode()
        with tempfile.TemporaryDirectory() as directory:
            paths = downloader.save_gold_data(rows, body, {}, directory)
            self.assertEqual(paths[0].read_bytes(), body)
            with paths[1].open(newline="", encoding="utf-8") as file:
                saved = list(csv.DictReader(file))
            self.assertEqual(saved[0]["avg_price"], rows[0]["avg_price"])

    def test_invalid_price_reports_record_and_preserves_raw(self):
        for price in (None, True, "", "NaN", "Infinity", "-1", 0, "not a price"):
            with self.subTest(price=price), tempfile.TemporaryDirectory() as directory:
                rows = [{"day": "2020-01-01 00:00:00", "avg_price": price}]
                body = json.dumps(rows).encode()
                with self.assertRaisesRegex(ValueError, "Row 1.*avg_price"):
                    downloader.save_gold_data(rows, body, {}, directory)
                root = Path(directory)
                self.assertEqual(list(root.glob("*.csv")), [])
                raw_path = next(p for p in root.glob("*.json") if not p.name.endswith("_metadata.json"))
                self.assertEqual(raw_path.read_bytes(), body)

    def test_repeat_download_does_not_overwrite_existing_files(self):
        rows = [{"day": "2020-01-01", "avg_price": "1520.25"}]
        body = json.dumps(rows).encode()
        with tempfile.TemporaryDirectory() as directory:
            first = downloader.save_gold_data(rows, body, {}, directory)
            contents = {path: path.read_bytes() for path in first}
            second = downloader.save_gold_data(rows, body, {}, directory)
            self.assertTrue(set(first).isdisjoint(second))
            self.assertEqual(contents, {path: path.read_bytes() for path in first})


if __name__ == "__main__":
    unittest.main()
