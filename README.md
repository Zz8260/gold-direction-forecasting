# 黄金价格方向预测

使用黄金历史收益、全球股指和宏观指标，预测下一次观测的黄金日均价是否上涨。项目在按时间划分的样本上比较逻辑回归、L1/L2 正则化和 XGBoost。

- [研究报告](R/report.html)和 [R Markdown 源码](R/report.Rmd)
- [英文汇报 PDF](outputs/pdf/gold_direction_presentation.pdf)和 [LaTeX 源码](outputs/pdf/gold_direction_presentation.tex)

## 复现报告

使用 R、Pandoc（可随 RStudio 安装）和 Python 3.12。在项目根目录运行以下命令。

```sh
python3.12 -m pip install -r R/requirements-report.txt
Rscript --vanilla -e 'install.packages(c("rmarkdown", "knitr"), repos="https://cloud.r-project.org")'
Rscript --vanilla R/render_report.R
```

首次运行需要安装依赖。报告读取项目中的 CSV 数据，渲染时会重跑模型并生成 `R/report.html`。依赖和渲染选项见[研究报告的复现说明](R/report.html#reproducing-the-report)。

## 目录

- `R/`：分析脚本。
- `data/raw/`：原始数据，保持不变。
- `data/processed/`：清洗、转换后的数据。
- `outputs/`：统计表、模型结果、图表及运行环境记录。

## 原始数据命名

`data/raw/` 按指标使用 `<index_name>_raw.csv` 与 `<index_name>_raw.json`，
例如 `gold_raw.csv`、`hsi_raw.csv`；JSON 为对应数据的说明。
日期、数值与缺失值沿用原始数据文件。各市场数据适用原提供商的使用条款。

完整指标列表、下载入口、数据口径和限制见[数据下载说明](data/data_capture/README.md)。
