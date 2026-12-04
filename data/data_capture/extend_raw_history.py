"""Prepend 2010–2019 observations to the existing raw CSVs while retaining their format and original rows.

Run from the project root with python3 data/data_capture/extend_raw_history.py.
Set GOLD_API_KEY for gold downloads. Use --only gold to extend just the gold series.
Original files and API responses are archived under data/archive/. Results go to reports/.
"""

import argparse
import copy
import csv
import hashlib
import io
import json
import os
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
import shutil
import tempfile
from time import sleep
from urllib.parse import quote
from uuid import uuid4
from zoneinfo import ZoneInfo
from zipfile import ZipFile

import requests

from download_functions import GLOBAL_INDEX_SERIES, US_MACRO_DXY, _parse_yahoo_index, _parse_csi300_eastmoney

START, END = date(2010, 1, 1), date(2019, 12, 31)
NAMES = ("gold", "hsi", "csi300", "nikkei225", "stoxx600", "vix", "nasdaq100", "sp500", "dxy", "dgs2", "dgs10")
FRED_CODES = {"vix": "VIXCLS", "nasdaq100": "NASDAQ100", "dgs2": "DGS2", "dgs10": "DGS10"}
YAHOO_SPECS = {name.lower(): spec for name, spec in GLOBAL_INDEX_SERIES.items() if name != "CSI300"}
YAHOO_SPECS["dxy"] = US_MACRO_DXY
YAHOO_SPECS["sp500"] = {"symbol": "^GSPC", "currency": "USD", "timezone": "America/New_York"}


def digest(content):
    return hashlib.sha256(content).hexdigest()


def parse_csv(content):
    reader = csv.DictReader(io.StringIO(content.decode("utf-8-sig")))
    return reader.fieldnames, list(reader)


def parse_fred_history(body, codes):
    """FRED can return a ZIP of separate tables when requested series have different daily frequencies."""
    if body.startswith(b"PK\x03\x04"):
        with ZipFile(io.BytesIO(body)) as archive:
            tables = [parse_csv(archive.read(name)) for name in archive.namelist() if name.endswith(".csv")]
    else:
        tables = [parse_csv(body)]
    result = {}
    for name, code in codes.items():
        matches = [(fields, rows) for fields, rows in tables if fields and code in fields]
        if len(matches) != 1 or matches[0][0][0] != "observation_date":
            raise ValueError(f"FRED series {code} is missing or duplicated.")
        rows = matches[0][1]
        days = [row["observation_date"] for row in rows]
        if days != sorted(set(days)):
            raise ValueError(f"FRED series {code} contains duplicate or out-of-order dates.")
        result[name] = {row["observation_date"]: (None if row[code] in ("", ".") else row[code])
                        for row in rows if START.isoformat() <= row["observation_date"] <= END.isoformat()}
    return result


def parse_csi300_tencent(body):
    payload = json.loads(body)
    if payload.get("code") != 0:
        raise ValueError("Tencent returned an invalid CSI 300 response status.")
    data = payload["data"]["sh000300"]
    quote_data = data["qt"]["sh000300"]
    if quote_data[1:3] != ["\u6caa\u6df1300", "000300"] or not data.get("day"):
        raise ValueError("Tencent did not return the expected unadjusted CSI 300 daily series.")
    rows = data["day"]
    days = [row[0] for row in rows]
    for day in days:
        date.fromisoformat(day)
    if days != sorted(set(days)):
        raise ValueError("The Tencent CSI 300 observations contain duplicate or out-of-order dates.")
    return {row[0]: row[2] for row in rows}


def fetch_csi300_tencent(cache, old_bytes, failure):
    history, sources = {}, []
    # Request two years per page, under the 640-row limit. Use 2020 to verify the overlap.
    for year in (2011, 2013, 2015, 2017, 2019, 2020):
        params = {"param": f"sh000300,day,{year-1}-01-01,{year}-12-31,640,"}
        body, source = fetch("https://proxy.finance.qq.com/ifzqgtimg/appstock/app/newfqkline/get", params, cache)
        values = parse_csi300_tencent(body)
        for day, value in values.items():
            if day in history and history[day] != value:
                raise ValueError("Overlapping Tencent pages contain conflicting records.")
            history[day] = value
        sources.append(source)
    fields, old_rows = parse_csv(old_bytes)
    overlap = [(row[fields[0]], row[fields[1]]) for row in old_rows
               if row[fields[0]] in history and row[fields[1]] not in ("", ".", "NA")]
    differences = [abs(Decimal(value)-Decimal(history[day])) for day, value in overlap]
    if len(overlap) < 100 or max(differences) > Decimal("0.011"):
        raise ValueError("The Tencent and Eastmoney CSI 300 overlap check failed.")
    return history, {"provider": "Tencent Finance", "symbol": "sh000300", "timezone": "Asia/Shanghai",
        "price_field": "day[2], unadjusted index close", "pages": sources, "eastmoney_connection_failure": failure,
        "overlap_validation": {"observations": len(overlap), "maximum_absolute_difference": str(max(differences))}}


def fetch(url, params, cache, browser=False, api_key=None):
    identity = digest(json.dumps([url, params], sort_keys=True).encode())
    path = cache / f"{identity}.response"
    info = {"url": url, "parameters": params, "response_file": str(path)}
    if path.exists():
        body = path.read_bytes()
        info.update(load_method="cached_response", sha256=digest(body))
        return body, info
    headers = {"User-Agent": "Mozilla/5.0"} if browser else {}
    if api_key:
        headers["x-api-key"] = api_key
    for attempt in range(2):
        try:
            response = requests.get(url, params=params, headers=headers, timeout=(15, 60))
            response.raise_for_status()
            break
        except (requests.ConnectionError, requests.Timeout):
            if attempt:
                raise
            sleep(1)
    path.write_bytes(response.content)
    info.update(load_method="http_request", retrieved_at_utc=datetime.now(timezone.utc).isoformat(),
                sha256=digest(response.content), http_status=response.status_code)
    return response.content, info


def prepare_extension(old_bytes, rows_by_date, name):
    """Insert earlier observations below the header and preserve the original CSV body byte for byte."""
    columns, old_rows = parse_csv(old_bytes)
    if len(columns) != 2 or not old_rows:
        raise ValueError("The existing CSV must have date and value columns and at least one observation.")
    old_dates = [date.fromisoformat(row[columns[0]][:10]) for row in old_rows]
    if len(set(old_dates)) != len(old_dates) or old_dates != sorted(old_dates):
        raise ValueError("The original dates are duplicated or out of order.")
    if min(old_dates) < date(2020, 1, 1):
        raise ValueError("Earlier observations are already present. Check the existing coverage before backfilling.")
    dates = sorted(day for day in rows_by_date if START.isoformat() <= day <= END.isoformat())
    valid = [day for day in dates if rows_by_date[day] is not None]
    if not valid or date.fromisoformat(valid[0]) > date(2010, 1, 15) or date.fromisoformat(valid[-1]) < date(2019, 12, 15):
        raise ValueError("The source does not cover the full 2010–2019 period.")
    output = io.StringIO(newline="")
    newline = "\r\n" if b"\r\n" in old_bytes else "\n"
    writer = csv.writer(output, lineterminator=newline)
    for day in dates:
        value = rows_by_date[day]
        date_text = day + " 00:00:00" if len(old_rows[0][columns[0]]) == 19 else day
        if value is None:
            value = ""
        elif name == "sp500":
            # Store the matching Yahoo price index to the two decimal places used by FRED.
            value = format(Decimal(str(value)), ".2f")
        elif name == "gold":
            value = format(Decimal(str(value)), ".6f")
        writer.writerow([date_text, value])
    first_end = old_bytes.index(b"\n") + 1
    header, old_body = old_bytes[:first_end], old_bytes[first_end:]
    new_bytes = header + output.getvalue().encode("utf-8") + old_body
    new_columns, combined = parse_csv(new_bytes)
    assert new_columns == columns and combined[len(dates):] == old_rows
    assert new_bytes.endswith(old_body)
    assert all(date.fromisoformat(row[columns[0]][:10]) < min(old_dates) for row in combined[:len(dates)])
    return new_bytes, combined, len(dates)


def update_metadata(old, rows, csv_bytes, report_path, name):
    meta = copy.deepcopy(old)
    fields = list(rows[0])
    valid = [row for row in rows if row[fields[1]] not in ("", ".", "NA")]
    meta.update(rows=len(rows), valid_observations=len(valid), missing_observations=len(rows)-len(valid),
                first_valid_date=valid[0][fields[0]], last_valid_date=valid[-1][fields[0]], csv_sha256=digest(csv_bytes))
    meta["description_zh"] += f" Coverage extends to 2010–2025. See {report_path} for the 2010–2019 sources, raw responses, and checks. The source_details field describes the original download."
    if name == "sp500":
        meta["description_zh"] += " Earlier S&P 500 prices use FRED where available and Yahoo Finance ^GSPC for earlier dates, to two decimal places. The audit compares both providers."
    elif name == "csi300":
        meta["description_zh"] += " When Eastmoney was unavailable, unadjusted Tencent sh000300 quotes were checked against the 2020 overlap. See the audit for the acquisition details."
    assert list(meta) == list(old), "The metadata must retain its top-level fields."
    return meta


def extend_history(only=None, response_cache=None):
    data_dir = Path(__file__).resolve().parents[1]
    root, raw = data_dir.parent, data_dir / "raw"
    names = only or list(NAMES)
    started = datetime.now(timezone.utc)
    stem = f"history_extension_{started:%Y%m%dT%H%M%SZ}_{uuid4().hex}"
    archive = data_dir / "archive" / stem
    cache = Path(response_cache).resolve() if response_cache else archive / "responses"
    archive.mkdir(parents=True)
    cache.mkdir(parents=True, exist_ok=True)
    reports = root / "reports"
    reports.mkdir(exist_ok=True)
    report_path = reports / f"{stem}.json"
    report = {"requested_start": "2010-01-01", "requested_end": "2025-12-31",
              "preservation": "Only prepend 2010–2019; existing CSV header and body remain byte-for-byte intact. JSON field names and nesting preserved.",
              "archive": str(archive), "series": {}, "paid_api_cost": 0}
    # Back up each source file before extending its history.
    originals = {}
    for name in names:
        path, meta_path = raw / f"{name}_raw.csv", raw / f"{name}_raw.json"
        body = path.read_bytes()
        columns, rows = parse_csv(body)
        if min(row[columns[0]][:10] for row in rows) < "2020-01-01":
            valid = [row for row in rows if row[columns[1]] not in ("", ".", "NA")]
            if valid and valid[0][columns[0]][:10] <= "2010-01-15":
                report["series"][name] = {"status": "already_contains_requested_history", "rows": len(rows)}
            else:
                report["series"][name] = {"status": "not_extended", "reason": "Some earlier records are present, but coverage starts after 2010 and requires a separate merge."}
            continue
        originals[name] = (body, meta_path.read_bytes())
        shutil.copyfile(path, archive / path.name)
        shutil.copyfile(meta_path, archive / meta_path.name)
    fred = None
    fred_error = None
    if any(name in originals for name in (*FRED_CODES, "sp500")):
        try:
            fred_codes = {**FRED_CODES, "sp500_check": "SP500"}
            body, info = fetch("https://fred.stlouisfed.org/graph/fredgraph.csv",
                {"id": ",".join(fred_codes.values()), "cosd": "2010-01-01", "coed": "2019-12-31"}, cache)
            fred = (parse_fred_history(body, fred_codes), info)
        except (requests.RequestException, ValueError) as error:
            fred_error = str(error)
    for name, (old_bytes, old_meta_bytes) in originals.items():
        try:
            if name in FRED_CODES:
                if fred is None:
                    raise ValueError(f"FRED request failed: {fred_error}")
                history, source_info = fred[0][name], fred[1]
            elif name in YAHOO_SPECS:
                spec = YAHOO_SPECS[name]
                tz = ZoneInfo(spec["timezone"])
                params = {"period1": int(datetime(2010, 1, 1, tzinfo=tz).timestamp()),
                          "period2": int(datetime(2020, 1, 1, tzinfo=tz).timestamp()), "interval": "1d", "events": "history"}
                body, source_info = fetch("https://query1.finance.yahoo.com/v8/finance/chart/" + quote(spec["symbol"], safe=""), params, cache, browser=True)
                history = _parse_yahoo_index(body, spec, START, END)
                source_info.update(provider="Yahoo Finance", symbol=spec["symbol"], timezone=spec["timezone"])
                if name == "sp500":
                    if fred is None:
                        raise ValueError(f"The S&P 500 provider-overlap check requires FRED: {fred_error}")
                    reference = fred[0]["sp500_check"]
                    overlaps = [day for day, value in reference.items()
                                if value is not None and history.get(day) is not None]
                    differences = [abs(Decimal(reference[day])-Decimal(str(history[day]))) for day in overlaps]
                    mismatches = [{"day": day, "FRED": reference[day], "Yahoo": str(history[day])}
                                  for day, difference in zip(overlaps, differences) if difference > Decimal("0.011")]
                    if (len(overlaps) < 100 or len(mismatches)/len(overlaps) > 0.01
                            or any(difference / Decimal(reference[day]) > Decimal("0.001")
                                   for day, difference in zip(overlaps, differences))):
                        raise ValueError("The Yahoo Finance and FRED S&P 500 overlap check failed.")
                    source_info["fred_overlap_validation"] = {"observations": len(overlaps),
                        "maximum_absolute_difference": str(max(differences)), "mismatches": mismatches,
                        "acceptance_rule": "At least 99% within 0.011 points and every relative difference <=0.1%; use FRED wherever available.",
                        "fred_source": fred[1]}
                    preferred = {day: value for day, value in reference.items() if value is not None}
                    history.update(preferred)
                    source_info["fred_preferred_observations"] = len(preferred)
            elif name == "csi300":
                params = {"secid": "1.000300", "klt": "101", "fqt": "0", "beg": "20100101", "end": "20191231", "lmt": "100000",
                          "fields1": "f1,f2,f3,f4,f5,f6", "fields2": "f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61"}
                try:
                    body, source_info = fetch("https://push2his.eastmoney.com/api/qt/stock/kline/get", params, cache)
                    history = _parse_csi300_eastmoney(body, START, END)
                    source_info.update(provider="Eastmoney", symbol="000300", timezone="Asia/Shanghai")
                except (requests.ConnectionError, requests.Timeout) as error:
                    history, source_info = fetch_csi300_tencent(cache, old_bytes, str(error))
            elif name == "gold":
                key = os.environ.get("GOLD_API_KEY")
                if not key:
                    raise ValueError("GOLD_API_KEY was unavailable. Set a valid key and rerun with --only gold.")
                params = {"symbol": "XAU", "startTimestamp": 1262304000, "endTimestamp": 1577836799,
                          "groupBy": "day", "aggregation": "avg", "orderBy": "asc"}
                body, source_info = fetch("https://api.gold-api.com/history", params, cache, api_key=key)
                payload = json.loads(body, parse_float=Decimal)
                if not isinstance(payload, list) or not payload:
                    raise ValueError("The gold endpoint returned an empty payload or a response other than a list.")
                history = {}
                for row in payload:
                    day = row["day"][:10]
                    date.fromisoformat(day)
                    if day in history:
                        raise ValueError("The gold history contains duplicate dates.")
                    history[day] = row["avg_price"]
                source_info.update(provider="Gold API", aggregation="UTC daily average")
            else:
                raise ValueError(f"No source is configured for {name}")
            for value in history.values():
                if value is not None and (not Decimal(str(value)).is_finite() or (name not in ("dgs2", "dgs10") and Decimal(str(value)) <= 0)):
                    raise ValueError("The supplemental history contains invalid values.")
            new_bytes, combined, added = prepare_extension(old_bytes, history, name)
            old_meta = json.loads(old_meta_bytes)
            meta = update_metadata(old_meta, combined, new_bytes, str(report_path.relative_to(root)), name)
            new_meta_bytes = (json.dumps(meta, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
            path, meta_path = raw / f"{name}_raw.csv", raw / f"{name}_raw.json"
            if path.read_bytes() != old_bytes or meta_path.read_bytes() != old_meta_bytes:
                raise ValueError("The source file changed during the download. The update stopped.")
            with tempfile.TemporaryDirectory(prefix="history_staging_", dir=data_dir) as temporary:
                stage = Path(temporary)
                (stage / path.name).write_bytes(new_bytes)
                (stage / meta_path.name).write_bytes(new_meta_bytes)
                try:
                    (stage / path.name).replace(path)
                    (stage / meta_path.name).replace(meta_path)
                except Exception:
                    path.write_bytes(old_bytes)
                    meta_path.write_bytes(old_meta_bytes)
                    raise
            report["series"][name] = {"status": "extended", "added_rows": added, "old_rows": len(combined)-added,
                "new_rows": len(combined), "old_csv_sha256": digest(old_bytes), "new_csv_sha256": digest(new_bytes),
                "source": source_info, "old_records_byte_preserved": True, "json_keys_preserved": True,
                "added_first_date": combined[0][next(iter(combined[0]))],
                "added_weekend_rows": [row[next(iter(row))] for row in combined[:added]
                                       if date.fromisoformat(row[next(iter(row))][:10]).weekday() >= 5]}
            print(f"{name}: added {added} observations for a total of {len(combined)}.", flush=True)
        except (requests.RequestException, ValueError, KeyError, TypeError, ArithmeticError) as error:
            report["series"][name] = {"status": "not_extended", "reason": str(error)}
            print(f"{name}: extension failed: {error}", flush=True)
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    report["elapsed_seconds"] = (datetime.now(timezone.utc)-started).total_seconds()
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"History extension report: {report_path}")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", nargs="+", choices=NAMES, help="Extend only the specified series. The default includes every series.")
    parser.add_argument("--response-cache", help="Reuse a responses directory from an earlier run.")
    args = parser.parse_args()
    result = extend_history(args.only, args.response_cache)
    if any(info["status"] == "not_extended" for info in result["series"].values()):
        raise SystemExit(1)
