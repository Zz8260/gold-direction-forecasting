# 数据下载

## 当前 raw 文件命名

已按每个指标拆分，统一使用 **`<index_name>_raw.csv`** 和
**`<index_name>_raw.json`**，均直接位于 `data/raw/`，不另建指标子目录。
JSON 是对应 CSV 的字段、口径、来源、缺失情况和哈希说明。

| 文件名前缀 | 指标 | CSV 数值列 |
| --- | --- | --- |
| `gold` | 黄金日均价 | `avg_price` |
| `hsi` | 恒生指数 | `HSI` |
| `csi300` | 沪深300 | `CSI300` |
| `nikkei225` | 日经225 | `NIKKEI225` |
| `stoxx600` | STOXX Europe 600 | `STOXX600` |
| `vix` | VIX | `VIXCLS` |
| `nasdaq100` | Nasdaq-100 | `NASDAQ100` |
| `sp500` | S&P 500 | `SP500` |
| `dxy` | 美元指数 | `DXY` |
| `dgs2` | 美国2年期国债收益率 | `DGS2` |
| `dgs10` | 美国10年期国债收益率 | `DGS10` |

日期列沿用源字段：黄金为 `day`，其余为 `observation_date`。
拆分保留每一行原始日期、价格字符串及空值标记，不填补或计算回报。
同组来源的独立指标保留原合并表的全部日期，因此行数不等于有效值数量。

旧合并文件、API 原始响应和原说明完整归档在
`data/archive/raw_before_standardization_*/`，附 SHA256 清单。
每个新说明 JSON 的 `archived_source_csv` 等路径均相对于 `data/raw/`。
历史原始文件未被删除或改写；黄金原始 API JSON 也在归档中保留。
本次整理工具为 `data/standardize_raw_files.py`。

以下下载入口仍使用原有的时间戳快照命名；下文描述的是下载时的输出，
当前已整理文件以本节固定命名为准。

## 美元指数与美国国债收益率

函数：`download_functions.py` 中的 `download_us_macro()`；独立入口为
`download_us_macro.py`。默认下载 2020–2025 年，无需 API key。

```sh
python3 data/download_us_macro.py
python3 data/download_us_macro.py --start 2020-01-01 --end 2025-12-31
```

| CSV 列 | 数据口径 | 来源 |
| --- | --- | --- |
| `observation_date` | 美国市场观测日期，不代表发布时间 | — |
| `DXY` | 美元指数每日收盘点位，`DX-Y.NYB`，按 America/New_York 解析日期 | [Yahoo Finance](https://finance.yahoo.com/quote/DX-Y.NYB/history/) |
| `DGS2` | 2年期固定期限美国国债每日市场收益率，年化百分数 | [美联储 H.15 / FRED](https://fred.stlouisfed.org/series/DGS2) |
| `DGS10` | 10年期固定期限美国国债每日市场收益率，年化百分数 | [美联储 H.15 / FRED](https://fred.stlouisfed.org/series/DGS10) |

国债列 `4.25` 表示年化 **4.25%**，不是 0.0425，也不是债券价格或投资收益率。
DXY 是美元指数本身；未替换成美元指数期货、ETF 或 FRED 的广义贸易加权美元指数。

每次只在 `raw/` 创建一个 `us_macro_daily_*.csv` 和一个 `_metadata.json`，
保留已有文件。说明 JSON 包含来源、字段定义、请求参数、实际覆盖、缺失计数、
HTTP 响应哈希、CSV 哈希及耗时；不额外保存原始响应文件。

按美国观测日期外连接；源数据的空值、假日和未返回值在 CSV 中留空，
不填补、不补零、不计算回报。若三个序列在某些源日期上均缺失，仍保留该日期，
计入元数据的 `all_series_missing_rows`，总行数不等于有效交易日数。
日收益率的观测时点与 DXY 收盘时点不应直接视为一致；后续预测建模须另行核验
真实发布时间。结束日期必须早于 UTC 今天；连接中断/超时最多重试一次。

## 国际指数日收盘值

函数：`download_functions.py` 中的 `download_global_indices()`；
独立调用入口：`download_global_indices.py`。默认与已有数据一致，覆盖 2020–2025 年。

```sh
python3 data/download_global_indices.py
python3 data/download_global_indices.py --start 2020-01-01 --end 2025-12-31
# 东方财富暂时断线时，可重用此前成功下载的原始响应（仍会验证代码和覆盖）：
python3 data/download_global_indices.py --csi300-response /path/to/CSI300_response.json
```

依赖 Python 3.9+（使用标准库 `zoneinfo`）和已有的 `requests`，无需 API key。
起止日期均包含，结束日期必须早于 UTC 今天。

| CSV 列 | 指数及来源代码 | 分发方 | 币种口径 | 本地交易日期时区 |
| --- | --- | --- | --- | --- |
| `HSI` | Hang Seng Index，`^HSI` | Yahoo Finance | HKD | Asia/Hong_Kong |
| `CSI300` | 沪深300，`000300` / `secid=1.000300` | 东方财富 | CNY | Asia/Shanghai |
| `NIKKEI225` | Nikkei 225，`^N225` | Yahoo Finance | JPY | Asia/Tokyo |
| `STOXX600` | STOXX Europe 600，`^STOXX` | Yahoo Finance | EUR | Europe/Zurich |

数值是指数点位；币种仅说明指数计价口径，没有转换为美元。
Yahoo 使用 `quote.close`，不使用 `adjclose`；东方财富使用 `klt=101` 日线、
`fqt=0` 未复权以及 `f53` 收盘字段。使用的是指数本身，没有换成 ETF 或期货。

2026-11-24 实测：Yahoo 的沪深300代码 `000300.SS` 和 `399300.SZ`
都返回空历史，因此采用东方财富的同一沪深300指数。该替代及理由也记录在元数据。
Yahoo/东方财富提供公开端点，但不是具有稳定访问承诺的正式授权 API。

每次运行在 `data/raw/` 创建：四个市场各一份 `_response.json`、一份区间合并
CSV，以及一份 `_metadata.json`。原始响应逐字节保留，所有文件名带 UTC 时间及
唯一编号，不覆盖已有数据。任何市场下载/验证失败时会保留诊断，并停止生成合并 CSV。
对连接中断/超时最多重试一次，不自动重试 HTTP 认证或限流响应。
使用 `--csi300-response` 时会在元数据注明缓存读取及原文件时间，不伪称本次联网下载。

合并 CSV 的 `observation_date` 是各市场各自的本地交易日标签；按日期外连接，
缺失值留空，不前向填充、不补零，不强制共同交易日。元数据逐市场记录实际覆盖、
有效点数、空收盘值、长间隔、来源代码、时区及覆盖不足提醒。
同一天的亚洲、欧洲、美洲价格并非同时可知，日线时间戳也不等于最终收盘值的
发布时间；后续预测分析仍须单独建立信息可得性规则。

指数定义与来源：

- [恒生指数](https://finance.yahoo.com/quote/%5EHSI/history/)
- [沪深300编制方法（含上海000300、深圳399300发布代码）](https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/indices/detail/files/zh_CN/000300_Index_Methodology_cn.pdf)
- [东方财富沪深300](https://quote.eastmoney.com/zs000300.html)
- [日经225](https://finance.yahoo.com/quote/%5EN225/history/)
- [STOXX Europe 600 官方说明](https://stoxx.com/index/SXXP/factsheet/)

免费访问不代表可无条件再分发，使用时应遵守原指数及分发方条款。

## 美国指数日收盘值

函数位于 `download_functions.py`：
`download_us_indices(start_date="2020-01-01", end_date="2025-12-31", raw_dir=None)`。
独立入口为 `download_us_indices.py`，导入函数不会触发黄金下载。

```sh
python3 data/download_us_indices.py
# 自定义日期：起止日期均包含，结束日期必须早于 UTC 今天。
python3 data/download_us_indices.py --start 2020-01-01 --end 2025-12-31
```

依赖 Python 3 和 `requests`（与黄金脚本相同），无需额外 API key。
使用 FRED 的公开 CSV 导出端点 `https://fred.stlouisfed.org/graph/fredgraph.csv`。

| CSV 列 | 指数 | 来源说明 |
| --- | --- | --- |
| `observation_date` | 美国市场观测日期 | 不代表 UTC 发布时点 |
| `VIXCLS` | Cboe VIX 收盘值 | [FRED / Cboe](https://fred.stlouisfed.org/series/VIXCLS) |
| `NASDAQ100` | Nasdaq-100 收盘值 | [FRED / Nasdaq](https://fred.stlouisfed.org/series/NASDAQ100) |
| `SP500` | S&P 500 价格指数收盘值 | [FRED / S&P DJI](https://fred.stlouisfed.org/series/SP500) |

按用户选择使用 Nasdaq-100。三个序列的单位为指数点位，VIX 不是美元价格；
这些数据也不是 ETF 价格或含分红的总回报指数。

每次运行在 `raw/` 创建带时间及唯一编号的三个文件：

- `us_indices_daily_close_*_response.csv`：HTTP 原始响应，逐字节保留。
- `us_indices_daily_close_*.csv`：仅截取请求日期范围，保持原字段和数值精度。
- `us_indices_daily_close_*_metadata.json`：来源、覆盖范围、有效/缺失条数、耗时和验证状态。

FRED 的多序列导出实测可能返回超出请求区间的完整历史，因此另存区间 CSV。
假日/未发布值保留为空或 `.`，不补零、不前向填充、不强制三者共同有效。
FRED 的 S&P 500 仅提供滚动十年日数据，扩大至 2005 年可能无法覆盖；
元数据按序列记录实际有效日期，覆盖明显不足时会提示。

股指日期是美国市场日期，VIX 收盘/发布时间需单独核验，不能与黄金 UTC
日均价直接视为同一信息时点。原指数提供方使用与再分发条款见上述来源页。

## 日均价格（接口已找到，真实请求返回 HTTP 401）

Gold API 的[官方接口说明](https://gold-api.com/llms.txt)支持
`GET https://api.gold-api.com/history`，参数 `symbol=XAU`、`groupBy=day`、
`aggregation=avg`、`orderBy=asc`，返回 `day` 和 `avg_price`。
单位是美元/金衡盎司，按 UTC 日聚合，属于供应商日内观测平均价，
不是每日收盘价；官方说明没有交代采样频率、底层数据商或平均权重。

[免费层](https://gold-api.com/pricing)允许历史和 OHLC 接口合计每小时 10 次请求，
需要免费账户的 key（请求头 `x-api-key`）。请在本机环境变量 `GOLD_API_KEY`
中配置密钥，不要写入项目文件。然后运行：

```sh
Rscript --vanilla data/download_gold_daily.R
# 或指定已完成 UTC 日的范围：
Rscript --vanilla data/download_gold_daily.R 2005-01-01 2026-11-22
```

脚本发起一次历史请求，保存原始 JSON、原始字段 CSV 和来源/覆盖/缺日记录，
每次使用新文件名。不会把当日未完成数据混入历史，不覆盖月度数据。
**2026-11-23 已用用户提供的 key 进行一次真实历史请求，接口返回 HTTP 401（认证未通过）。**
密钥仅用于该次进程的请求头，没有保存到项目文件或持久环境配置。
未下载到有效日均价，也未将错误响应写入 raw；尚不能确认历史覆盖和数据质量。
请在供应商账户确认该密钥有效且允许访问历史接口，再于本机配置后重试。
实际覆盖必须以成功下载后的 metadata 为准；不会自动更改付费计划或购买额度。

2026-11-23 的其他来源实测：

- Dukascopy 日线接口和年度归档返回 HTTP 429，未获取可用数据。
- Standard Bullion 的 `range=5y` 虽标记 daily，但 595 个点的中位间隔为 3 天；
  请求 2025 全年时，返回数据实际覆盖 2025-11 至 2026-11，超出请求边界。
  因频率与日期边界验证未通过，没有写入 raw 作为有效价格数据。

## 已下载的 IMF 月均价格

在项目根目录执行：

```sh
Rscript --vanilla data/download_gold.R
```

依赖 R 软件包 `curl` 和 `jsonlite`（当前机器已安装）。无需 API key。
脚本通过自身路径定位 `data/raw`，也支持从其他目录使用脚本绝对路径运行。

## 数据口径

- 原始提供方：[IMF Primary Commodity Price System](https://data.imf.org/en/Datasets/PCPS)。
- 分发方：[DBnomics](https://db.nomics.world/IMF/PCPS/M.W00.PGOLD.USD)。
- API：`https://api.db.nomics.world/v22/series/IMF/PCPS/M.W00.PGOLD.USD?observations=1`。
- 全球黄金价格，美元/金衡盎司，名义月平均价；保留接口提供的全部历史。
- CSV 的 `period` 是观测月份（YYYY-MM），`price_usd_per_troy_ounce` 是原始价格。
- 月份标签不是实际发布日期，也不是当月第一天即可获知的价格。

每次运行在 `raw/` 创建带 UTC 时间和进程编号的三个文件：原始 API JSON、
直接提取原始月份和价格的 CSV，以及含来源、覆盖期、缺失情况、软件包版本、
耗时和 MD5 校验值的 metadata JSON。原始响应不改写，已有文件不覆盖。
不填补缺失值、不插值、不进行收益率计算。

## 当前可用性与限制

2026-11-23 实测：该镜像覆盖 **1990-01 至 2025-06**，共 **426** 个月，
原始提供方更新标记为 2025-07-15。该镜像明显滞后，不能称为最新实时金价。
脚本在最新观测月份距离下载日超过 120 天时给出提醒。

这份月度历史序列可作背景数据，不能直接替代项目所需的日频 GLD 收益或
用于跨市场日频领先滞后检验。没有用期货或 ETF 价格替代现货金价。

已尝试的其他来源：Stooq XAUUSD 的 CSV 接口目前返回浏览器验证 HTML；
LBMA 历史数据有访问授权要求，DBnomics 已撤下相关序列。
本脚本不会自动切换到口径不同的数据源。

资料与条款：

- [IMF 条款](https://www.imf.org/external/terms.htm)
- [LBMA 数据说明](https://www.lbma.org.uk/prices-and-data/lbma-precious-metal-prices)
- [DBnomics 撤下 LBMA 数据的公告](https://dbnomics.discourse.group/t/removal-of-lbma-datasets/999)

免费访问不表示数据没有使用条件；引用时请同时注明 IMF 和 DBnomics。
