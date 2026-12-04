"""下载美元指数 DXY 和美国2/10年期国债日收益率，只输出 CSV 与说明 JSON。"""

import argparse

from data.data_capture.download_functions import download_us_macro


def main():
    parser = argparse.ArgumentParser(description="下载 DXY、DGS2、DGS10 日频历史数据")
    parser.add_argument("--start", default="2020-01-01", help="开始日期，YYYY-MM-DD（包含）")
    parser.add_argument("--end", default="2025-12-31", help="结束日期，YYYY-MM-DD（包含）")
    args = parser.parse_args()
    for path in download_us_macro(args.start, args.end):
        print(path)


if __name__ == "__main__":
    main()
