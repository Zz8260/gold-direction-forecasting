"""Download DXY closes and 2- and 10-year Treasury yields as CSV and metadata."""

import argparse

if __package__:
    from .download_functions import download_us_macro
else:
    from download_functions import download_us_macro


def main():
    parser = argparse.ArgumentParser(description="Download daily DXY, DGS2, and DGS10 data.")
    parser.add_argument("--start", default="2020-01-01", help="Inclusive start date (YYYY-MM-DD)")
    parser.add_argument("--end", default="2025-12-31", help="Inclusive end date (YYYY-MM-DD)")
    args = parser.parse_args()
    for path in download_us_macro(args.start, args.end):
        print(path)


if __name__ == "__main__":
    main()
