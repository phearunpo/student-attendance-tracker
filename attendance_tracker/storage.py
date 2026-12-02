import csv
import os
import tempfile
from typing import Optional

from .constants import (
    MAX_WEEKS,
    MIN_WEEKS,
    REQUIRED_CSV_COLUMNS,
    SUMMARY_COLUMN_PATTERN,
    WEEK_COLUMN_PATTERN,
)
from .models import Student
from .scoring import ScoringConfig, safe_finite_float


def sanitize_spreadsheet_text(value: str) -> str:
    """Neutralize spreadsheet formula payloads (CWE-1236) while keeping numeric text intact."""
    text = "" if value is None else str(value)
    stripped = text.lstrip(" ")
    if not stripped:
        return text
    if stripped[0] in ("=", "+", "-", "@", "\t", "\r"):
        if safe_finite_float(stripped) is not None:
            return text
        return "'" + text
    return text


def migrate_student_statuses(
    students: list[Student],
    renames: Optional[dict[str, str]] = None,
    removed: Optional[dict[str, Optional[str]]] = None,
) -> int:
    """Update stored student week labels when statuses are renamed or removed."""
    rename_map = {k.strip().lower(): v for k, v in (renames or {}).items() if k.strip() and v}
    remove_map = {k.strip().lower(): v for k, v in (removed or {}).items() if k.strip()}
    if not rename_map and not remove_map:
        return 0

    updated = 0
    for student in students:
        for week_key, raw in list(student.weeks.items()):
            text = "" if raw is None else str(raw).strip()
            if not text:
                continue
            key = text.lower()
            if key in rename_map:
                student.weeks[week_key] = rename_map[key]
                updated += 1
            elif key in remove_map:
                replacement = remove_map[key]
                student.weeks[week_key] = replacement if replacement else ""
                updated += 1
    return updated


def _parse_table_rows(
    fieldnames: list[str],
    rows: list[dict],
    config: Optional[ScoringConfig] = None,
    sync_weeks: bool = False,
) -> tuple[list[Student], list[str]]:
    active_config = config if config is not None else ScoringConfig.default()
    clean_fields = [str(col).strip() for col in (fieldnames or []) if str(col).strip()]
    missing_columns = set(REQUIRED_CSV_COLUMNS) - set(clean_fields)
    if missing_columns:
        missing = ", ".join(sorted(missing_columns))
        raise ValueError(f"CSV file is missing required columns: {missing}")

    week_col_map: dict[int, str] = {}
    bonus_col = None
    notes_col = None
    extra_cols: list[str] = []

    for col in clean_fields:
        if col in REQUIRED_CSV_COLUMNS:
            continue
        wk_match = WEEK_COLUMN_PATTERN.match(col)
        if wk_match:
            wk_num = int(wk_match.group(1))
            if MIN_WEEKS <= wk_num <= MAX_WEEKS:
                week_col_map[wk_num] = col
            continue
        if col.lower() in ("bonus", "adjustment", "score adjustment"):
            bonus_col = col
            continue
        if col.lower() == "notes":
            notes_col = col
            continue
        if SUMMARY_COLUMN_PATTERN.match(col):
            continue
        extra_cols.append(col)

    max_week_in_file = max(week_col_map.keys(), default=0)
    if config is not None and max_week_in_file >= 1:
        if sync_weeks or max_week_in_file > active_config.total_weeks:
            active_config.total_weeks = min(MAX_WEEKS, max_week_in_file)

    effective_weeks = max(active_config.total_weeks, max_week_in_file)
    students: list[Student] = []

    for raw_row in rows:
        row = {str(k).strip(): v for k, v in raw_row.items() if k is not None}
        sid = str(row.get("Student ID") or "").strip()
        if not sid:
            continue
        weeks_data = {}
        for wk_num in range(1, effective_weeks + 1):
            src_col = week_col_map.get(wk_num)
            val = row.get(src_col, "") if src_col else ""
            weeks_data[f"Week {wk_num}"] = "" if val is None else str(val).strip()

        adjustment = 0.0
        if bonus_col and row.get(bonus_col, "") not in (None, ""):
            adjustment = safe_finite_float(row.get(bonus_col, 0.0), 0.0) or 0.0

        notes = str(row.get(notes_col, "") or "").strip() if notes_col else ""
        extra_fields = {col: "" if row.get(col) is None else str(row.get(col)) for col in extra_cols}

        students.append(
            Student(
                student_id=sid,
                first_name=row.get("First Name", "N/A"),
                last_name=row.get("Last Name", ""),
                gender=row.get("Gender", ""),
                your_class=row.get("Class", "N/A"),
                weeks_data=weeks_data,
                config=active_config,
                adjustment=adjustment,
                notes=notes,
                extra_fields=extra_fields,
            )
        )

    preserved_special = []
    if bonus_col:
        preserved_special.append("Bonus")
    if notes_col:
        preserved_special.append("Notes")
    return students, [*preserved_special, *extra_cols]


def load_students_with_meta(
    filename: str,
    config: Optional[ScoringConfig] = None,
    sync_weeks: bool = False,
) -> tuple[list[Student], list[str]]:
    if not os.path.exists(filename):
        return [], []

    ext = os.path.splitext(filename)[1].lower()
    if ext in (".xlsx", ".xls"):
        import pandas as pd

        df = pd.read_excel(filename, dtype=str, keep_default_na=False)
        fieldnames = [str(col) for col in df.columns]
        rows = df.to_dict(orient="records")
        return _parse_table_rows(fieldnames, rows, config=config, sync_weeks=sync_weeks)

    with open(filename, mode="r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        return _parse_table_rows(reader.fieldnames or [], list(reader), config=config, sync_weeks=sync_weeks)


def load_students_from_csv(filename: str, config: Optional[ScoringConfig] = None) -> list[Student]:
    students, _ = load_students_with_meta(filename, config=config)
    return students


def build_export_schema(
    students: list[Student],
    config: ScoringConfig,
    preserved_columns: Optional[list[str]] = None,
) -> tuple[list[str], bool, bool, list[str]]:
    preserved = list(preserved_columns or [])
    include_bonus = ("Bonus" in preserved) or any(abs(s.adjustment) > 1e-9 for s in students)
    include_notes = ("Notes" in preserved) or any(bool(s.notes.strip()) for s in students)
    extra_cols = [c for c in preserved if c not in ("Bonus", "Notes")]

    columns = [
        *REQUIRED_CSV_COLUMNS,
        *[f"Week {i}" for i in range(1, config.total_weeks + 1)],
    ]
    if include_bonus:
        columns.append("Bonus")
    if include_notes:
        columns.append("Notes")
    columns.extend(extra_cols)
    columns.append(config.total_column_header)
    columns.append(config.scale_column_header)
    return columns, include_bonus, include_notes, extra_cols


def save_students_to_file(
    filename: str,
    students: list[Student],
    config: ScoringConfig,
    preserved_columns: Optional[list[str]] = None,
):
    columns, include_bonus, include_notes, extra_cols = build_export_schema(
        students, config, preserved_columns
    )
    data_dicts = []
    safe_text_cols = {"Student ID", "First Name", "Last Name", "Gender", "Class", "Notes", *extra_cols}
    for student in students:
        row = student.to_dict(
            include_bonus=include_bonus,
            include_notes=include_notes,
            extra_columns=extra_cols,
        )
        for col in safe_text_cols:
            if col in row and isinstance(row[col], str):
                row[col] = sanitize_spreadsheet_text(row[col])
        data_dicts.append(row)

    ext = os.path.splitext(filename)[1].lower()
    if ext in (".xlsx", ".xls"):
        import pandas as pd

        df = pd.DataFrame(data_dicts, columns=columns)
        df.to_excel(filename, index=False)
        return

    output_dir = os.path.dirname(os.path.abspath(filename))
    os.makedirs(output_dir, exist_ok=True)
    temporary_file = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            newline="",
            encoding="utf-8-sig",
            dir=output_dir,
            prefix=".attendance-",
            suffix=".tmp",
            delete=False,
        ) as file:
            temporary_file = file.name
            writer = csv.DictWriter(file, fieldnames=columns)
            writer.writeheader()
            writer.writerows(data_dicts)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary_file, filename)
        temporary_file = None
    except Exception as exc:
        if temporary_file and os.path.exists(temporary_file):
            try:
                os.remove(temporary_file)
            except OSError as cleanup_error:
                raise OSError(
                    f"{exc}. Could not remove temporary file {temporary_file}: {cleanup_error}"
                ) from exc
        raise


def resolve_csv_path(script_dir: str) -> str:
    candidates = [
        os.path.join(script_dir, "student_record.csv"),
        os.path.join(script_dir, "ITE_Y3A2_Students.csv"),
        os.path.join(script_dir, "ITE_Y3A2_S1_Schedule.csv"),
    ]
    for path in candidates:
        if os.path.exists(path):
            return path
    return os.path.join(script_dir, "student_record.csv")


def ensure_csv_exists(csv_filename: str):
    if os.path.exists(csv_filename):
        return

    excel_candidates = [os.path.join(os.path.dirname(csv_filename), "student_record.xlsx")]
    for excel_file in excel_candidates:
        if os.path.exists(excel_file):
            import pandas as pd

            df = pd.read_excel(excel_file, dtype=str, keep_default_na=False)
            df.columns = [str(col).strip() for col in df.columns]
            missing_columns = set(REQUIRED_CSV_COLUMNS) - set(df.columns)
            if missing_columns:
                missing = ", ".join(sorted(missing_columns))
                raise ValueError(f"Excel file is missing required student columns: {missing}")
            for col in df.columns:
                df[col] = df[col].map(sanitize_spreadsheet_text)
            df.to_csv(csv_filename, index=False, encoding="utf-8-sig")
            return

    raise FileNotFoundError(
        f"No student data file found. Place student_record.csv in {os.path.dirname(csv_filename)}."
    )
