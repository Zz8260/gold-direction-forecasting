"""仅给现有 *_raw.csv 前补 2010–2019 历史；原记录及文件格式原样保留。

运行：python3 data/data_capture/extend_raw_history.py
黄金需要当前终端的 GOLD_API_KEY；可单独补：--only gold。
所有原文件和新 API 响应保存在 data/archive/history_extension_*，报告在 reports/。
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
    """FRED 混合 daily/daily-close 频率时会返回分表 ZIP，而非单 CSV。"""
    if body.startswith(b"PK\x03\x04"):
        with ZipFile(io.BytesIO(body)) as archive:
            tables = [parse_csv(archive.read(name)) for name in archive.namelist() if name.endswith(".csv")]
    else:
        tables = [parse_csv(body)]
    result = {}
    for name, code in codes.items():
        matches = [(fields, rows) for fields, rows in tables if fields and code in fields]
        if len(matches) != 1 or matches[0][0][0] != "observation_date":
            raise ValueError(f"FRED 缺少或重复指标 {code}")
        rows = matches[0][1]
        days = [row["observation_date"] for row in rows]
        if days != sorted(set(days)):
            raise ValueError(f"FRED {code} 日期重复或未排序")
        result[name] = {row["observation_date"]: (None if row[code] in ("", ".") else row[code])
                        for row in rows if START.isoformat() <= row["observation_date"] <= END.isoformat()}
    return result


def parse_csi300_tencent(body):
    payload = json.loads(body)
    if payload.get("code") != 0:
        raise ValueError("腾讯沪深300响应状态异常")
    data = payload["data"]["sh000300"]
    quote_data = data["qt"]["sh000300"]
    if quote_data[1:3] != ["沪深300", "000300"] or not data.get("day"):
        raise ValueError("腾讯返回了错误指数或非不复权日线")
    rows = data["day"]
    days = [row[0] for row in rows]
    for day in days:
        date.fromisoformat(day)
    if days != sorted(set(days)):
        raise ValueError("腾讯沪深300日期重复或未排序")
    return {row[0]: row[2] for row in rows}


def fetch_csi300_tencent(cache, old_bytes, failure):
    history, sources = {}, []
    # 每页最多640条，按两年取一页；另取2020年作原数据重叠期验证。
    for year in (2011, 2013, 2015, 2017, 2019, 2020):
        params = {"param": f"sh000300,day,{year-1}-01-01,{year}-12-31,640,"}
        body, source = fetch("https://proxy.finance.qq.com/ifzqgtimg/appstock/app/newfqkline/get", params, cache)
        values = parse_csi300_tencent(body)
        for day, value in values.items():
            if day in history and history[day] != value:
                raise ValueError("腾讯分页重叠记录不一致")
            history[day] = value
        sources.append(source)
    fields, old_rows = parse_csv(old_bytes)
    overlap = [(row[fields[0]], row[fields[1]]) for row in old_rows
               if row[fields[0]] in history and row[fields[1]] not in ("", ".", "NA")]
    differences = [abs(Decimal(value)-Decimal(history[day])) for day, value in overlap]
    if len(overlap) < 100 or max(differences) > Decimal("0.011"):
        raise ValueError("沪深300腾讯/原东方财富重叠期验证失败，原文件不变")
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
    """原 CSV 正文逐字节保留，仅在表头后插入早期行。"""
    columns, old_rows = parse_csv(old_bytes)
    if len(columns) != 2 or not old_rows:
        raise ValueError("预期现有 CSV 有日期和指标两列，且非空。")
    old_dates = [date.fromisoformat(row[columns[0]][:10]) for row in old_rows]
    if len(set(old_dates)) != len(old_dates) or old_dates != sorted(old_dates):
        raise ValueError("原日期重复或未排序，停止以避免改写原记录。")
    if min(old_dates) < date(2020, 1, 1):
        raise ValueError("已有早期历史，需单独核对覆盖，不重复插入。")
    dates = sorted(day for day in rows_by_date if START.isoformat() <= day <= END.isoformat())
    valid = [day for day in dates if rows_by_date[day] is not None]
    if not valid or date.fromisoformat(valid[0]) > date(2010, 1, 15) or date.fromisoformat(valid[-1]) < date(2019, 12, 15):
        raise ValueError("来源未覆盖完整的 2010–2019 区间，不写入残缺扩展。")
    output = io.StringIO(newline="")
    newline = "\r\n" if b"\r\n" in old_bytes else "\n"
    writer = csv.writer(output, lineterminator=newline)
    for day in dates:
        value = rows_by_date[day]
        date_text = day + " 00:00:00" if len(old_rows[0][columns[0]]) == 19 else day
        if value is None:
            value = ""
        elif name == "sp500":
            # 原 FRED SP500 以两位小数发布；Yahoo 同一价格指数按此精度输出。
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
    meta["description_zh"] += f" 历史扩展至2010–2025；原有记录不变；2010–2019补充来源、原始响应及验证见 {report_path}。source_details 保留初次下载信息。"
    if name == "sp500":
        meta["description_zh"] += " 补充期优先使用FRED可获得的历史，更早部分使用Yahoo ^GSPC同一S&P500价格指数，两位小数；跨来源差异记录于报告，原2020–2025记录未改写。"
    elif name == "csi300":
        meta["description_zh"] += " 东方财富连接不可用时，使用经2020年重叠期验证的腾讯sh000300不复权指数收盘点位；实际来源见报告。"
    assert list(meta) == list(old), "JSON 顶层字段不允许变化"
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
    # 先备份所有目标文件，防止后续覆盖或元数据变化不可追溯。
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
                report["series"][name] = {"status": "not_extended", "reason": "已有部分早期记录但未覆盖2010，需单独合并；未覆盖原文件。"}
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
                    raise ValueError(f"FRED 请求失败：{fred_error}")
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
                        raise ValueError(f"S&P500 跨来源重叠期核对需要 FRED：{fred_error}")
                    reference = fred[0]["sp500_check"]
                    overlaps = [day for day, value in reference.items()
                                if value is not None and history.get(day) is not None]
                    differences = [abs(Decimal(reference[day])-Decimal(str(history[day]))) for day in overlaps]
                    mismatches = [{"day": day, "FRED": reference[day], "Yahoo": str(history[day])}
                                  for day, difference in zip(overlaps, differences) if difference > Decimal("0.011")]
                    if (len(overlaps) < 100 or len(mismatches)/len(overlaps) > 0.01
                            or any(difference / Decimal(reference[day]) > Decimal("0.001")
                                   for day, difference in zip(overlaps, differences))):
                        raise ValueError("S&P500 Yahoo/FRED 重叠期核对未通过，原文件不变。")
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
                    raise ValueError("当前进程没有 GOLD_API_KEY；黄金保持原样，请在已配置有效密钥的终端用 --only gold 补下载。")
                params = {"symbol": "XAU", "startTimestamp": 1262304000, "endTimestamp": 1577836799,
                          "groupBy": "day", "aggregation": "avg", "orderBy": "asc"}
                body, source_info = fetch("https://api.gold-api.com/history", params, cache, api_key=key)
                payload = json.loads(body, parse_float=Decimal)
                if not isinstance(payload, list) or not payload:
                    raise ValueError("黄金返回空数据或非列表响应。")
                history = {}
                for row in payload:
                    day = row["day"][:10]
                    date.fromisoformat(day)
                    if day in history:
                        raise ValueError("黄金历史日期重复。")
                    history[day] = row["avg_price"]
                source_info.update(provider="Gold API", aggregation="UTC daily average")
            else:
                raise ValueError(f"未配置来源：{name}")
            for value in history.values():
                if value is not None and (not Decimal(str(value)).is_finite() or (name not in ("dgs2", "dgs10") and Decimal(str(value)) <= 0)):
                    raise ValueError("补充历史包含非法数值。")
            new_bytes, combined, added = prepare_extension(old_bytes, history, name)
            old_meta = json.loads(old_meta_bytes)
            meta = update_metadata(old_meta, combined, new_bytes, str(report_path.relative_to(root)), name)
            new_meta_bytes = (json.dumps(meta, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
            path, meta_path = raw / f"{name}_raw.csv", raw / f"{name}_raw.json"
            if path.read_bytes() != old_bytes or meta_path.read_bytes() != old_meta_bytes:
                raise ValueError("下载期间原文件发生变化，停止写入以保留用户修改。")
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
            print(f"{name}: 新增 {added} 行，总计 {len(combined)} 行；原记录原样保留。", flush=True)
        except (requests.RequestException, ValueError, KeyError, TypeError, ArithmeticError) as error:
            report["series"][name] = {"status": "not_extended", "reason": str(error)}
            print(f"{name}: 未扩展，{error}", flush=True)
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    report["elapsed_seconds"] = (datetime.now(timezone.utc)-started).total_seconds()
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"扩展报告：{report_path}")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", nargs="+", choices=NAMES, help="仅补指定指标；默认全部")
    parser.add_argument("--response-cache", help="复用先前运行的 responses 目录，避免重复下载")
    args = parser.parse_args()
    result = extend_history(args.only, args.response_cache)
    if any(info["status"] == "not_extended" for info in result["series"].values()):
        raise SystemExit(1)
