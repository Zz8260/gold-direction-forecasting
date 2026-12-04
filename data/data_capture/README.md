# Market data capture

The report uses the [packaged daily market series](../README.md#raw-market-series). The capture tools reproduce acquisition and integrity checks separately. Run the examples from the project root using Python 3.12 with `requests` installed.

## Daily downloaders

| Entry point | Series | Provider and output |
| --- | --- | --- |
| [`download_functions.py`](download_functions.py) | Daily average gold price in USD per troy ounce | Gold API history endpoint. Saves the original JSON body, a two-column CSV, and metadata. |
| [`download_us_indices.py`](download_us_indices.py) | VIX, Nasdaq-100, and S&P 500 closes | FRED. Saves the original response, requested date range, and coverage metadata. |
| [`download_global_indices.py`](download_global_indices.py) | Hang Seng, CSI 300, Nikkei 225, and STOXX Europe 600 closes | Yahoo Finance and Eastmoney. Saves source responses and an outer join using local trading dates. |
| [`download_us_macro.py`](download_us_macro.py) | DXY close and two- and ten-year US Treasury yields | Yahoo Finance and FRED. Saves daily levels, yields, and provenance metadata. |

```sh
python3.12 data/data_capture/download_us_indices.py --start 2020-01-01 --end 2025-12-31
python3.12 data/data_capture/download_global_indices.py --start 2020-01-01 --end 2025-12-31
python3.12 data/data_capture/download_us_macro.py --start 2020-01-01 --end 2025-12-31
```

The date flags are inclusive. The end date must precede the current UTC date. The international equity downloader can reuse an existing Eastmoney response with `--csi300-response PATH`. Captures write uniquely named snapshots and metadata in [`data/raw/`](../raw/). Missing observations retain the provider's representation in the snapshots.

The gold entry point uses a configured `GOLD_API_KEY` environment variable. It requests UTC daily averages for XAU. The included 2010–2025 gold series is the model input. See the [Gold API history documentation](https://gold-api.com/llms.txt).

## Series definitions

| CSV series | Meaning | Source identifier and time convention |
| --- | --- | --- |
| `avg_price` | Gold daily average, USD per troy ounce | Gold API XAU, UTC day |
| `HSI` | Hang Seng Index closing level, HKD basis | Yahoo Finance `^HSI`, Hong Kong trading date |
| `CSI300` | CSI 300 unadjusted closing level, CNY basis | Eastmoney `1.000300`, Shanghai trading date |
| `NIKKEI225` | Nikkei 225 closing level, JPY basis | Yahoo Finance `^N225`, Tokyo trading date |
| `STOXX600` | STOXX Europe 600 closing level, EUR basis | Yahoo Finance `^STOXX`, Europe/Zurich trading date |
| `SP500` | S&P 500 price index closing level | FRED `SP500` and Yahoo Finance `^GSPC` |
| `NASDAQ100` | Nasdaq-100 closing level | FRED `NASDAQ100` |
| `VIX` | Cboe Volatility Index closing level | FRED `VIXCLS` |
| `DXY` | US Dollar Index closing level | Yahoo Finance `DX-Y.NYB`, New York observation date |
| `DGS2`, `DGS10` | US Treasury constant-maturity yields, percent per year | Federal Reserve H.15 via FRED |

## Standardization and history extension

[`standardize_raw_files.py`](standardize_raw_files.py) splits older combined snapshots into the canonical per-series CSV and JSON files. It verifies the exact date and value strings before archiving the original snapshots locally. This migration utility is intended for workspaces containing the old snapshot layout.

[`extend_raw_history.py`](extend_raw_history.py) added the 2010–2019 observations to the existing series. It validates overlap between providers, preserves the original rows, and records the supplemental sources and results under [`reports/`](../../reports/README.md). The S&P 500 backfill compares FRED with Yahoo's matching price index. The CSI 300 backfill compares Tencent's unadjusted `sh000300` series with the Eastmoney overlap.

Separate IMF monthly gold observations are included as background from [DBnomics](https://db.nomics.world/IMF/PCPS/M.W00.PGOLD.USD). The original market-data providers' usage terms apply.
