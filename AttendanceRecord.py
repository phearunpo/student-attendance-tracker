import os
import sys
import tkinter as tk
from tkinter import messagebox

_ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
if _ROOT_DIR not in sys.path:
    sys.path.insert(0, _ROOT_DIR)

from attendance_tracker import (  # noqa: E402
    AttendanceGUI,
    CONFIG_FILENAME,
    CSV_COLUMNS,
    ExcelSheetFrame,
    PasteRosterDialog,
    REQUIRED_CSV_COLUMNS,
    ScoreSettingsDialog,
    ScoringConfig,
    StatusRule,
    Student,
    StudentDialog,
    TermGridFrame,
    ensure_csv_exists,
    generate_html_report,
    get_scoring_presets,
    load_students_from_csv,
    load_students_with_meta,
    migrate_student_statuses,
    parse_pasted_roster_lines,
    resolve_csv_path,
    safe_finite_float,
    sanitize_spreadsheet_text,
    save_html_report,
    save_students_to_file,
)


def main():
    script_dir = _ROOT_DIR
    config_path = os.path.join(script_dir, CONFIG_FILENAME)
    csv_filename = resolve_csv_path(script_dir)
    config = ScoringConfig.load_for_data_file(config_path, csv_filename)
    preserved_columns: list[str] = []

    root = tk.Tk()
    root.withdraw()

    try:
        ensure_csv_exists(csv_filename)
        students, preserved_columns = load_students_with_meta(csv_filename, config=config)
        if not students:
            raise ValueError(f"No student records found in {csv_filename}.")
    except FileNotFoundError:
        students = []
    except (OSError, ValueError, ImportError) as error:
        messagebox.showerror("Data Error", str(error), parent=root)
        root.destroy()
        return

    AttendanceGUI(
        root,
        students,
        csv_filename,
        config=config,
        config_path=config_path,
        preserved_columns=preserved_columns,
    )
    root.deiconify()
    if not students:
        messagebox.showinfo(
            "No Default Roster Found",
            "No student_record.csv was found. Use 'Open File...' or '+ Add Student' to start.",
            parent=root,
        )
    root.mainloop()


if __name__ == "__main__":
    main()
