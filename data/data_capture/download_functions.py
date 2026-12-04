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
    """提取 FRED 原始年化百分数，保留空值，允许零或负收益率。"""
    reader = csv.DictReader(io.StringIO(content.decode("utf-8-sig")))
    if reader.fieldnames != ["observation_date", *TREASURY_SERIES]:
        raise ValueError(f"国债 CSV 列不符合预期：{reader.fieldnames!r}")
    result = {code: {} for code in TREASURY_SERIES}
    previous = None
    for row in reader:
        day = date.fromisoformat(row["observation_date"])
        if previous is not None and day <= previous:
            raise ValueError("国债数据日期重复或顺序异常。")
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
                raise ValueError(f"{day} 的 {code} 收益率无效：{value!r}") from error
            if not number.is_finite():
                raise ValueError(f"{day} 的 {code} 收益率不是有限数值。")
            result[code][day.isoformat()] = value
    return result


def download_us_macro(start_date="2020-01-01", end_date="2025-12-31", raw_dir=None):
    """下载 DXY 日收盘值及美国 2/10 年期国债日收益率，只保存 CSV 和说明 JSON。

    起止日期均包含；无需 key。收益率单位是年化百分数，例如 4.25 表示 4.25%。
    原始 HTTP 响应只计算哈希，不额外保留响应文件；不覆盖已有文件。
    """
    start, end = date.fromisoformat(start_date), date.fromisoformat(end_date)
    if start > end or end >= datetime.now(timezone.utc).date():
        raise ValueError("开始日期不能晚于结束日期，结束日期必须早于 UTC 今天。")
    output_dir = Path(raw_dir) if raw_dir is not None else Path(__file__).resolve().parent / "raw"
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
        "description_zh": "美元指数 DXY 日收盘点位及美国2年期、10年期国债每日固定期限市场收益率。",
        "requested_start": start.isoformat(), "requested_end": end.isoformat(),
        "created_at_utc": started.isoformat(), "frequency": "daily",
        "columns": {
            "observation_date": "美国市场观测日期；不等于数据发布时间",
            "DXY": "美元指数收盘点位，Yahoo Finance DX-Y.NYB",
            "DGS2": "美国2年期固定期限国债市场收益率，年化百分数；4.25代表4.25%",
            "DGS10": "美国10年期固定期限国债市场收益率，年化百分数；4.25代表4.25%",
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
                    raise ValueError(f"{code} 在请求区间内没有有效观测。")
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
            print(f"{code}: {info['valid_observations']} 个有效值，"
                  f"{info['first_valid_date']} 至 {info['last_valid_date']}", flush=True)
            if info["coverage_warning"]:
                print(f"注意：{code} 实际覆盖明显短于请求区间，详见元数据。", flush=True)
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
        raise RuntimeError(f"美元/国债数据下载未完成，未生成 CSV：{errors}；详情：{metadata_path}")
    return csv_path, metadata_path


def _index_close(value):
    """返回可写入 CSV 的原始点位；允许源数据空值，不填补。"""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (str, int, float, Decimal)):
        raise ValueError(f"指数收盘值类型异常：{value!r}")
    try:
        number = Decimal(str(value))
    except InvalidOperation as error:
        raise ValueError(f"指数收盘值无效：{value!r}") from error
    if not number.is_finite() or number <= 0:
        raise ValueError(f"指数收盘值必须为正且有限：{value!r}")
    return value


def _parse_yahoo_index(content, spec, start, end):
    payload = json.loads(content, parse_float=Decimal)
    chart = payload.get("chart", {})
    if chart.get("error") or not chart.get("result"):
        raise ValueError(f"Yahoo 未返回有效序列：{chart.get('error')}")
    result = chart["result"][0]
    meta = result.get("meta", {})
    if (meta.get("symbol") != spec["symbol"] or meta.get("instrumentType") != "INDEX"
            or meta.get("currency") != spec["currency"]
            or meta.get("exchangeTimezoneName") != spec["timezone"]):
        raise ValueError("Yahoo 返回的指数代码、资产类型、币种或时区不符合预期。")
    timestamps = result.get("timestamp", [])
    quotes = result.get("indicators", {}).get("quote", [])
    if not timestamps or not quotes or len(timestamps) != len(quotes[0].get("close", [])):
        raise ValueError("Yahoo 历史时间戳/收盘值为空或长度不一致。")
    rows = {}
    previous = None
    for timestamp, close in zip(timestamps, quotes[0]["close"]):
        # Yahoo 的日线时间戳不是最终收盘价发布时刻；这里只用它确定本地交易日。
        day = datetime.fromtimestamp(timestamp, ZoneInfo(spec["timezone"])).date()
        if previous is not None and day <= previous:
            raise ValueError("Yahoo 日线存在重复日期或顺序异常。")
        previous = day
        if start <= day <= end:
            rows[day.isoformat()] = _index_close(close)
    return rows


def _parse_csi300_eastmoney(content, start, end):
    payload = json.loads(content)
    data = payload.get("data")
    if (payload.get("rc") != 0 or not isinstance(data, dict)
            or data.get("code") != "000300" or data.get("name") != "沪深300"
            or data.get("market") != 1):
        raise ValueError("东方财富没有返回上海发布代码 000300 的沪深300指数。")
    rows = {}
    previous = None
    for line in data.get("klines", []):
        fields = line.split(",")
        if len(fields) < 3:
            raise ValueError("沪深300日线字段不足。")
        day = date.fromisoformat(fields[0])
        if previous is not None and day <= previous:
            raise ValueError("沪深300日线存在重复日期或顺序异常。")
        previous = day
        if start <= day <= end:
            # fields2=f51,f52,f53,...：日期、开盘、收盘；fqt=0，不复权。
            rows[day.isoformat()] = _index_close(fields[2])
    return rows


def download_global_indices(start_date="2020-01-01", end_date="2025-12-31", raw_dir=None,
                            csi300_response=None):
    """下载恒生、沪深300、日经225和 STOXX Europe 600 的日收盘点位。

    起止日期均包含。保留四份原始响应、一份按各地交易日期外连接的 CSV
    和一份元数据。不填补缺失值，不调整价格，不覆盖已有文件，无需 API key。
    任何市场失败时保留响应和诊断，不生成被误认为完整结果的合并 CSV。
    csi300_response 可指定已下载的东方财富原始 JSON，避免再次请求该接口。
    """
    start, end = date.fromisoformat(start_date), date.fromisoformat(end_date)
    if start > end or end >= datetime.now(timezone.utc).date():
        raise ValueError("开始日期不能晚于结束日期，结束日期必须早于 UTC 今天。")
    output_dir = Path(raw_dir) if raw_dir is not None else Path(__file__).resolve().parent / "raw"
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
                        # Yahoo 需常规浏览器请求头；东方财富保持已验证的 requests 默认请求头。
                        response = requests.get(
                            endpoint, params=params,
                            headers={"User-Agent": "Mozilla/5.0"} if spec["provider"] == "Yahoo Finance" else {},
                            timeout=(15, 60))
                        break
                    except (requests.ConnectionError, requests.Timeout):
                        if attempt == 2:
                            raise
                        print(f"{code} 连接中断，1 秒后重试一次。", flush=True)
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
                raise ValueError("请求范围内没有有效收盘值。")
            info.update(validation_status="passed", observations=len(rows),
                        valid_observations=len(valid_dates),
                        null_close_observations=len(rows) - len(valid_dates),
                        first_valid_date=valid_dates[0], last_valid_date=valid_dates[-1],
                        gaps_over_7_days=sum((date.fromisoformat(b) - date.fromisoformat(a)).days > 7
                                            for a, b in zip(valid_dates, valid_dates[1:])),
                        coverage_warning=((date.fromisoformat(valid_dates[0]) - start).days > 14
                                          or (end - date.fromisoformat(valid_dates[-1])).days > 14))
            series_rows[code] = rows
            print(f"{code}: {len(valid_dates)} 个收盘值，{valid_dates[0]} 至 {valid_dates[-1]}", flush=True)
            if info["coverage_warning"]:
                print(f"注意：{code} 的实际覆盖明显短于请求区间，详见元数据。", flush=True)
        except (requests.RequestException, ValueError, TypeError, KeyError, OSError) as error:
            errors[code] = str(error)
            info.update(validation_status="failed", error=str(error))
            print(f"{code} 下载或验证失败：{error}", flush=True)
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
        raise RuntimeError(f"部分指数未通过下载/验证，未生成合并 CSV：{errors}；详情：{metadata_path}")
    return (*raw_paths, csv_path, metadata_path)


def _parse_us_indices_csv(content, start_date, end_date):
    """校验 FRED CSV，仅截取请求区间，不填补或修改原始数值。"""
    reader = csv.DictReader(io.StringIO(content.decode("utf-8-sig")))
    columns = ["observation_date", *US_INDEX_SERIES]
    if reader.fieldnames != columns:
        raise ValueError(f"FRED 返回的 CSV 列不符合预期：{reader.fieldnames!r}")
    selected = []
    previous = None
    for row in reader:
        day = date.fromisoformat(row["observation_date"])
        if previous is not None and day <= previous:
            raise ValueError("FRED 数据存在重复日期或日期顺序异常。")
        previous = day
        if start_date <= day <= end_date:
            for series in US_INDEX_SERIES:
                value = row[series]
                if value in ("", "."):
                    continue  # 保留假日/未发布记录的缺失标记。
                try:
                    number = Decimal(value)
                except (InvalidOperation, TypeError) as error:
                    raise ValueError(f"{day} 的 {series} 数值无效：{value!r}") from error
                if not number.is_finite() or number <= 0:
                    raise ValueError(f"{day} 的 {series} 数值无效：{value!r}")
            selected.append(row)
    if not selected:
        raise ValueError("FRED 没有返回请求日期范围内的数据。")
    summary = {}
    for series in US_INDEX_SERIES:
        valid = [row for row in selected if row[series] not in ("", ".")]
        if not valid:
            raise ValueError(f"请求区间内 {series} 没有有效收盘值。")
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
    """下载 VIX、Nasdaq-100、S&P 500 日收盘值，起止日期均包含。

    使用无需 key 的 FRED 公开 CSV 导出接口，仅依赖 requests 和标准库。
    返回原始响应、请求区间 CSV、元数据三个 Path；不会覆盖已有文件。
    """
    start = date.fromisoformat(start_date)
    end = date.fromisoformat(end_date)
    if start > end or end >= datetime.now(timezone.utc).date():
        raise ValueError("开始日期不能晚于结束日期，结束日期必须早于 UTC 今天。")

    params = {"id": ",".join(US_INDEX_SERIES), "cosd": start.isoformat(), "coed": end.isoformat()}
    endpoint = "https://fred.stlouisfed.org/graph/fredgraph.csv"
    started = datetime.now(timezone.utc)
    response = requests.get(endpoint, params=params, timeout=(15, 60))
    response.raise_for_status()

    output_dir = Path(raw_dir) if raw_dir is not None else Path(__file__).resolve().parent / "raw"
    output_dir.mkdir(parents=True, exist_ok=True)
    retrieved = datetime.now(timezone.utc)
    stem = f"us_indices_daily_close_{retrieved:%Y%m%dT%H%M%SZ}_{uuid4().hex}"
    response_path = output_dir / f"{stem}_response.csv"
    data_path = output_dir / f"{stem}.csv"
    metadata_path = output_dir / f"{stem}_metadata.json"
    # FRED 的多序列导出可能返回超出请求范围的历史，原始正文始终完整保留。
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
        raise ValueError(f"{error} 原始响应已保留：{response_path}") from error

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
        print(f"{series}: {info['valid_observations']} 个收盘值，"
              f"{info['first_valid_date']} 至 {info['last_valid_date']}，"
              f"{info['missing_observations']} 个缺失记录")
        if info["coverage_warning"]:
            print(f"注意：{series} 的实际覆盖明显短于请求区间，详见元数据。")
    return response_path, data_path, metadata_path


def parse_api_day(value):
    """兼容纯日期及 API 返回的日期时间；无时区标签按 UTC 解释。"""
    if not isinstance(value, str):
        raise ValueError("API 的 day 必须是日期或日期时间字符串。")
    try:
        return date.fromisoformat(value)
    except ValueError:
        pass
    try:
        timestamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise ValueError(f"无法识别 API 的 day：{value!r}") from error
    if timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=timezone.utc)
    return timestamp.astimezone(timezone.utc).date()


def validate_gold_data(data):
    """仅校验，不修改接口返回的日期字符串、价格值或精度。"""
    if not isinstance(data, list) or not data:
        raise ValueError("接口没有返回非空的日均价列表")

    days = []
    for index, row in enumerate(data, start=1):
        if not isinstance(row, dict) or not {"day", "avg_price"} <= row.keys():
            raise ValueError(f"第 {index} 条记录缺少 day 或 avg_price")
        try:
            day = parse_api_day(row["day"])
        except ValueError as error:
            raise ValueError(f"第 {index} 条记录日期无效：{row['day']!r}") from error
        price = row["avg_price"]
        detail = (f"第 {index} 条记录（day={row['day']!r}）的 avg_price 无效："
                  f"{price!r}，类型={type(price).__name__}")
        # API 可能以字符串返回数据库小数。Decimal 校验避免丢失原始精度。
        if isinstance(price, bool) or not isinstance(price, (str, int, float)):
            raise ValueError(detail)
        try:
            numeric_price = Decimal(str(price))
        except InvalidOperation as error:
            raise ValueError(detail) from error
        if not numeric_price.is_finite() or numeric_price <= 0:
            raise ValueError(detail)
        # 用解析后的 UTC 日期验证排序和重复；CSV 仍保留原始 day 字符串。
        days.append(day.isoformat())
    if len(set(days)) != len(days) or days != sorted(days):
        raise ValueError("数据日期重复或顺序异常")
    return days


def save_gold_data(data, raw_response, params, raw_dir=None):
    """先保留原始响应；通过校验后另存便于 R 读取的 CSV。"""
    # 使用脚本位置定位 raw，从任意工作目录运行均可。
    raw_dir = Path(raw_dir) if raw_dir is not None else Path(__file__).resolve().parent / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    retrieved = datetime.now(timezone.utc)
    stem = f"gold_daily_average_{retrieved:%Y%m%dT%H%M%SZ}_{uuid4().hex}"
    json_path = raw_dir / f"{stem}.json"
    csv_path = raw_dir / f"{stem}.csv"
    metadata_path = raw_dir / f"{stem}_metadata.json"

    # x 模式拒绝覆盖；JSON 保留响应正文原始字节，CSV 不填补或改写价格。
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
        raise ValueError(f"{error}。未生成 CSV；原始响应已保留在 {json_path}") from error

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
    # UTC 日期生成 Unix 秒级时间戳，避免数字与日期注释不一致。
    startTimestamp = int(datetime(2020, 1, 1, tzinfo=timezone.utc).timestamp())
    endTimestamp = int(datetime(2026, 1, 1, tzinfo=timezone.utc).timestamp())

    api_key = os.environ.get("GOLD_API_KEY")
    if not api_key:
        raise SystemExit("请先在当前终端配置环境变量 GOLD_API_KEY。")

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
    print(f"已保存 {len(data)} 条日均价，实际覆盖 {data[0]['day']} 至 {data[-1]['day']}：")
    for path in paths:
        print(path)
    return data


if __name__ == "__main__":
    data = main()
