"""下载恒生、沪深300、日经225和 STOXX Europe 600 日收盘价。"""

import argparse

from data.data_capture.download_functions import download_global_indices


def main():
    parser = argparse.ArgumentParser(description="下载四个国际股票指数的日收盘点位")
    parser.add_argument("--start", default="2020-01-01", help="开始日期，YYYY-MM-DD（包含）")
    parser.add_argument("--end", default="2025-12-31", help="结束日期，YYYY-MM-DD（包含）")
    parser.add_argument("--csi300-response", help="可选：已下载的东方财富沪深300原始 JSON 路径")
    args = parser.parse_args()
    paths = download_global_indices(args.start, args.end, csi300_response=args.csi300_response)
    print("已保存：")
    for path in paths:
        print(path)


if __name__ == "__main__":
    main()
