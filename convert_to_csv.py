import argparse
import os
import sys

import pandas as pd

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from attendance_tracker.constants import REQUIRED_CSV_COLUMNS  # noqa: E402
from attendance_tracker.storage import sanitize_spreadsheet_text  # noqa: E402

REQUIRED_COLUMNS = set(REQUIRED_CSV_COLUMNS)
EXCEL_FILES = ("student_record.xlsx", "ITE-G11-Y3S1.xlsx", "ITE_Y3A2_S1_Schedule.xlsx")
CSV_FILES = ("student_record.csv", "ITE_Y3A2_S1_Schedule.csv", "ITE_Y3A2_Students.csv")


def first_existing(names):
    for name in names:
        path = os.path.join(BASE_DIR, name)
        if os.path.isfile(path):
            return path
    return None


def convert_excel_to_csv(excel_file: str, csv_file: str):
    df = pd.read_excel(excel_file, dtype=str, keep_default_na=False)
    df.columns = [str(col).strip() for col in df.columns]
    missing_columns = REQUIRED_COLUMNS - set(df.columns)
    if missing_columns:
        missing = ", ".join(sorted(missing_columns))
        raise ValueError(f"Workbook is missing required student columns: {missing}")

    for col in df.columns:
        df[col] = df[col].map(sanitize_spreadsheet_text)

    out_dir = os.path.dirname(os.path.abspath(csv_file))
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    df.to_csv(csv_file, index=False, encoding="utf-8-sig")


def main():
    parser = argparse.ArgumentParser(description="Convert a student Excel workbook to CSV.")
    parser.add_argument("--input", help="Excel workbook path (default: first supported project workbook)")
    parser.add_argument("--output", help="CSV output path (default: first supported project CSV)")
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Allow replacing an existing CSV file",
    )
    args = parser.parse_args()

    excel_file = os.path.abspath(args.input) if args.input else first_existing(EXCEL_FILES)
    if not excel_file or not os.path.isfile(excel_file):
        print("Error: No Excel file found. Use --input to specify a workbook.")
        return 1

    existing_csv = first_existing(CSV_FILES)
    csv_file = os.path.abspath(args.output) if args.output else (
        existing_csv or os.path.join(BASE_DIR, "student_record.csv")
    )
    if os.path.exists(csv_file) and not args.overwrite:
        print(f"Refusing to overwrite existing data file: {csv_file}")
        print("Use --output to choose another file or --overwrite to replace it.")
        return 1

    try:
        print(f"Reading '{excel_file}'...")
        convert_excel_to_csv(excel_file, csv_file)
        print(f"Success! Converted to '{csv_file}'")
        return 0
    except (OSError, ImportError, ValueError) as error:
        print(f"Conversion failed: {error}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
