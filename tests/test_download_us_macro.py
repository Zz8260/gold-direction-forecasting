"""Test the dollar index and Treasury yield download with mocked responses."""

import csv
import importlib.util
import json
from datetime import date, datetime, timezone
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

path = Path(__file__).resolve().parents[1] / "data" / "data_capture" / "download_functions.py"
spec = importlib.util.spec_from_file_location("macro_downloader", path)
downloader = importlib.util.module_from_spec(spec)
spec.loader.exec_module(downloader)

YIELDS = (b"observation_date,DGS2,DGS10\n2019-12-31,1.58,1.92\n"
          b"2020-01-01,,.\n2020-01-02,1.580,1.880\n2020-01-03,0.00,-0.10\n")
DXY = json.dumps({"chart": {"error": None, "result": [{
    "meta": {"symbol": "DX-Y.NYB", "instrumentType": "INDEX", "currency": "USD",
             "exchangeTimezoneName": "America/New_York"},
    "timestamp": [int(datetime(2020, 1, 2, 5, tzinfo=timezone.utc).timestamp())],
    "indicators": {"quote": [{"close": [96.85]}]},
}]}}).encode()


class MacroTests(unittest.TestCase):
    def test_yields_keep_percent_scale_zero_negative_and_missing(self):
        rows = downloader._parse_treasury_csv(YIELDS, date(2020, 1, 1), date(2020, 1, 3))
        self.assertEqual(rows["DGS2"]["2020-01-02"], "1.580")
        self.assertEqual(rows["DGS2"]["2020-01-03"], "0.00")
        self.assertEqual(rows["DGS10"]["2020-01-03"], "-0.10")
        self.assertIsNone(rows["DGS10"]["2020-01-01"])
        self.assertNotIn("2019-12-31", rows["DGS2"])

    def test_success_writes_only_csv_and_description_json(self):
        responses = [Mock(content=DXY, status_code=200), Mock(content=YIELDS, status_code=200)]
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(downloader.requests, "get", side_effect=responses) as get:
                paths = downloader.download_us_macro("2020-01-01", "2020-01-03", directory)
            self.assertEqual(get.call_count, 2)
            self.assertEqual(set(Path(directory).iterdir()), set(paths))
            with paths[0].open(newline="", encoding="utf-8") as file:
                rows = list(csv.DictReader(file))
            self.assertEqual(rows[1]["DXY"], "96.85")
            self.assertEqual(rows[1]["DGS2"], "1.580")
            self.assertEqual(rows[2]["DXY"], "")
            metadata = json.loads(paths[1].read_text())
            self.assertEqual(metadata["validation_status"], "passed")
            self.assertEqual(metadata["all_series_missing_rows"], 1)
            self.assertFalse(metadata["raw_responses_retained"])

    def test_bad_yields_reject_nonfinite_or_duplicate_data(self):
        for body in (
            b"observation_date,DGS2,DGS10\n2020-01-02,NaN,1.88\n",
            b"observation_date,DGS2,DGS10\n2020-01-02,1.58,1.88\n2020-01-02,1.58,1.88\n",
        ):
            with self.subTest(body=body), self.assertRaises(ValueError):
                downloader._parse_treasury_csv(body, date(2020, 1, 1), date(2020, 1, 3))

    def test_failed_source_creates_diagnostic_json_without_csv(self):
        responses = [Mock(content=DXY, status_code=200), Mock(content=b"bad response", status_code=200)]
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(downloader.requests, "get", side_effect=responses):
                with self.assertRaises(RuntimeError):
                    downloader.download_us_macro("2020-01-01", "2020-01-03", directory)
            self.assertEqual(list(Path(directory).glob("*.csv")), [])
            metadata = json.loads(next(Path(directory).glob("*.json")).read_text())
            self.assertEqual(metadata["validation_status"], "failed")


if __name__ == "__main__":
    unittest.main()
