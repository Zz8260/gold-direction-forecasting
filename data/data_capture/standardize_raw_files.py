"""Split and standardize existing raw files offline, preserving source dates, values, and missing markers."""

import argparse
import csv
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
import shutil
import tempfile
from uuid import uuid4


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        return reader.fieldnames, list(reader)


def latest_dataset(raw, prefix):
    for path in sorted(raw.glob(prefix + "*_metadata.json"), reverse=True):
        meta = json.loads(path.read_text(encoding="utf-8"))
        csv_path = raw / meta.get("data_file", path.name.replace("_metadata.json", ".csv"))
        if meta.get("validation_status") == "passed" and csv_path.is_file():
            return csv_path, path, meta
    raise FileNotFoundError(f"The {prefix} snapshot or its metadata is missing.")


def standardize_raw_files(data_dir=None, split_all=True):
    data_dir = Path(data_dir) if data_dir is not None else Path(__file__).resolve().parents[1]
    raw = data_dir / "raw"
    international = latest_dataset(raw, "global_indices_daily_close_")
    american = latest_dataset(raw, "us_indices_daily_close_")
    macro = latest_dataset(raw, "us_macro_daily_")
    gold_meta_paths = sorted(raw.glob("gold_daily_average_*_metadata.json"), reverse=True)
    if not gold_meta_paths or not (raw / "gold_daily_avg.csv").is_file():
        raise FileNotFoundError("The gold CSV or its metadata is missing.")
    gold_meta_path = gold_meta_paths[0]
    gold = (raw / "gold_daily_avg.csv", gold_meta_path,
            json.loads(gold_meta_path.read_text(encoding="utf-8")))

    # Each entry names the output, data group, date, and value columns. None keeps a combined table.
    plan = [("gold", gold, "day", "avg_price")]
    plan += [(name, international, "observation_date", column) for name, column in (
        ("hsi", "HSI"), ("csi300", "CSI300"),
        ("nikkei225", "NIKKEI225"), ("stoxx600", "STOXX600"))]
    if split_all:
        plan += [(name, american, "observation_date", column) for name, column in (
            ("vix", "VIXCLS"), ("nasdaq100", "NASDAQ100"), ("sp500", "SP500"))]
        plan += [(name, macro, "observation_date", column) for name, column in (
            ("dxy", "DXY"), ("dgs2", "DGS2"), ("dgs10", "DGS10"))]
    else:
        plan += [("us_indices", american, "observation_date", None),
                 ("us_macro", macro, "observation_date", None)]

    old_files = sorted(path for path in raw.iterdir() if path.suffix in (".csv", ".json"))
    known = {gold[0], gold[1], raw / "gold_daily_avg.json"}
    known.update(path for path in old_files if path.name.startswith((
        "global_indices_daily_close_", "us_indices_daily_close_", "us_macro_daily_")))
    if set(old_files) - known:
        raise ValueError("Unrecognized files are present in the raw directory. Standardization stopped.")
    if any(path.is_symlink() or not path.is_file() for path in old_files):
        raise ValueError("Standardization requires regular files.")
    old_hashes = {path.name: sha256(path) for path in old_files}
    now = datetime.now(timezone.utc)
    archive_name = f"raw_before_standardization_{now:%Y%m%dT%H%M%SZ}_{uuid4().hex}"
    archive = data_dir / "archive" / archive_name
    new_names = [f"{name}_raw{extension}" for name, *_ in plan for extension in (".csv", ".json")]
    if any((raw / name).exists() for name in new_names):
        raise FileExistsError("A standardized output already exists. Standardization stopped.")

    with tempfile.TemporaryDirectory(prefix="raw_staging_", dir=data_dir) as temporary:
        stage = Path(temporary)
        for name, (source, meta_path, meta), date_column, value_column in plan:
            columns, rows = read_csv(source)
            selected_columns = [date_column, value_column] if value_column else columns
            if not set(selected_columns) <= set(columns):
                raise ValueError(f"{source.name} is missing one or more required columns: {selected_columns}")
            if len(rows) != meta["rows"]:
                raise ValueError(f"{source.name} has a row count that differs from its metadata.")
            output = stage / f"{name}_raw.csv"
            if selected_columns == columns:
                shutil.copyfile(source, output)
            else:
                with output.open("x", encoding="utf-8", newline="") as file:
                    writer = csv.DictWriter(file, fieldnames=selected_columns, extrasaction="ignore")
                    writer.writeheader()
                    writer.writerows(rows)
            # Compare rows as strings to preserve trailing zeros, dates, and missing markers.
            saved_columns, saved = read_csv(output)
            expected = [{key: row[key] for key in selected_columns} for row in rows]
            if saved_columns != selected_columns or saved != expected:
                raise ValueError(f"{name} differs from the source after splitting.")
            details = dict(meta.get("series", {}).get(value_column, {})) if value_column else {}
            for key in ("raw_response_file", "cached_response_path"):
                details.pop(key, None)
            valid = ([row for row in rows if row[value_column] not in ("", ".", "NA")]
                     if value_column else rows)
            description = {
                "dataset": name, "data_file": output.name,
                "description_zh": "The series was split from the original snapshot. This JSON describes the columns and provenance.",
                "columns": {date_column: "Provider observation date in the original format.",
                            **{key: meta.get("columns", {}).get(key, key) for key in selected_columns if key != date_column}},
                "rows": len(rows), "valid_observations": len(valid),
                "missing_observations": len(rows) - len(valid),
                "first_valid_date": valid[0][date_column] if valid else None,
                "last_valid_date": valid[-1][date_column] if valid else None,
                "frequency": "daily average" if name == "gold" else meta.get("frequency", "daily close"),
                "unit": details.get("unit", meta.get("unit", "USD per troy ounce" if name == "gold" else "index points")),
                "provider": details.get("provider", meta.get("provider")),
                "source_details": details,
                "limitations": meta.get("limitations", []),
                "source_retrieved_at_utc": meta.get("retrieved_at_utc", meta.get("created_at_utc")),
                "organized_at_utc": now.isoformat(),
                "archived_source_csv": f"../archive/{archive_name}/{source.name}",
                "archived_source_metadata": f"../archive/{archive_name}/{meta_path.name}",
                "source_csv_sha256": sha256(source), "csv_sha256": sha256(output),
            }
            if name == "gold":
                description["source_details"] = meta
                description["archived_api_response"] = f"../archive/{archive_name}/gold_daily_avg.json"
            (stage / f"{name}_raw.json").write_text(
                json.dumps(description, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        # Verify all outputs before archiving the originals. Restore the original layout if the move fails.
        archive.mkdir(parents=True, exist_ok=False)
        moved, installed = [], []
        try:
            for path in old_files:
                path.rename(archive / path.name)
                moved.append(path.name)
            for name in new_names:
                (stage / name).rename(raw / name)
                installed.append(name)
            assert all(sha256(archive / name) == digest for name, digest in old_hashes.items())
            for name, *_ in plan:
                metadata = json.loads((raw / f"{name}_raw.json").read_text())
                assert sha256(raw / f"{name}_raw.csv") == metadata["csv_sha256"]
        except Exception:
            for name in installed:
                (raw / name).rename(stage / name)
            for name in moved:
                (archive / name).rename(raw / name)
            raise
        (archive / "manifest.json").write_text(json.dumps({
            "organized_at_utc": now.isoformat(), "original_sha256": old_hashes,
            "standardized_files": new_names,
        }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Standardized {len(plan)} data groups into {len(new_names)} files.")
    print(f"Original files archived at {archive}")
    return archive, new_names


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Split and standardize existing raw files offline.")
    parser.add_argument("--keep-other-groups", action="store_true", help="Split the four international equity indices and keep the combined US and macro tables.")
    args = parser.parse_args()
    standardize_raw_files(split_all=not args.keep_other_groups)
