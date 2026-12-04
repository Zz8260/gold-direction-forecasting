"""Download daily closes for Hang Seng, CSI 300, Nikkei 225, and STOXX Europe 600."""

import argparse

if __package__:
    from .download_functions import download_global_indices
else:
    from download_functions import download_global_indices


def main():
    parser = argparse.ArgumentParser(description="Download daily closing levels for four international equity indices.")
    parser.add_argument("--start", default="2020-01-01", help="Inclusive start date (YYYY-MM-DD)")
    parser.add_argument("--end", default="2025-12-31", help="Inclusive end date (YYYY-MM-DD)")
    parser.add_argument("--csi300-response", help="Optional path to an existing Eastmoney CSI 300 JSON response.")
    args = parser.parse_args()
    paths = download_global_indices(args.start, args.end, csi300_response=args.csi300_response)
    print("Saved files")
    for path in paths:
        print(path)


if __name__ == "__main__":
    main()
