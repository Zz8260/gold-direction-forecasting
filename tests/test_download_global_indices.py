"""Test the international index downloader using mocked responses and temporary directories."""

import csv
import importlib.util
import json
from datetime import date, datetime, timezone
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

script = Path(__file__).resolve().parents[1] / "data" / "data_capture" / "download_functions.py"
spec = importlib.util.spec_from_file_location("global_downloader", script)
downloader = importlib.util.module_from_spec(spec)
spec.loader.exec_module(downloader)


def yahoo_body(code, dates=None, closes=None):
    config = downloader.GLOBAL_INDEX_SERIES[code]
    dates = dates or [int(datetime(2020, 1, 2, tzinfo=timezone.utc).timestamp())]
    return json.dumps({"chart": {"error": None, "result": [{
        "meta": {"symbol": config["symbol"], "instrumentType": "INDEX",
                 "currency": config["currency"], "exchangeTimezoneName": config["timezone"]},
        "timestamp": dates,
        "indicators": {"quote": [{"close": closes if closes is not None else [123.456]}],
                       "adjclose": [{"adjclose": [999]}]},
    }]}}).encode()


CSI_BODY = json.dumps({"rc": 0, "data": {"code": "000300", "name": "\u6caa\u6df1300", "market": 1,
    "klines": ["2020-01-02,4121.35,4152.24,4172.66,4121.35,182116772"]}}).encode()


class GlobalIndicesTests(unittest.TestCase):
    def test_asian_day_is_local_not_utc_and_close_is_unadjusted(self):
        timestamp = int(datetime(2020, 1, 1, 16, 30, tzinfo=timezone.utc).timestamp())
        rows = downloader._parse_yahoo_index(
            yahoo_body("HSI", [timestamp]), downloader.GLOBAL_INDEX_SERIES["HSI"],
            date(2020, 1, 2), date(2020, 1, 2))
        self.assertEqual(list(rows), ["2020-01-02"])
        self.assertEqual(str(rows["2020-01-02"]), "123.456")

    def test_european_day_uses_historical_dst(self):
        stamps = [int(datetime(2020, 3, 27, 23, tzinfo=timezone.utc).timestamp()),
                  int(datetime(2020, 3, 30, 22, tzinfo=timezone.utc).timestamp())]
        rows = downloader._parse_yahoo_index(
            yahoo_body("STOXX600", stamps, [100, 101]), downloader.GLOBAL_INDEX_SERIES["STOXX600"],
            date(2020, 3, 1), date(2020, 3, 31))
        self.assertEqual(list(rows), ["2020-03-28", "2020-03-31"])

    def test_yahoo_identity_and_timestamp_lengths_are_checked(self):
        for change in ("type", "length"):
            body = json.loads(yahoo_body("HSI"))
            result = body["chart"]["result"][0]
            if change == "type":
                result["meta"]["instrumentType"] = "ETF"
            else:
                result["timestamp"] = []
            with self.subTest(change=change), self.assertRaises(ValueError):
                downloader._parse_yahoo_index(json.dumps(body).encode(),
                    downloader.GLOBAL_INDEX_SERIES["HSI"], date(2020, 1, 1), date(2020, 1, 3))

    def test_csi300_close_is_third_field_and_original_precision_is_kept(self):
        rows = downloader._parse_csi300_eastmoney(CSI_BODY, date(2020, 1, 1), date(2020, 1, 3))
        self.assertEqual(rows["2020-01-02"], "4152.24")

    def test_null_yahoo_close_is_preserved(self):
        rows = downloader._parse_yahoo_index(yahoo_body("HSI", closes=[None]),
            downloader.GLOBAL_INDEX_SERIES["HSI"], date(2020, 1, 1), date(2020, 1, 3))
        self.assertIsNone(rows["2020-01-02"])

    def test_full_download_retains_responses_and_outer_joins_without_fill(self):
        next_day = int(datetime(2020, 1, 3, tzinfo=timezone.utc).timestamp())
        bodies = [yahoo_body("HSI"), CSI_BODY,
                  yahoo_body("NIKKEI225", [next_day]), yahoo_body("STOXX600")]
        responses = [Mock(content=body, status_code=200) for body in bodies]
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(downloader.requests, "get", side_effect=responses) as get:
                paths = downloader.download_global_indices("2020-01-01", "2020-01-03", directory)
            self.assertEqual(get.call_count, 4)
            self.assertEqual([path.read_bytes() for path in paths[:4]], bodies)
            with paths[-2].open(newline="", encoding="utf-8") as file:
                rows = list(csv.DictReader(file))
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[0]["NIKKEI225"], "")
            self.assertEqual(rows[1]["HSI"], "")
            self.assertEqual(rows[0]["CSI300"], "4152.24")
            self.assertEqual(json.loads(paths[-1].read_text())["validation_status"], "passed")

    def test_one_failed_market_does_not_produce_complete_looking_csv(self):
        bad_csi = json.dumps({"rc": 0, "data": None}).encode()
        bodies = [yahoo_body("HSI"), bad_csi, yahoo_body("NIKKEI225"), yahoo_body("STOXX600")]
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(downloader.requests, "get", side_effect=[
                    Mock(content=body, status_code=200) for body in bodies]):
                with self.assertRaisesRegex(RuntimeError, "CSI300"):
                    downloader.download_global_indices("2020-01-01", "2020-01-03", directory)
            root = Path(directory)
            self.assertEqual(list(root.glob("*.csv")), [])
            metadata = json.loads(next(root.glob("*_metadata.json")).read_text())
            self.assertEqual(metadata["validation_status"], "failed")
            self.assertEqual(metadata["series"]["STOXX600"]["validation_status"], "passed")

    def test_transient_connection_failure_retries_once(self):
        replies = [Mock(content=yahoo_body("HSI"), status_code=200),
                   downloader.requests.ConnectionError("temporary disconnect"),
                   Mock(content=CSI_BODY, status_code=200),
                   Mock(content=yahoo_body("NIKKEI225"), status_code=200),
                   Mock(content=yahoo_body("STOXX600"), status_code=200)]
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(downloader.requests, "get", side_effect=replies) as get, \
                    patch.object(downloader, "sleep"):
                paths = downloader.download_global_indices("2020-01-01", "2020-01-03", directory)
            self.assertEqual(get.call_count, 5)
            metadata = json.loads(paths[-1].read_text())
            self.assertEqual(metadata["series"]["CSI300"]["request_attempts"], 2)

    def test_cached_csi300_is_validated_and_not_requested_again(self):
        with tempfile.TemporaryDirectory() as directory:
            cached = Path(directory) / "previous_response.json"
            cached.write_bytes(CSI_BODY)
            replies = [Mock(content=yahoo_body(code), status_code=200)
                       for code in ("HSI", "NIKKEI225", "STOXX600")]
            with patch.object(downloader.requests, "get", side_effect=replies) as get:
                paths = downloader.download_global_indices("2020-01-01", "2020-01-03",
                    directory, csi300_response=cached)
            self.assertEqual(get.call_count, 3)
            self.assertEqual(paths[1].read_bytes(), CSI_BODY)
            info = json.loads(paths[-1].read_text())["series"]["CSI300"]
            self.assertEqual(info["request_attempts"], 0)
            self.assertEqual(info["load_method"], "previously_downloaded_response")


if __name__ == "__main__":
    unittest.main()
