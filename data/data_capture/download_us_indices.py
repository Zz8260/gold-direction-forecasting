"""Download US indices with optional --start and --end dates."""

import argparse

if __package__:
    from .download_functions import download_us_indices
else:
    from download_functions import download_us_indices


def main():
    parser = argparse.ArgumentParser(description="Download daily VIX, Nasdaq-100, and S&P 500 closes.")
    parser.add_argument("--start", default="2020-01-01", help="Inclusive start date (YYYY-MM-DD)")
    parser.add_argument("--end", default="2025-12-31", help="Inclusive end date (YYYY-MM-DD)")
    args = parser.parse_args()
    paths = download_us_indices(start_date=args.start, end_date=args.end)
    print("Saved files")
    for path in paths:
        print(path)


if __name__ == "__main__":
    main()
