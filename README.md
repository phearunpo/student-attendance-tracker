# Student Attendance Tracker

A flexible desktop student attendance tracker built with Python, Tkinter, CSV, and Excel files.

Copyright (c) 2026 Po Phearun. All rights reserved. See [COPYRIGHT](./COPYRIGHT).

## Features

- **Customizable Score Rules (`Customize Score & Rules`)**:
  - Edit score weights for `Present`, `Permission`, `Absent`, `Late`, or add/remove/reorder custom statuses and colors.
  - Customize the target score scale (`10pt`, `15pt`, `20pt`, `100%`, or any positive number) and decimal precision (`0–3`).
  - Choose calculation mode: **All Weeks (Full Term)**, **Up to Current Week**, or **Marked Weeks Only**.
  - Set custom **Week Weights** (`0x` for holidays/excluded weeks, `1x` normal, `2x` double sessions, or custom multipliers).
  - Configure optional **At-Risk Warnings** (absence count limit and/or minimum attendance percentage) to flag students automatically.
  - Apply one-click presets and persist per-file rule profiles automatically in `attendance_config.json`.
- **Flexible App & Data Workflow**:
  - **Excel-Style Sheet View (`Attendance Sheet (Excel)`)** by default with cell gridlines, color-coded cells, frozen headers, row numbers, and an optional **Full Text** toggle (`P` vs `Present`), plus a **Weekly Roll Call** tab.
  - Configurable term length (`1–52` weeks; automatically aligns with opened CSV/Excel week columns).
  - Create blank rosters or bulk-paste student lists (`New` / `Paste`), open/save `.csv` and `.xlsx` files, and export printable **HTML Summary Reports** (`Report`).
  - Add, edit, and delete students directly in the GUI, with per-student **Bonus / Adjustment (`+/-`)** points, **Notes**, and `Ctrl+Z` **Undo** history.
  - Filter by **Class**, **At Risk**, or live **ID / Name** search; sort by any column; and bulk-mark unmarked students.
  - Keyboard shortcuts: click any sheet cell directly, `1–9` (or Numpad `1–9`) to assign status and advance, `Left`/`Right`/`Space` to cycle status, `Tab`/`Shift+Tab` to move across weeks, `Delete`/`Backspace` to clear, `Ctrl+Z` to undo, `Ctrl+S` to save, `Ctrl+O` to open.

## Requirements

- Python 3.9 or later
- Tkinter (included with most Windows Python installations)
- Packages listed in `requirements.txt`

Install the Python packages:

```powershell
python -m pip install -r requirements.txt
```

## Project Structure

- `AttendanceRecord.py` — Application entry point and public API exports
- `attendance_tracker/constants.py` — Default schemas, limits, aliases, and scoring presets
- `attendance_tracker/scoring.py` — `ScoringConfig`, `StatusRule`, formatting, and JSON config persistence
- `attendance_tracker/models.py` — `Student` domain model, breakdown summaries, and score calculations
- `attendance_tracker/storage.py` — CSV and Excel loading, schema detection, and atomic saving
- `attendance_tracker/reports.py` — Printable HTML summary report generator
- `attendance_tracker/ui/main_window.py` — `AttendanceGUI` main desktop window, undo stack, filters, and shortcuts
- `attendance_tracker/ui/excel_sheet.py` — `ExcelSheetFrame` Excel-style spreadsheet grid component
- `attendance_tracker/ui/term_grid.py` — `TermGridFrame` Treeview multi-week matrix component
- `attendance_tracker/ui/roster_dialog.py` — `PasteRosterDialog` for new rosters and quick paste import
- `attendance_tracker/ui/score_dialog.py` — `ScoreSettingsDialog` for status weights, scales, thresholds, and week weights
- `attendance_tracker/ui/student_dialog.py` — `StudentDialog` for student details, bonus points, and notes
- `attendance_tracker/ui/theme.py` — Shared Tkinter styling, button theming, and dialog centering helpers
- `convert_to_csv.py` — CLI Excel-to-CSV converter

## Run

Keep `AttendanceRecord.py`, the `attendance_tracker/` folder, and `student_record.csv` in the same folder, then run:

```powershell
python AttendanceRecord.py
```

The app loads `student_record.csv` by default (or lets you open another `.csv`/`.xlsx` file or create students in the UI). Keep a backup before replacing your data file.

## Convert an Excel student list

The workbook must contain the columns `Student ID`, `First Name`, `Last Name`, `Gender`, and `Class`. Convert to a new CSV (or choose another output path):

```powershell
python convert_to_csv.py --input student_record.xlsx --output imported_students.csv
```

To deliberately replace an existing CSV, include `--overwrite`.

## Check and test

Run the release checks and tests:

```powershell
python check_public_release.py
python -m unittest test_attendance.py
```
