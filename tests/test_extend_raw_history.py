"""Test that backfilling preserves the raw CSV format and original observations."""
import copy
import io
import importlib.util
import json
from pathlib import Path
import sys
import unittest
from zipfile import ZipFile

capture = Path(__file__).resolve().parents[1] / "data" / "data_capture"
sys.path.insert(0, str(capture))
spec = importlib.util.spec_from_file_location("extend_raw_history", capture / "extend_raw_history.py")
extension = importlib.util.module_from_spec(spec)
spec.loader.exec_module(extension)


class ExtensionTests(unittest.TestCase):
    history = {"2010-01-04": "1.2300", "2010-01-05": None, "2019-12-31": "2.4500"}

    def test_original_bytes_headers_dates_and_missing_markers_are_preserved(self):
        original = b"day,VIX\r\n2020-01-01,.\r\n2020-01-02,12.3400\r\n2025-12-31,\r\n"
        body, rows, added = extension.prepare_extension(original, self.history, "vix")
        self.assertTrue(body.startswith(b"day,VIX\r\n2010-01-04,1.2300\r\n2010-01-05,\r\n"))
        self.assertTrue(body.endswith(original.split(b"\n", 1)[1]))
        self.assertEqual(extension.parse_csv(body)[1][added:], extension.parse_csv(original)[1])
        self.assertEqual(added, 3)

    def test_gold_keeps_timestamp_and_six_decimal_format(self):
        original = b"day,avg_price\r\n2020-01-01 00:00:00,1517.180000\r\n"
        body, _, _ = extension.prepare_extension(original, self.history, "gold")
        self.assertIn(b"2010-01-04 00:00:00,1.230000\r\n", body)
        self.assertTrue(body.endswith(b"2020-01-01 00:00:00,1517.180000\r\n"))

    def test_partial_decade_and_duplicate_original_dates_are_rejected(self):
        original = b"day,VIX\r\n2020-01-02,12\r\n"
        with self.assertRaises(ValueError):
            extension.prepare_extension(original, {"2015-01-02": "3"}, "vix")
        with self.assertRaises(ValueError):
            extension.prepare_extension(original + b"2020-01-02,13\r\n", self.history, "vix")

    def test_json_schema_and_original_metadata_are_preserved(self):
        path = capture.parent / "raw" / "vix_raw.json"
        meta = json.loads(path.read_text())
        original_meta = copy.deepcopy(meta)
        body, rows, _ = extension.prepare_extension(b"day,VIX\r\n2020-01-02,12.00\r\n", self.history, "vix")
        updated = extension.update_metadata(meta, rows, body, "reports/test.json", "vix")
        self.assertEqual(meta, original_meta)
        self.assertEqual(list(updated), list(meta))
        self.assertEqual(updated["source_details"], meta["source_details"])
        self.assertEqual(updated["columns"], meta["columns"])
        self.assertEqual(updated["rows"], 4)
        self.assertEqual(updated["missing_observations"], 1)

    def test_fred_zip_separate_frequencies_keep_precision_and_filter_dates(self):
        buffer = io.BytesIO()
        with ZipFile(buffer, "w") as archive:
            archive.writestr("daily.csv", "observation_date,DGS2\n2009-12-31,1.23\n2010-01-01,.\n2010-01-04,1.230\n2020-01-01,2.34\n")
            archive.writestr("daily_close.csv", "observation_date,VIXCLS\n2010-01-04,20.040\n")
        history = extension.parse_fred_history(buffer.getvalue(), {"dgs2": "DGS2", "vix": "VIXCLS"})
        self.assertEqual(history["dgs2"], {"2010-01-01": None, "2010-01-04": "1.230"})
        self.assertEqual(history["vix"], {"2010-01-04": "20.040"})

    def test_csi300_alternative_validates_identity_and_uses_close(self):
        payload = {"code": 0, "data": {"sh000300": {
            "qt": {"sh000300": ["1", "\u6caa\u6df1300", "000300"]},
            "day": [["2010-01-04", "3600.00", "3535.23", "3700.00", "3500.00"]]}}}
        self.assertEqual(extension.parse_csi300_tencent(json.dumps(payload)), {"2010-01-04": "3535.23"})
        payload["data"]["sh000300"]["qt"]["sh000300"][1] = "\u4e0a\u8bc1\u6307\u6570"
        with self.assertRaises(ValueError):
            extension.parse_csi300_tencent(json.dumps(payload))


if __name__ == "__main__":
    unittest.main()
