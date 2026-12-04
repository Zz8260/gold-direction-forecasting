import csv
import hashlib
import io
import json
import os
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from time import sleep
from uuid import uuid4
from urllib.parse import quote
from zoneinfo import ZoneInfo

import requests


US_INDEX_SERIES = {
    "VIXCLS": "CBOE Volatility Index: VIX",
    "NASDAQ100": "Nasdaq-100",
    "SP500": "S&P 500 price index",
}

GLOBAL_INDEX_SERIES = {
    "HSI": {"name": "Hang Seng Index", "symbol": "^HSI", "currency": "HKD",
            "timezone": "Asia/Hong_Kong", "provider": "Yahoo Finance"},
    "CSI300": {"name": "CSI 300", "symbol": "000300", "currency": "CNY",
               "timezone": "Asia/Shanghai", "provider": "Eastmoney"},
    "NIKKEI225": {"name": "Nikkei 225", "symbol": "^N225", "currency": "JPY",
                  "timezone": "Asia/Tokyo", "provider": "Yahoo Finance"},
    "STOXX600": {"name": "STOXX Europe 600", "symbol": "^STOXX", "currency": "EUR",
                 "timezone": "Europe/Zurich", "provider": "Yahoo Finance"},
}

US_MACRO_DXY = {"name": "US Dollar Index (DXY)", "symbol": "DX-Y.NYB",
                "currency": "USD", "timezone": "America/New_York"}
TREASURY_SERIES = {"DGS2": "US Treasury 2-year constant maturity yield",
                   "DGS10": "US Treasury 10-year constant maturity yield"}


def _parse_treasury_csv(content, start, end):
    """Read FRED yields in annual percent, retaining missing, zero, and negative values."""
    reader = csv.DictReader(io.StringIO(content.decode("utf-8-sig")))
    if reader.fieldnames != ["observation_date", *TREASURY_SERIES]:
        raise ValueError(f"Unexpected Treasury CSV columns: {reader.fieldnames!r}")
    result = {code: {} for code in TREASURY_SERIES}
    previous = None
    for row in reader:
        day = date.fromisoformat(row["observation_date"])
        if previous is not None and day <= previous:
            raise ValueError("Treasury observations contain duplicate or out-of-order dates.")
        previous = day
        if not start <= day <= end:
            continue
        for code in TREASURY_SERIES:
            value = row[code]
            if value in ("", "."):
                result[code][day.isoformat()] = None
                continue
            try:
                number = Decimal(value)
            except (InvalidOperation, TypeError) as error:
                raise ValueError(f"{day} has an invalid {code} yield: {value!r}") from error
            if not number.is_finite():
                raise ValueError(f"{day} has a non-finite {code} yield.")
            result[code][day.isoformat()] = value
    return result


def download_us_macro(start_date="2020-01-01", end_date="2025-12-31", raw_dir=None):
    """Download daily DXY closes and 2- and 10-year US Treasury yields, saving CSV and metadata.

    The date bounds are inclusive. These public endpoints require no API key.
    Yields are in annual percent. Record response hashes and use unique output paths.
    """
    start, end = date.fromisoformat(start_date), date.fromisoformat(end_date)
    if start > end or end >= datetime.now(timezone.utc).date():
        raise ValueError("The start date must be on or before the end date, and the end date must precede today in UTC.")
    output_dir = Path(raw_dir) if raw_dir is not None else Path(__file__).resolve().parents[1] / "raw"
    output_dir.mkdir(parents=True, exist_ok=True)
    started = datetime.now(timezone.utc)
    stem = f"us_macro_daily_{started:%Y%m%dT%H%M%SZ}_{uuid4().hex}"
    csv_path = output_dir / f"{stem}.csv"
    metadata_path = output_dir / f"{stem}_metadata.json"
    tz = ZoneInfo(US_MACRO_DXY["timezone"])
    requests_spec = {
        "DXY": {
            "endpoint": "https://query1.finance.yahoo.com/v8/finance/chart/DX-Y.NYB",
            "parameters": {
                "period1": int(datetime.combine(start, datetime.min.time(), tzinfo=tz).timestamp()),
                "period2": int(datetime.combine(end + timedelta(days=1), datetime.min.time(), tzinfo=tz).timestamp()),
                "interval": "1d", "events": "history",
            },
        },
        "TREASURY": {
            "endpoint": "https://fred.stlouisfed.org/graph/fredgraph.csv",
            "parameters": {"id": ",".join(TREASURY_SERIES), "cosd": start.isoformat(), "coed": end.isoformat()},
        },
    }
    metadata = {
        "description_zh": "Daily DXY closes and 2- and 10-year US Treasury constant-maturity market yields.",
        "requested_start": start.isoformat(), "requested_end": end.isoformat(),
        "created_at_utc": started.isoformat(), "frequency": "daily",
        "columns": {
            "observation_date": "US market observation date.",
            "DXY": "US Dollar Index closing level, Yahoo Finance DX-Y.NYB",
            "DGS2": "US two-year Treasury constant-maturity market yield in annual percent",
            "DGS10": "US ten-year Treasury constant-maturity market yield in annual percent",
        },
        "series": {
            "DXY": {**US_MACRO_DXY, "provider": "Yahoo Finance", "unit": "index points",
                    "source_page": "https://finance.yahoo.com/quote/DX-Y.NYB/history/"},
            **{code: {"name": name, "provider": "Federal Reserve Board H.15, via FRED",
                      "unit": "percent per annum, not a decimal fraction",
                      "source_page": f"https://fred.stlouisfed.org/series/{code}"}
               for code, name in TREASURY_SERIES.items()},
        },
        "requests": requests_spec, "raw_responses_retained": False,
        "processing": "Extract close/yield levels, filter inclusive dates, outer join US date labels; no filling or interpolation",
        "limitations": [
            "Treasury series are daily constant-maturity market yields, not bond prices or investment returns.",
            "DXY is the US Dollar Index, not FRED's broad trade-weighted dollar index.",
            "Do not assume DXY closing values and Treasury observations were available at the same time.",
            "FRED observations and Yahoo bars do not supply a verified historical publication timestamp.",
            "Missing observations remain empty; source calendars differ and no zero returns are manufactured.",
            "Provider and original index owner access/citation/redistribution terms apply.",
            "Only response SHA256 hashes are retained; exact raw-response replay requires another download.",
        ],
        "paid_api_cost": 0,
    }
    data, errors = {}, {}
    for source, request_spec in requests_spec.items():
        try:
            for attempt in range(1, 3):
                request_spec["attempts"] = attempt
                try:
                    response = requests.get(request_spec["endpoint"], params=request_spec["parameters"],
                        headers={"User-Agent": "Mozilla/5.0"} if source == "DXY" else {}, timeout=(15, 60))
                    break
                except (requests.ConnectionError, requests.Timeout):
                    if attempt == 2:
                        raise
                    sleep(1)
            request_spec.update(http_status=response.status_code,
                                retrieved_at_utc=datetime.now(timezone.utc).isoformat(),
                                response_sha256=hashlib.sha256(response.content).hexdigest())
            response.raise_for_status()
            if source == "DXY":
                data["DXY"] = _parse_yahoo_index(response.content, US_MACRO_DXY, start, end)
            else:
                data.update(_parse_treasury_csv(response.content, start, end))
            for code in (["DXY"] if source == "DXY" else list(TREASURY_SERIES)):
                valid = [day for day, value in data[code].items() if value is not None]
                if not valid:
                    raise ValueError(f"{code} has no valid observations in the requested period.")
                metadata["series"][code].update(
                    valid_observations=len(valid), first_valid_date=valid[0], last_valid_date=valid[-1],
                    coverage_warning=((date.fromisoformat(valid[0]) - start).days > 14
                                      or (end - date.fromisoformat(valid[-1])).days > 14))
        except (requests.RequestException, ValueError, TypeError, KeyError) as error:
            errors[source] = str(error)
    metadata.update(validation_status="failed" if errors else "passed", errors=errors,
                    elapsed_seconds=(datetime.now(timezone.utc) - started).total_seconds())
    if not errors:
        days = sorted({day for series in data.values() for day in series})
        for code, series in data.items():
            info = metadata["series"][code]
            info["missing_on_union_dates"] = sum(series.get(day) is None for day in days)
            print(f"{code}: {info['valid_observations']} valid observations from "
                  f"{info['first_valid_date']} to {info['last_valid_date']}", flush=True)
            if info["coverage_warning"]:
                print(f"{code} covers substantially less than the requested period. See the metadata.", flush=True)
        with csv_path.open("x", encoding="utf-8", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=["observation_date", "DXY", *TREASURY_SERIES])
            writer.writeheader()
            writer.writerows({"observation_date": day, **{code: series.get(day) for code, series in data.items()}}
                             for day in days)
        metadata.update(rows=len(days), data_file=csv_path.name,
                        all_series_missing_rows=sum(all(series.get(day) is None for series in data.values()) for day in days),
                        csv_sha256=hashlib.sha256(csv_path.read_bytes()).hexdigest())
    with metadata_path.open("x", encoding="utf-8") as file:
        json.dump(metadata, file, ensure_ascii=False, indent=2)
    if errors:
        raise RuntimeError(f"The DXY and Treasury download was incomplete. Errors: {errors}. See {metadata_path}.")
    return csv_path, metadata_path


def _index_close(value):
    """Return the original closing level for CSV export, including provider missing values."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (str, int, float, Decimal)):
        raise ValueError(f"Unexpected closing level type: {value!r}")
    try:
        number = Decimal(str(value))
    except InvalidOperation as error:
        raise ValueError(f"Invalid closing level: {value!r}") from error
    if not number.is_finite() or number <= 0:
        raise ValueError(f"The closing level must be positive and finite: {value!r}")
    return value


def _parse_yahoo_index(content, spec, start, end):
    payload = json.loads(content, parse_float=Decimal)
    chart = payload.get("chart", {})
    if chart.get("error") or not chart.get("result"):
        raise ValueError(f"Yahoo returned no valid series: {chart.get('error')}")
    result = chart["result"][0]
    meta = result.get("meta", {})
    if (meta.get("symbol") != spec["symbol"] or meta.get("instrumentType") != "INDEX"
            or meta.get("currency") != spec["currency"]
            or meta.get("exchangeTimezoneName") != spec["timezone"]):
        raise ValueError("Yahoo returned an unexpected ticker, asset type, currency, or time zone.")
    timestamps = result.get("timestamp", [])
    quotes = result.get("indicators", {}).get("quote", [])
    if not timestamps or not quotes or len(timestamps) != len(quotes[0].get("close", [])):
        raise ValueError("Yahoo timestamps and closing levels are missing or have different lengths.")
    rows = {}
    previous = None
    for timestamp, close in zip(timestamps, quotes[0]["close"]):
        # Use the Yahoo daily timestamp to identify the local trading date.
        day = datetime.fromtimestamp(timestamp, ZoneInfo(spec["timezone"])).date()
        if previous is not None and day <= previous:
            raise ValueError("Yahoo daily observations contain duplicate or out-of-order dates.")
        previous = day
        if start <= day <= end:
            rows[day.isoformat()] = _index_close(close)
    return rows


def _parse_csi300_eastmoney(content, start, end):
    payload = json.loads(content)
    data = payload.get("data")
    if (payload.get("rc") != 0 or not isinstance(data, dict)
            or data.get("code") != "000300" or data.get("name") != "\u6caa\u6df1300"
            or data.get("market") != 1):
        raise ValueError("Eastmoney did not return CSI 300 with Shanghai ticker 000300.")
    rows = {}
    previous = None
    for line in data.get("klines", []):
        fields = line.split(",")
        if len(fields) < 3:
            raise ValueError("The CSI 300 daily record is missing required fields.")
        day = date.fromisoformat(fields[0])
        if previous is not None and day <= previous:
            raise ValueError("CSI 300 daily observations contain duplicate or out-of-order dates.")
        previous = day
        if start <= day <= end:
            # Fields f51, f52, and f53 contain date, open, and close. fqt=0 selects unadjusted levels.
            rows[day.isoformat()] = _index_close(fields[2])
    return rows


def download_global_indices(start_date="2020-01-01", end_date="2025-12-31", raw_dir=None,
                            csi300_response=None):
    """Download daily closing levels for Hang Seng, CSI 300, Nikkei 225, and STOXX Europe 600.

    The dates are inclusive. Save four raw responses, a CSV outer-joined by local trading date,
    and a metadata file. Preserve missing observations and source levels.
    On a market failure, retain the response and diagnostics and stop before writing the combined CSV.
    Pass an existing Eastmoney JSON response as csi300_response to reuse it.
    """
    start, end = date.fromisoformat(start_date), date.fromisoformat(end_date)
    if start > end or end >= datetime.now(timezone.utc).date():
        raise ValueError("The start date must be on or before the end date, and the end date must precede today in UTC.")
    output_dir = Path(raw_dir) if raw_dir is not None else Path(__file__).resolve().parents[1] / "raw"
    output_dir.mkdir(parents=True, exist_ok=True)
    started = datetime.now(timezone.utc)
    stem = f"global_indices_daily_close_{started:%Y%m%dT%H%M%SZ}_{uuid4().hex}"
    metadata_path = output_dir / f"{stem}_metadata.json"
    csv_path = output_dir / f"{stem}.csv"
    metadata = {
        "requested_start": start.isoformat(), "requested_end": end.isoformat(),
        "retrieved_at_utc": started.isoformat(), "frequency": "daily close",
        "unit": "Local-currency price index points, not ETF or total-return prices",
        "date_convention": "Each observation_date is the respective market's local trading date",
        "processing": "Extract unadjusted close; outer join local date labels; no forward fill or FX conversion",
        "limitations": [
            "Same calendar dates across countries do not imply simultaneous information availability.",
            "Bar timestamps do not establish when the final closing value became available.",
            "Yahoo chart and Eastmoney are public but unofficial programmatic interfaces; access may change.",
            "Original index and data provider access, citation and redistribution terms apply.",
            "Missing dates are not automatically classified as holidays; inspect coverage and gaps.",
        ],
        "series": {}, "paid_api_cost": 0,
    }
    series_rows, raw_paths, errors = {}, [], {}
    for code, spec in GLOBAL_INDEX_SERIES.items():
        info = dict(spec)
        metadata["series"][code] = info
        if spec["provider"] == "Yahoo Finance":
            endpoint = "https://query1.finance.yahoo.com/v8/finance/chart/" + quote(spec["symbol"], safe="")
            tz = ZoneInfo(spec["timezone"])
            params = {
                "period1": int(datetime.combine(start, datetime.min.time(), tzinfo=tz).timestamp()),
                "period2": int(datetime.combine(end + timedelta(days=1), datetime.min.time(), tzinfo=tz).timestamp()),
                "interval": "1d", "events": "history",
            }
            info["source_page"] = "https://finance.yahoo.com/quote/" + quote(spec["symbol"], safe="") + "/history/"
        else:
            endpoint = "https://push2his.eastmoney.com/api/qt/stock/kline/get"
            params = {"secid": "1.000300", "klt": "101", "fqt": "0",
                      "beg": start.strftime("%Y%m%d"), "end": end.strftime("%Y%m%d"),
                      "lmt": "100000", "fields1": "f1,f2,f3,f4,f5,f6",
                      "fields2": "f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61"}
            info["source_page"] = "https://quote.eastmoney.com/zs000300.html"
            info["source_rationale"] = "Yahoo 000300.SS and 399300.SZ returned no historical bars; use the same CSI 300 index via Eastmoney 1.000300."
        info.update(endpoint=endpoint, parameters=params)
        response_path = output_dir / f"{stem}_{code}_response.json"
        try:
            if code == "CSI300" and csi300_response is not None:
                cached_path = Path(csi300_response).resolve()
                content = cached_path.read_bytes()
                info.update(load_method="previously_downloaded_response", request_attempts=0,
                            cached_response_path=str(cached_path),
                            cached_file_modified_at_utc=datetime.fromtimestamp(
                                cached_path.stat().st_mtime, timezone.utc).isoformat(),
                            cache_note="File modification time is recorded, not claimed as the original HTTP retrieval timestamp.")
            else:
                for attempt in range(1, 3):
                    info["request_attempts"] = attempt
                    try:
                        # Use browser headers for Yahoo and the default requests headers for Eastmoney.
                        response = requests.get(
                            endpoint, params=params,
                            headers={"User-Agent": "Mozilla/5.0"} if spec["provider"] == "Yahoo Finance" else {},
                            timeout=(15, 60))
                        break
                    except (requests.ConnectionError, requests.Timeout):
                        if attempt == 2:
                            raise
                        print(f"{code} connection interrupted. Retrying once in one second.", flush=True)
                        sleep(1)
                content = response.content
                info.update(load_method="http_request", http_status=response.status_code,
                            retrieved_at_utc=datetime.now(timezone.utc).isoformat())
            with response_path.open("xb") as file:
                file.write(content)
            raw_paths.append(response_path)
            info.update(raw_response_file=response_path.name)
            if info["load_method"] == "http_request":
                response.raise_for_status()
            rows = (_parse_yahoo_index(content, spec, start, end)
                    if spec["provider"] == "Yahoo Finance"
                    else _parse_csi300_eastmoney(content, start, end))
            valid_dates = [day for day, value in rows.items() if value is not None]
            if not valid_dates:
                raise ValueError("No valid closing levels in the requested date range.")
            info.update(validation_status="passed", observations=len(rows),
                        valid_observations=len(valid_dates),
                        null_close_observations=len(rows) - len(valid_dates),
                        first_valid_date=valid_dates[0], last_valid_date=valid_dates[-1],
                        gaps_over_7_days=sum((date.fromisoformat(b) - date.fromisoformat(a)).days > 7
                                            for a, b in zip(valid_dates, valid_dates[1:])),
                        coverage_warning=((date.fromisoformat(valid_dates[0]) - start).days > 14
                                          or (end - date.fromisoformat(valid_dates[-1])).days > 14))
            series_rows[code] = rows
            print(f"{code}: {len(valid_dates)} closing levels from {valid_dates[0]} to {valid_dates[-1]}", flush=True)
            if info["coverage_warning"]:
                print(f"{code} covers substantially less than the requested period. See the metadata.", flush=True)
        except (requests.RequestException, ValueError, TypeError, KeyError, OSError) as error:
            errors[code] = str(error)
            info.update(validation_status="failed", error=str(error))
            print(f"{code} download or validation failed: {error}", flush=True)
    metadata.update(validation_status="failed" if errors else "passed", errors=errors,
                    elapsed_seconds=(datetime.now(timezone.utc) - started).total_seconds())
    if not errors:
        dates = sorted({day for rows in series_rows.values() for day in rows})
        for code, rows in series_rows.items():
            metadata["series"][code]["missing_on_union_dates"] = sum(rows.get(day) is None for day in dates)
        with csv_path.open("x", encoding="utf-8", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=["observation_date", *GLOBAL_INDEX_SERIES])
            writer.writeheader()
            for day in dates:
                writer.writerow({"observation_date": day,
                                 **{code: rows.get(day) for code, rows in series_rows.items()}})
        metadata.update(rows=len(dates), data_file=csv_path.name)
    with metadata_path.open("x", encoding="utf-8") as file:
        json.dump(metadata, file, ensure_ascii=False, indent=2)
    if errors:
        raise RuntimeError(f"Some index series failed to download or validate. Errors: {errors}. See {metadata_path}.")
    return (*raw_paths, csv_path, metadata_path)


def _parse_us_indices_csv(content, start_date, end_date):
    """Validate the FRED CSV and select the requested dates, preserving source values."""
    reader = csv.DictReader(io.StringIO(content.decode("utf-8-sig")))
    columns = ["observation_date", *US_INDEX_SERIES]
    if reader.fieldnames != columns:
        raise ValueError(f"Unexpected FRED CSV columns: {reader.fieldnames!r}")
    selected = []
    previous = None
    for row in reader:
        day = date.fromisoformat(row["observation_date"])
        if previous is not None and day <= previous:
            raise ValueError("FRED observations contain duplicate or out-of-order dates.")
        previous = day
        if start_date <= day <= end_date:
            for series in US_INDEX_SERIES:
                value = row[series]
                if value in ("", "."):
                    continue  # Preserve the missing marker for holidays and unpublished observations.
                try:
                    number = Decimal(value)
                except (InvalidOperation, TypeError) as error:
                    raise ValueError(f"{day} has an invalid {series} value: {value!r}") from error
                if not number.is_finite() or number <= 0:
                    raise ValueError(f"{day} has an invalid {series} value: {value!r}")
            selected.append(row)
    if not selected:
        raise ValueError("FRED returned no observations in the requested date range.")
    summary = {}
    for series in US_INDEX_SERIES:
        valid = [row for row in selected if row[series] not in ("", ".")]
        if not valid:
            raise ValueError(f"{series} has no valid closing levels in the requested period.")
        summary[series] = {
            "name": US_INDEX_SERIES[series],
            "source_page": f"https://fred.stlouisfed.org/series/{series}",
            "valid_observations": len(valid),
            "missing_observations": len(selected) - len(valid),
            "first_valid_date": valid[0]["observation_date"],
            "last_valid_date": valid[-1]["observation_date"],
            "coverage_warning": (
                (date.fromisoformat(valid[0]["observation_date"]) - start_date).days > 7
                or (end_date - date.fromisoformat(valid[-1]["observation_date"])).days > 7
            ),
        }
    return selected, summary


def download_us_indices(start_date="2020-01-01", end_date="2025-12-31", raw_dir=None):
    """Download daily VIX, Nasdaq-100, and S&P 500 closes for inclusive dates.

    Use the public FRED CSV export with requests and the Python standard library.
    Return paths to the original response, the date-filtered CSV, and its metadata.
    """
    start = date.fromisoformat(start_date)
    end = date.fromisoformat(end_date)
    if start > end or end >= datetime.now(timezone.utc).date():
        raise ValueError("The start date must be on or before the end date, and the end date must precede today in UTC.")

    params = {"id": ",".join(US_INDEX_SERIES), "cosd": start.isoformat(), "coed": end.isoformat()}
    endpoint = "https://fred.stlouisfed.org/graph/fredgraph.csv"
    started = datetime.now(timezone.utc)
    response = requests.get(endpoint, params=params, timeout=(15, 60))
    response.raise_for_status()

    output_dir = Path(raw_dir) if raw_dir is not None else Path(__file__).resolve().parents[1] / "raw"
    output_dir.mkdir(parents=True, exist_ok=True)
    retrieved = datetime.now(timezone.utc)
    stem = f"us_indices_daily_close_{retrieved:%Y%m%dT%H%M%SZ}_{uuid4().hex}"
    response_path = output_dir / f"{stem}_response.csv"
    data_path = output_dir / f"{stem}.csv"
    metadata_path = output_dir / f"{stem}_metadata.json"
    # Keep the entire FRED response, which may extend beyond the requested date range.
    with response_path.open("xb") as file:
        file.write(response.content)
    metadata = {
        "provider": "FRED, Federal Reserve Bank of St. Louis",
        "endpoint": endpoint,
        "parameters": params,
        "requested_start": start.isoformat(),
        "requested_end": end.isoformat(),
        "retrieved_at_utc": retrieved.isoformat(),
        "frequency": "Daily, Close",
        "unit": "Index points; VIX is volatility index points, not a dollar price",
        "date_convention": "US market observation date; not a UTC publication timestamp",
        "price_convention": "Closing index levels, not ETF prices or total-return indices",
        "processing": "Select requested dates only; preserve missing markers and original numeric strings",
        "raw_response_file": response_path.name,
        "limitations": [
            "SP500 on FRED provides a rolling 10-year daily history; check actual coverage.",
            "Missing observations remain empty or '.'; no forward fill or artificial zero returns.",
            "Exact VIX close/publication times need separate verification before cross-market alignment.",
            "US closing values are not synchronous with the gold API UTC daily average.",
            "Original index provider copyright/reuse terms apply; see each FRED series page.",
        ],
    }
    try:
        rows, summary = _parse_us_indices_csv(response.content, start, end)
    except (ValueError, UnicodeError) as error:
        metadata.update(validation_status="failed", validation_error=str(error))
        with metadata_path.open("x", encoding="utf-8") as file:
            json.dump(metadata, file, ensure_ascii=False, indent=2)
        raise ValueError(f"{error} Original response saved at {response_path}") from error

    with data_path.open("x", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=["observation_date", *US_INDEX_SERIES])
        writer.writeheader()
        writer.writerows(rows)
    metadata.update(
        validation_status="passed", rows=len(rows), series=summary,
        elapsed_seconds=(datetime.now(timezone.utc) - started).total_seconds(),
        paid_api_cost=0,
    )
    with metadata_path.open("x", encoding="utf-8") as file:
        json.dump(metadata, file, ensure_ascii=False, indent=2)
    for series, info in summary.items():
        print(f"{series}: {info['valid_observations']} closing levels from "
              f"{info['first_valid_date']} to {info['last_valid_date']}, "
              f"{info['missing_observations']} missing records")
        if info["coverage_warning"]:
            print(f"{series} covers substantially less than the requested period. See the metadata.")
    return response_path, data_path, metadata_path


def parse_api_day(value):
    """Parse a date or API timestamp, interpreting time zone-naive inputs as UTC."""
    if not isinstance(value, str):
        raise ValueError("The API day field must be a date or timestamp string.")
    try:
        return date.fromisoformat(value)
    except ValueError:
        pass
    try:
        timestamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise ValueError(f"Unrecognized API day field: {value!r}") from error
    if timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=timezone.utc)
    return timestamp.astimezone(timezone.utc).date()


def validate_gold_data(data):
    """Validate the API dates and prices while preserving their original representation."""
    if not isinstance(data, list) or not data:
        raise ValueError("The API returned no daily average prices.")

    days = []
    for index, row in enumerate(data, start=1):
        if not isinstance(row, dict) or not {"day", "avg_price"} <= row.keys():
            raise ValueError(f"Row {index} is missing day or avg_price.")
        try:
            day = parse_api_day(row["day"])
        except ValueError as error:
            raise ValueError(f"Invalid date in row {index}: {row['day']!r}") from error
        price = row["avg_price"]
        detail = (f"Row {index} (day={row['day']!r}) has an invalid avg_price: "
                  f"{price!r}, type={type(price).__name__}")
        # Validate numeric strings with Decimal to preserve their original precision.
        if isinstance(price, bool) or not isinstance(price, (str, int, float)):
            raise ValueError(detail)
        try:
            numeric_price = Decimal(str(price))
        except InvalidOperation as error:
            raise ValueError(detail) from error
        if not numeric_price.is_finite() or numeric_price <= 0:
            raise ValueError(detail)
        # Check order and duplicates using UTC dates and export the original day strings.
        days.append(day.isoformat())
    if len(set(days)) != len(days) or days != sorted(days):
        raise ValueError("The data contain duplicate or out-of-order dates.")
    return days


def save_gold_data(data, raw_response, params, raw_dir=None):
    """Save the raw response first and write a CSV for R after validation."""
    # Resolve the raw directory relative to the script.
    raw_dir = Path(raw_dir) if raw_dir is not None else Path(__file__).resolve().parents[1] / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    retrieved = datetime.now(timezone.utc)
    stem = f"gold_daily_average_{retrieved:%Y%m%dT%H%M%SZ}_{uuid4().hex}"
    json_path = raw_dir / f"{stem}.json"
    csv_path = raw_dir / f"{stem}.csv"
    metadata_path = raw_dir / f"{stem}_metadata.json"

    # Use exclusive creation to preserve existing files and keep response bytes and source values.
    with json_path.open("xb") as file:
        file.write(raw_response)
    metadata = {
        "provider": "Gold API",
        "api_url": "https://api.gold-api.com/history",
        "parameters": params,
        "unit": "USD per troy ounce",
        "timezone": "UTC",
        "day_parsing": "Timezone-free labels interpreted as UTC; original day preserved in CSV",
        "definition": "Provider daily average, not daily closing price",
        "retrieved_at_utc": retrieved.isoformat(),
    }
    try:
        days = validate_gold_data(data)
    except ValueError as error:
        metadata.update(validation_status="failed", validation_error=str(error))
        with metadata_path.open("x", encoding="utf-8") as file:
            json.dump(metadata, file, ensure_ascii=False, indent=2)
        raise ValueError(f"{error} The original response was saved at {json_path}") from error

    with csv_path.open("x", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=["day", "avg_price"], extrasaction="ignore")
        writer.writeheader()
        writer.writerows(data)
    metadata.update(validation_status="passed", actual_start=days[0],
                    actual_end=days[-1], rows=len(data))
    with metadata_path.open("x", encoding="utf-8") as file:
        json.dump(metadata, file, ensure_ascii=False, indent=2)

    return json_path, csv_path, metadata_path


def main():
    # Convert UTC date bounds to Unix timestamps.
    startTimestamp = int(datetime(2020, 1, 1, tzinfo=timezone.utc).timestamp())
    endTimestamp = int(datetime(2026, 1, 1, tzinfo=timezone.utc).timestamp())

    api_key = os.environ.get("GOLD_API_KEY")
    if not api_key:
        raise SystemExit("Set the GOLD_API_KEY environment variable before running the gold downloader.")

    url = "https://api.gold-api.com/history"
    params = {
        "symbol": "XAU",
        "startTimestamp": startTimestamp,
        "endTimestamp": endTimestamp,
        "groupBy": "day",
        "aggregation": "avg",
        "orderBy": "asc",
    }
    response = requests.get(
        url,
        headers={"x-api-key": api_key},
        params=params,
        timeout=150,
    )
    response.raise_for_status()
    data = response.json()
    paths = save_gold_data(data, response.content, params)
    print(f"Saved {len(data)} daily averages from {data[0]['day']} to {data[-1]['day']}.")
    for path in paths:
        print(path)
    return data


if __name__ == "__main__":
    data = main()
