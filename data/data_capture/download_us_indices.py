"""独立下载入口：python3 data/download_us_indices.py [--start 日期] [--end 日期]。"""

import argparse

from data.data_capture.download_functions import download_us_indices


def main():
    parser = argparse.ArgumentParser(description="下载 VIX、Nasdaq-100、S&P 500 日收盘值")
    parser.add_argument("--start", default="2020-01-01", help="开始日期，YYYY-MM-DD（包含）")
    parser.add_argument("--end", default="2025-12-31", help="结束日期，YYYY-MM-DD（包含）")
    args = parser.parse_args()
    paths = download_us_indices(start_date=args.start, end_date=args.end)
    print("已保存：")
    for path in paths:
        print(path)


if __name__ == "__main__":
    main()
