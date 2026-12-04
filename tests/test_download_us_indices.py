"""Test the US index downloader with mocked responses."""

import importlib.util
import json
from datetime import date
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch


script = Path(__file__).resolve().parents[1] / "data" / "data_capture" / "download_functions.py"
spec = importlib.util.spec_from_file_location("market_downloader", script)
downloader = importlib.util.module_from_spec(spec)
spec.loader.exec_module(downloader)

BODY = (
    b"observation_date,VIXCLS,NASDAQ100,SP500\n"
    b"2019-12-31,13.78,8733.070,3230.78\n"
    b"2020-01-01,,.,\n"
    b"2020-01-02,12.47,8872.220,3257.85\n"
    b"2020-01-03,14.02,8793.900,3234.85\n"
    b"2026-01-02,14.51,25206.170,6858.47\n"
)


class USIndicesTests(unittest.TestCase):
    def test_dates_are_filtered_and_missing_markers_preserved(self):
        rows, summary = downloader._parse_us_indices_csv(
            BODY, date(2020, 1, 1), date(2020, 1, 3))
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0]["NASDAQ100"], ".")
        self.assertEqual(rows[1]["NASDAQ100"], "8872.220")
        self.assertEqual(summary["SP500"]["valid_observations"], 2)
        self.assertEqual(summary["SP500"]["missing_observations"], 1)

    def test_api_call_and_saved_artifacts(self):
        response = Mock(content=BODY)
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(downloader.requests, "get", return_value=response) as get:
                paths = downloader.download_us_indices("2020-01-01", "2020-01-03", directory)
            get.assert_called_once()
            self.assertEqual(get.call_args.kwargs["params"]["id"], "VIXCLS,NASDAQ100,SP500")
            response.raise_for_status.assert_called_once()
            self.assertEqual(paths[0].read_bytes(), BODY)
            self.assertNotIn("2019-12-31", paths[1].read_text())
            metadata = json.loads(paths[2].read_text())
            self.assertEqual(metadata["validation_status"], "passed")
            self.assertEqual(metadata["series"]["VIXCLS"]["valid_observations"], 2)
            self.assertNotIn("GOLD_API_KEY", paths[2].read_text())

    def test_invalid_response_is_preserved_without_a_data_csv(self):
        response = Mock(content=b"<html>Service unavailable</html>")
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(downloader.requests, "get", return_value=response):
                with self.assertRaisesRegex(ValueError, "CSV columns"):
                    downloader.download_us_indices("2020-01-01", "2020-01-03", directory)
            files = list(Path(directory).iterdir())
            self.assertEqual(len(files), 2)
            self.assertEqual(len(list(Path(directory).glob("*_response.csv"))), 1)
            metadata = json.loads(next(Path(directory).glob("*_metadata.json")).read_text())
            self.assertEqual(metadata["validation_status"], "failed")

    def test_partial_coverage_is_flagged(self):
        _, summary = downloader._parse_us_indices_csv(
            BODY, date(2005, 1, 1), date(2020, 1, 3))
        self.assertTrue(summary["SP500"]["coverage_warning"])

    def test_duplicate_dates_and_bad_prices_are_rejected(self):
        header = b"observation_date,VIXCLS,NASDAQ100,SP500\n"
        for rows in (
            b"2020-01-02,12.47,8872.220,3257.85\n2020-01-02,12.47,8872.220,3257.85\n",
            b"2020-01-02,12.47,NaN,3257.85\n",
        ):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                downloader._parse_us_indices_csv(
                    header + rows, date(2020, 1, 1), date(2020, 1, 3))


if __name__ == "__main__":
    unittest.main()
