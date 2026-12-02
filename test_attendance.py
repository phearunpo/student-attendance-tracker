import csv
import importlib.util
import os
import tempfile
import tkinter as tk
import unittest
from unittest.mock import patch


ROOT = os.path.dirname(os.path.abspath(__file__))
MAIN_FILE = os.path.join(ROOT, "AttendanceRecord.py")
SPEC = importlib.util.spec_from_file_location("attendance_record", MAIN_FILE)
attendance = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(attendance)


class StudentTests(unittest.TestCase):
    def test_attendance_status_updates_score(self):
        student = attendance.Student("1", "Test", "Student", "Female", "Class A", {})

        student.set_active_week(1)
        student.set_status("Present")
        student.set_active_week(2)
        student.set_status("Permission")

        self.assertEqual(student.total_score, 1.5)
        self.assertEqual(student.average_10pt, 0.9375)

    def test_cycle_status_moves_through_existing_statuses(self):
        student = attendance.Student("1", "Test", "Student", "Female", "Class A", {})

        student.cycle_status(-1)

        self.assertEqual(student.current_status_text, "Permission")

    def test_custom_status_weights_and_colliding_weights(self):
        config = attendance.ScoringConfig(
            statuses=[
                attendance.StatusRule("Present", 2.0, "#4CAF50"),
                attendance.StatusRule("Permission", 1.0, "#FF9800"),
                attendance.StatusRule("Late", 1.0, "#9C27B0"),
                attendance.StatusRule("Absent", -0.5, "#F44336"),
            ],
            total_weeks=10,
            target_scale=20.0,
        )
        student = attendance.Student("2", "Sok", "Dara", "Male", "Class B", {}, config=config)
        student.set_status("Permission", week_num=1)
        student.set_status("Late", week_num=2)
        student.set_status("Absent", week_num=3)

        self.assertEqual(student.week_status_text(1), "Permission")
        self.assertEqual(student.week_status_text(2), "Late")
        self.assertAlmostEqual(student.total_score, 1.5)
        # Max possible = 10 * 2.0 = 20.0 -> scaled out of 20.0 is 1.5
        self.assertAlmostEqual(student.scaled_score, 1.5)

    def test_custom_status_addition_and_calculation_modes(self):
        config = attendance.ScoringConfig(
            statuses=[
                attendance.StatusRule("Present", 1.0, "#4CAF50"),
                attendance.StatusRule("Excused", 1.0, "#2196F3"),
                attendance.StatusRule("Late", 0.5, "#9C27B0"),
                attendance.StatusRule("Absent", 0.0, "#F44336"),
            ],
            total_weeks=16,
            target_scale=100.0,
            calculation_mode="up_to_week",
        )
        student = attendance.Student("3", "Chan", "Malis", "Female", "Class A", {}, config=config)
        student.set_status("Present", week_num=1)
        student.set_status("Excused", week_num=2)
        student.set_status("Late", week_num=3)
        student.set_active_week(3)

        self.assertAlmostEqual(student.total_score, 2.5)
        self.assertAlmostEqual(student.max_possible_score, 3.0)
        self.assertAlmostEqual(student.scaled_score, (2.5 / 3.0) * 100.0)

        config.calculation_mode = "recorded_weeks"
        student.set_status("Present", week_num=5)
        self.assertAlmostEqual(student.total_score, 3.5)
        self.assertAlmostEqual(student.max_possible_score, 4.0)
        self.assertAlmostEqual(student.scaled_score, 87.5)

    def test_week_weights_holiday_and_double_session(self):
        config = attendance.ScoringConfig(
            total_weeks=4,
            target_scale=10.0,
            week_weights={2: 0.0, 3: 2.0},
        )
        student = attendance.Student("4", "Kim", "Long", "Male", "Class A", {}, config=config)
        student.set_status("Present", week_num=1)  # 1.0 * 1.0 = 1.0
        student.set_status("Absent", week_num=2)   # Holiday 0x -> 0.0 / 0.0
        student.set_status("Present", week_num=3)  # 1.0 * 2.0 = 2.0
        student.set_status("Present", week_num=4)  # 1.0 * 1.0 = 1.0

        # Max possible = 1 + 0 + 2 + 1 = 4.0
        self.assertAlmostEqual(student.max_possible_score, 4.0)
        self.assertAlmostEqual(student.total_score, 4.0)
        self.assertAlmostEqual(student.scaled_score, 10.0)

    def test_bonus_adjustment_and_score_capping(self):
        config = attendance.ScoringConfig(total_weeks=4, target_scale=10.0, cap_at_scale=True)
        student = attendance.Student("5", "Lina", "Pich", "Female", "Class A", {}, config=config, adjustment=1.5)
        for wk in range(1, 5):
            student.set_status("Present", week_num=wk)

        self.assertAlmostEqual(student.total_score, 5.5)
        self.assertAlmostEqual(student.scaled_score, 10.0)

        config.cap_at_scale = False
        self.assertAlmostEqual(student.scaled_score, 13.75)


class ConfigAndFileTests(unittest.TestCase):
    def test_project_student_csv_loads(self):
        path = attendance.resolve_csv_path(ROOT)
        students = attendance.load_students_from_csv(path)

        self.assertTrue(students)
        self.assertEqual(students[0].student_id, "1001")

    def test_loader_supports_excel_utf8_bom_csv(self):
        headers = attendance.CSV_COLUMNS
        row = {
            "Student ID": "7",
            "First Name": "Srey",
            "Last Name": "Chan",
            "Gender": "Female",
            "Class": "Class A",
        }
        row.update({f"Week {week}": "" for week in range(1, 17)})
        row.update({"Total (16 Max)": "0", "Average (10pt)": "0"})

        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "student_record.csv")
            with open(path, "w", newline="", encoding="utf-8-sig") as file:
                writer = csv.DictWriter(file, fieldnames=headers)
                writer.writeheader()
                writer.writerow(row)

            students = attendance.load_students_from_csv(path)

        self.assertEqual(students[0].student_id, "7")
        self.assertEqual(students[0].first_name, "Srey")

    def test_loader_rejects_missing_required_columns(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "invalid.csv")
            with open(path, "w", newline="", encoding="utf-8") as file:
                file.write("Student ID,First Name\n1,Test\n")

            with self.assertRaisesRegex(ValueError, "missing required columns"):
                attendance.load_students_from_csv(path)

    def test_save_data_writes_reloadable_csv(self):
        student = attendance.Student("9", "Test", "Student", "Female", "Class A", {})
        student.set_status("Present")

        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "student_record.csv")
            app = attendance.AttendanceGUI.__new__(attendance.AttendanceGUI)
            app.students = [student]
            app.csv_filename = path

            with patch.object(attendance.messagebox, "showinfo"):
                app.save_data()

            loaded = attendance.load_students_from_csv(path)

        self.assertEqual(len(loaded), 1)
        self.assertEqual(loaded[0].student_id, "9")
        self.assertEqual(loaded[0].current_status_text, "Present")

    def test_config_save_and_load_round_trip(self):
        cfg = attendance.ScoringConfig(
            statuses=[
                attendance.StatusRule("Present", 2.0, "#4CAF50"),
                attendance.StatusRule("Late", 1.5, "#9C27B0"),
                attendance.StatusRule("Excused", 1.0, "#2196F3"),
                attendance.StatusRule("Absent", 0.0, "#F44336"),
            ],
            total_weeks=20,
            target_scale=100.0,
            custom_max_per_week=2.0,
            calculation_mode="recorded_weeks",
            decimal_places=1,
            cap_at_scale=True,
            week_weights={5: 0.0, 10: 2.0},
            export_week_format="status",
        )
        with tempfile.TemporaryDirectory() as directory:
            cfg_path = os.path.join(directory, "attendance_config.json")
            cfg.save_to_file(cfg_path)
            loaded = attendance.ScoringConfig.load_from_file(cfg_path)

        self.assertEqual(loaded.total_weeks, 20)
        self.assertEqual(loaded.target_scale, 100.0)
        self.assertEqual(loaded.calculation_mode, "recorded_weeks")
        self.assertEqual(loaded.decimal_places, 1)
        self.assertTrue(loaded.cap_at_scale)
        self.assertEqual(loaded.week_weight(5), 0.0)
        self.assertEqual(loaded.week_weight(10), 2.0)
        self.assertEqual([s.name for s in loaded.statuses], ["Present", "Late", "Excused", "Absent"])

    def test_auto_expands_weeks_and_preserves_bonus_notes_and_extra_columns(self):
        config = attendance.ScoringConfig(total_weeks=12, target_scale=20.0)
        headers = [
            "Student ID", "First Name", "Last Name", "Gender", "Class",
            *[f"Week {w}" for w in range(1, 21)],
            "Email", "Total (12 Max)", "Average (10pt)",
        ]
        row = {h: "" for h in headers}
        row.update({
            "Student ID": "0012",
            "First Name": "Nary",
            "Last Name": "Sok",
            "Gender": "Female",
            "Class": "ITE-A",
            "Week 1": "1.0",
            "Week 2": "0.75",
            "Week 20": "Present",
            "Email": "nary@example.com",
        })

        with tempfile.TemporaryDirectory() as directory:
            csv_path = os.path.join(directory, "wide.csv")
            with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
                writer = csv.DictWriter(f, fieldnames=headers)
                writer.writeheader()
                writer.writerow(row)

            students, preserved = attendance.load_students_with_meta(csv_path, config=config)
            self.assertEqual(config.total_weeks, 20)
            self.assertEqual(students[0].week_status_text(1), "Present")
            self.assertEqual(students[0].week_status_text(2), "Late")
            self.assertEqual(students[0].week_status_text(20), "Present")

            students[0].adjustment = 1.5
            students[0].notes = "Makeup lab completed"
            out_xlsx = os.path.join(directory, "exported.xlsx")
            attendance.save_students_to_file(out_xlsx, students, config, preserved)

            reloaded, reloaded_preserved = attendance.load_students_with_meta(out_xlsx, config=config)

        self.assertEqual(reloaded[0].student_id, "0012")
        self.assertEqual(reloaded[0].adjustment, 1.5)
        self.assertEqual(reloaded[0].notes, "Makeup lab completed")
        self.assertEqual(reloaded[0].extra_fields.get("Email"), "nary@example.com")
        self.assertIn("Email", reloaded_preserved)


class GuiSmokeTests(unittest.TestCase):
    def test_gui_initializes_filters_and_updates_statuses(self):
        try:
            root = tk.Tk()
            root.withdraw()
        except tk.TclError as exc:
            self.skipTest(f"Tkinter display unavailable: {exc}")

        try:
            config = attendance.ScoringConfig(total_weeks=8, target_scale=20.0)
            students = [
                attendance.Student("101", "Alice", "Lim", "Female", "Group A", {}, config=config),
                attendance.Student("102", "Bob", "Chea", "Male", "Group B", {}, config=config),
            ]
            with tempfile.TemporaryDirectory() as directory:
                csv_path = os.path.join(directory, "gui_test.csv")
                app = attendance.AttendanceGUI(root, students, csv_path, config=config)
                root.update_idletasks()

                self.assertEqual(len(app.tree.get_children()), 2)
                app.class_filter_var.set("Group B")
                app.refresh_table()
                self.assertEqual(len(app.tree.get_children()), 1)

                app.class_filter_var.set("All Classes")
                app.refresh_table()
                app.mark_visible_students("Present", only_unmarked=True)
                self.assertEqual(students[0].current_status_text, "Present")
                self.assertEqual(students[1].current_status_text, "Present")
                self.assertAlmostEqual(students[0].scaled_score, 2.5)
                self.assertTrue(app.dirty)
        finally:
            root.destroy()

    def test_score_settings_and_student_dialogs(self):
        try:
            root = tk.Tk()
            root.withdraw()
        except tk.TclError as exc:
            self.skipTest(f"Tkinter display unavailable: {exc}")

        try:
            cfg = attendance.ScoringConfig.default()
            with patch.object(attendance.ScoreSettingsDialog, "wait_window", return_value=None):
                dlg = attendance.ScoreSettingsDialog(root, cfg, current_week=4)
                root.update_idletasks()
                dlg.preset_var.set("Percentage (100%)")
                dlg._apply_preset()
                dlg._on_apply()

            self.assertIsNotNone(dlg.result)
            self.assertEqual(dlg.result.target_scale, 100.0)
            self.assertEqual(dlg.result.decimal_places, 1)

            with patch.object(attendance.StudentDialog, "wait_window", return_value=None):
                sdlg = attendance.StudentDialog(root, "Add Student", {"101"}, default_class="ITE-A")
                root.update_idletasks()
                sdlg.id_var.set("201")
                sdlg.first_var.set("Sok")
                sdlg.last_var.set("Nary")
                sdlg.bonus_var.set("1.5")
                sdlg.notes_var.set("Extra credit")
                sdlg._on_save()

            self.assertIsNotNone(sdlg.result)
            self.assertEqual(sdlg.result["student_id"], "201")
            self.assertEqual(sdlg.result["adjustment"], 1.5)
            self.assertEqual(sdlg.result["notes"], "Extra credit")
        finally:
            root.destroy()


class PackageStructureTests(unittest.TestCase):
    def test_entrypoint_reexports_feature_modules(self):
        from attendance_tracker.models import Student as ModelStudent
        from attendance_tracker.scoring import ScoringConfig as CoreScoringConfig
        from attendance_tracker.storage import load_students_from_csv as storage_loader
        from attendance_tracker.ui import AttendanceGUI as UiGui

        self.assertIs(attendance.Student, ModelStudent)
        self.assertIs(attendance.ScoringConfig, CoreScoringConfig)
        self.assertIs(attendance.load_students_from_csv, storage_loader)
        self.assertIs(attendance.AttendanceGUI, UiGui)


class EngineeringHardeningTests(unittest.TestCase):
    def test_nan_and_inf_rejected_in_scoring_and_student(self):
        cfg = attendance.ScoringConfig(target_scale=float("inf"), custom_max_per_week=float("nan"))
        self.assertEqual(cfg.target_scale, 10.0)
        self.assertIsNone(cfg.custom_max_per_week)

        student = attendance.Student(
            "10", "Test", "Nan", "Female", "Class A",
            {"Week 1": "nan", "Week 2": "inf", "Week 3": "Present"},
            config=cfg,
            adjustment=float("nan"),
        )
        self.assertEqual(student.adjustment, 0.0)
        self.assertAlmostEqual(student.total_score, 1.0)

    def test_formula_injection_sanitized_and_integer_rounding(self):
        cfg = attendance.ScoringConfig(total_weeks=2, target_scale=10.0, decimal_places=0)
        student = attendance.Student(
            "11", "=1+1", "Normal", "Male", "Class A",
            {"Week 1": "Present", "Week 2": "Present"},
            config=cfg,
            adjustment=-0.0,
            notes="+cmd|' /C calc'!A0",
        )
        exported_dict = student.to_dict()
        self.assertEqual(exported_dict[cfg.scale_column_header], 10)
        self.assertIsInstance(exported_dict[cfg.scale_column_header], int)

        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "safe.csv")
            attendance.save_students_to_file(path, [student], cfg)
            with open(path, "r", encoding="utf-8-sig", newline="") as f:
                rows = list(csv.DictReader(f))
        self.assertEqual(rows[0]["First Name"], "'=1+1")
        self.assertEqual(rows[0]["Notes"], "'+cmd|' /C calc'!A0")
        self.assertEqual(rows[0][cfg.scale_column_header], "10")

    def test_sync_weeks_downsizes_when_opening_shorter_csv(self):
        cfg = attendance.ScoringConfig(total_weeks=20)
        headers = ["Student ID", "First Name", "Last Name", "Gender", "Class", *[f"Week {w}" for w in range(1, 13)]]
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "short12.csv")
            with open(path, "w", encoding="utf-8-sig", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=headers)
                writer.writeheader()
                writer.writerow({"Student ID": "1", "First Name": "A", "Last Name": "B", "Gender": "F", "Class": "C"})
            attendance.load_students_with_meta(path, config=cfg, sync_weeks=True)
        self.assertEqual(cfg.total_weeks, 12)

    def test_status_rename_and_remove_migration(self):
        cfg = attendance.ScoringConfig.default()
        s = attendance.Student("12", "Dara", "Keo", "Male", "C1", {"Week 1": "Present", "Week 2": "Late"}, config=cfg)
        changed = attendance.migrate_student_statuses([s], renames={"Present": "Attended"}, removed={"Late": None})
        self.assertEqual(changed, 2)
        self.assertEqual(s.weeks["Week 1"], "Attended")
        self.assertEqual(s.weeks["Week 2"], "")

    def test_save_data_failure_does_not_overwrite_csv_filename(self):
        s = attendance.Student("13", "Test", "User", "Female", "C1", {})
        app = attendance.AttendanceGUI.__new__(attendance.AttendanceGUI)
        app.students = [s]
        app.csv_filename = "original.csv"
        with patch("attendance_tracker.ui.main_window.save_students_to_file", side_effect=PermissionError("Locked")), \
                patch.object(attendance.messagebox, "showerror"):
            ok = app.save_data(target_path="failed_target.csv")
        self.assertFalse(ok)
        self.assertEqual(app.csv_filename, "original.csv")

    def test_per_file_config_profiles_persist_independently(self):
        with tempfile.TemporaryDirectory() as directory:
            cfg_path = os.path.join(directory, "attendance_config.json")
            cs101 = os.path.join(directory, "cs101.csv")
            eng202 = os.path.join(directory, "eng202.csv")

            cfg_cs = attendance.ScoringConfig(total_weeks=12, target_scale=20.0)
            cfg_eng = attendance.ScoringConfig(total_weeks=16, target_scale=100.0)
            cfg_cs.save_for_data_file(cfg_path, cs101)
            cfg_eng.save_for_data_file(cfg_path, eng202)

            loaded_cs = attendance.ScoringConfig.load_for_data_file(cfg_path, cs101)
            loaded_eng = attendance.ScoringConfig.load_for_data_file(cfg_path, eng202)
            self.assertEqual(loaded_cs.total_weeks, 12)
            self.assertEqual(loaded_cs.target_scale, 20.0)
            self.assertEqual(loaded_eng.total_weeks, 16)
            self.assertEqual(loaded_eng.target_scale, 100.0)

    def test_export_week_format_score_round_trip(self):
        cfg = attendance.ScoringConfig(total_weeks=4, target_scale=10.0, export_week_format="score")
        student = attendance.Student("20", "Vanna", "Lim", "Female", "ITE-B", {}, config=cfg)
        student.set_status("Present", week_num=1)
        student.set_status("Late", week_num=2)

        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "numeric_weeks.csv")
            attendance.save_students_to_file(path, [student], cfg)
            with open(path, "r", encoding="utf-8-sig", newline="") as f:
                raw_rows = list(csv.DictReader(f))
            self.assertEqual(raw_rows[0]["Week 1"], "1")
            self.assertEqual(raw_rows[0]["Week 2"], "0.75")

            reloaded = attendance.load_students_from_csv(path, config=cfg)
        self.assertEqual(reloaded[0].week_status_text(1), "Present")
        self.assertEqual(reloaded[0].week_status_text(2), "Late")

    def test_convert_to_csv_preserves_leading_zeros_and_sanitizes(self):
        import openpyxl
        import convert_to_csv

        with tempfile.TemporaryDirectory() as directory:
            xlsx_path = os.path.join(directory, "roster.xlsx")
            csv_path = os.path.join(directory, "roster.csv")
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.append(["Student ID", "First Name", "Last Name", "Gender", "Class"])
            ws.append(["0012", "", "+cmd|calc", "Female", "ITE-A"])
            ws["B2"].value = "=SUM(1,2)"
            ws["B2"].data_type = "s"
            wb.save(xlsx_path)

            convert_to_csv.convert_excel_to_csv(xlsx_path, csv_path)

            with open(csv_path, "r", encoding="utf-8-sig", newline="") as f:
                rows = list(csv.DictReader(f))
        self.assertEqual(rows[0]["Student ID"], "0012")
        self.assertEqual(rows[0]["First Name"], "'=SUM(1,2)")
        self.assertEqual(rows[0]["Last Name"], "'+cmd|calc")

    def test_score_dialog_tracks_renames_and_rejects_reserved_unmarked(self):
        try:
            root = tk.Tk()
            root.withdraw()
        except tk.TclError as exc:
            self.skipTest(f"Tkinter display unavailable: {exc}")

        try:
            cfg = attendance.ScoringConfig.default()
            with patch.object(attendance.ScoreSettingsDialog, "wait_window", return_value=None):
                dlg = attendance.ScoreSettingsDialog(root, cfg, current_week=1, used_statuses={"Present"})
                root.update_idletasks()
                dlg.status_tree.selection_set("0")
                dlg._on_status_select()

                dlg.status_name_var.set("Unmarked")
                with patch.object(attendance.messagebox, "showwarning") as warn_mock:
                    dlg._update_selected_status()
                warn_mock.assert_called_once()

                dlg.status_name_var.set("Attended")
                dlg._update_selected_status()
                dlg._on_apply()

            self.assertEqual(dlg.status_renames, {"Present": "Attended"})
            self.assertEqual(dlg.result.statuses[0].name, "Attended")
        finally:
            root.destroy()

    def test_dialog_validation_rejects_duplicate_id_and_non_finite_numbers(self):
        try:
            root = tk.Tk()
            root.withdraw()
        except tk.TclError as exc:
            self.skipTest(f"Tkinter display unavailable: {exc}")

        try:
            with patch.object(attendance.StudentDialog, "wait_window", return_value=None):
                sdlg = attendance.StudentDialog(root, "Add Student", {"101"})
                root.update_idletasks()
                sdlg.id_var.set("101")
                sdlg.first_var.set("Dup")
                with patch.object(attendance.messagebox, "showwarning") as warn_mock:
                    sdlg._on_save()
                warn_mock.assert_called_once()
                self.assertIsNone(sdlg.result)

                sdlg.id_var.set("102")
                sdlg.bonus_var.set("nan")
                with patch.object(attendance.messagebox, "showwarning") as warn_mock:
                    sdlg._on_save()
                warn_mock.assert_called_once()
                self.assertIsNone(sdlg.result)
                sdlg.destroy()

            cfg = attendance.ScoringConfig.default()
            with patch.object(attendance.ScoreSettingsDialog, "wait_window", return_value=None):
                dlg = attendance.ScoreSettingsDialog(root, cfg, current_week=1)
                root.update_idletasks()
                dlg.scale_var.set("inf")
                with patch.object(attendance.messagebox, "showwarning") as warn_mock:
                    dlg._on_apply()
                warn_mock.assert_called_once()
                self.assertIsNone(dlg.result)

                dlg.scale_var.set("10")
                dlg.custom_wk_weight_var.set("nan")
                with patch.object(attendance.messagebox, "showwarning") as warn_mock:
                    dlg._set_custom_week_weight()
                warn_mock.assert_called_once()
                dlg.destroy()
        finally:
            root.destroy()

    def test_gui_sorting_search_clear_delete_and_hotkey_guard(self):
        try:
            root = tk.Tk()
            root.withdraw()
        except tk.TclError as exc:
            self.skipTest(f"Tkinter display unavailable: {exc}")

        try:
            config = attendance.ScoringConfig(total_weeks=4, target_scale=10.0)
            students = [
                attendance.Student("10", "Zara", "Chan", "Female", "A", {"Week 1": "Present"}, config=config),
                attendance.Student("2", "Aaron", "Lim", "Male", "A", {"Week 1": "Absent"}, config=config),
            ]
            with tempfile.TemporaryDirectory() as directory:
                csv_path = os.path.join(directory, "ui_actions.csv")
                app = attendance.AttendanceGUI(root, students, csv_path, config=config)
                root.update_idletasks()

                # Numeric ID sorting puts "2" before "10"
                app._sort_by_column("id")
                self.assertEqual(app.tree.get_children(), ("1", "0"))

                # Search filtering narrows rows
                app.search_var.set("Zara")
                app.refresh_table()
                self.assertEqual(app.tree.get_children(), ("0",))

                # Clear status sets marked cell back to Unmarked
                app.tree.selection_set("0")
                app.clear_selected_status()
                self.assertFalse(students[0].is_week_marked(1))

                # Typing in search entry suppresses number/cycle hotkeys
                with patch.object(app, "_is_typing_in_input", return_value=True):
                    app._on_number_hotkey(0)
                    app._on_hotkey_cycle(1)
                    app._on_hotkey_clear()
                self.assertFalse(students[0].is_week_marked(1))

                # Delete selected student removes row cleanly
                app.search_var.set("")
                app.refresh_table()
                app.tree.selection_set("0")
                with patch.object(attendance.messagebox, "askyesno", return_value=True):
                    app.delete_selected_student()
                self.assertEqual(len(app.students), 1)
                self.assertEqual(app.students[0].student_id, "2")
        finally:
            root.destroy()

    def test_at_risk_thresholds_and_breakdown(self):
        cfg = attendance.ScoringConfig(
            total_weeks=5,
            target_scale=10.0,
            week_weights={5: 0.0},
            absence_warning_limit=2,
            min_passing_percent=75.0,
        )
        unmarked_student = attendance.Student("30", "Blank", "User", "Female", "C1", {}, config=cfg)
        self.assertFalse(unmarked_student.is_at_risk())
        self.assertEqual(unmarked_student.breakdown_text(), "-")

        risk_student = attendance.Student(
            "31",
            "Risk",
            "User",
            "Male",
            "C1",
            {"Week 1": "Present", "Week 2": "Absent", "Week 3": "Absent", "Week 4": "Late", "Week 5": "Absent"},
            config=cfg,
        )
        # Week 5 is a 0x holiday so only 2 absences count (Weeks 2 & 3)
        self.assertTrue(risk_student.is_at_risk())
        self.assertEqual(risk_student.breakdown_text(), "1P 2A 1L")

    def test_score_dialog_autocommits_dirty_status_edit_on_apply(self):
        try:
            root = tk.Tk()
            root.withdraw()
        except tk.TclError as exc:
            self.skipTest(f"Tkinter display unavailable: {exc}")

        try:
            cfg = attendance.ScoringConfig.default()
            with patch.object(attendance.ScoreSettingsDialog, "wait_window", return_value=None):
                dlg = attendance.ScoreSettingsDialog(root, cfg, current_week=1)
                root.update_idletasks()
                dlg.status_tree.selection_set("3")  # Late
                dlg._on_status_select()
                dlg.status_weight_var.set("0.5")
                dlg.absence_warn_enabled_var.set(True)
                dlg.absence_warn_var.set("3")
                dlg._on_apply()

            self.assertIsNotNone(dlg.result)
            self.assertEqual(dlg.result.get_status("Late").weight, 0.5)
            self.assertEqual(dlg.result.absence_warning_limit, 3)
        finally:
            root.destroy()

    def test_paste_roster_parser_supports_multiple_formats_and_skips_duplicates(self):
        raw = (
            "Student ID,First Name,Last Name,Gender,Class\n"
            "1001,Sokha,Mean,Female,ITE-A\n"
            "1002\tDara Kim\n"
            "Vanna Pich\n"
            "1002,Duplicate,Skip\n"
        )
        parsed, warnings = attendance.parse_pasted_roster_lines(
            raw, existing_ids={"1001"}, default_class="ITE-B", default_gender="Female"
        )
        self.assertEqual(len(parsed), 2)
        self.assertEqual(parsed[0]["student_id"], "1002")
        self.assertEqual((parsed[0]["first_name"], parsed[0]["last_name"]), ("Dara", "Kim"))
        self.assertEqual(parsed[1]["student_id"], "1003")
        self.assertEqual((parsed[1]["first_name"], parsed[1]["last_name"]), ("Vanna", "Pich"))
        self.assertEqual(len(warnings), 2)

    def test_html_report_escapes_html_and_includes_summary(self):
        cfg = attendance.ScoringConfig(total_weeks=4, target_scale=10.0, absence_warning_limit=2)
        s = attendance.Student(
            "40", "<script>alert(1)</script>", "Chan", "Female", "ITE-A",
            {"Week 1": "Present", "Week 2": "Absent", "Week 3": "Absent"},
            config=cfg,
        )
        with tempfile.TemporaryDirectory() as directory:
            out = os.path.join(directory, "report.html")
            attendance.save_html_report(out, [s], cfg, source_name="demo.csv")
            with open(out, "r", encoding="utf-8") as f:
                html_content = f.read()
        self.assertNotIn("<script>", html_content.lower())
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html_content.lower())
        self.assertIn("At Risk", html_content)

    def test_term_grid_renders_and_identifies_cells(self):
        try:
            root = tk.Tk()
            root.withdraw()
        except tk.TclError as exc:
            self.skipTest(f"Tkinter display unavailable: {exc}")

        try:
            cfg = attendance.ScoringConfig(total_weeks=6, target_scale=10.0)
            students = [
                attendance.Student("1", "Test", "Student", "Female", "A", {"Week 1": "Present", "Week 3": "Late"}, config=cfg)
            ]
            grid = attendance.TermGridFrame(
                root,
                on_set_cell_status=lambda *_args: None,
                on_jump_to_week=lambda *_args: None,
            )
            grid.refresh(students, [0], cfg)
            root.update_idletasks()

            values = grid.tree.item("0", "values")
            # id, name, class, w1..w6
            self.assertEqual(values[0], "1")
            self.assertEqual(values[3], "P")
            self.assertEqual(values[4], "-")
            self.assertEqual(values[5], "L")
        finally:
            root.destroy()

    def test_gui_undo_at_risk_filter_grid_sync_and_button_wrapping(self):
        try:
            root = tk.Tk()
            root.withdraw()
        except tk.TclError as exc:
            self.skipTest(f"Tkinter display unavailable: {exc}")

        try:
            cfg = attendance.ScoringConfig(
                statuses=[
                    attendance.StatusRule("Present", 1.0, "#4CAF50"),
                    attendance.StatusRule("Permission", 0.5, "#FF9800"),
                    attendance.StatusRule("Absent", 0.0, "#F44336"),
                    attendance.StatusRule("Late", 0.75, "#9C27B0"),
                    attendance.StatusRule("Excused", 1.0, "#2196F3"),
                    attendance.StatusRule("Online", 1.0, "#009688"),
                ],
                total_weeks=4,
                target_scale=10.0,
                absence_warning_limit=2,
            )
            students = [
                attendance.Student("1", "Risk", "Student", "Female", "A", {"Week 1": "Absent", "Week 2": "Absent"}, config=cfg),
                attendance.Student("2", "Safe", "Student", "Male", "A", {"Week 1": "Present"}, config=cfg),
            ]
            with tempfile.TemporaryDirectory() as directory:
                csv_path = os.path.join(directory, "ux_test.csv")
                app = attendance.AttendanceGUI(root, students, csv_path, config=cfg)
                root.update_idletasks()

                # Status buttons wrap onto 2 grid rows when > 5 statuses
                self.assertEqual(len(app.status_buttons), 6)
                self.assertEqual(app.status_buttons[5].grid_info()["row"], 1)

                # At-risk filter shows only student "1"
                app.at_risk_only_var.set(True)
                app.refresh_table()
                self.assertEqual(app.tree.get_children(), ("0",))
                app.at_risk_only_var.set(False)
                app.refresh_table()

                # Sheet edit updates both Roll Call and Excel Sheet, and Undo restores it
                app._on_grid_cell_status(1, 2, "Late")
                self.assertEqual(students[1].week_status_text(2), "Late")
                self.assertEqual(app.sheet.get_cell_value(1, "w2"), "L")

                # Full Text toggle switches Excel cell text between code and full name
                app.full_text_var.set(True)
                app._on_full_text_toggled()
                self.assertEqual(app.sheet.get_cell_value(1, "w2"), "Late")
                app.full_text_var.set(False)
                app._on_full_text_toggled()
                self.assertEqual(app.sheet.get_cell_value(1, "w2"), "L")

                app.undo()
                self.assertFalse(app.students[1].is_week_marked(2))
                self.assertEqual(app.sheet.get_cell_value(1, "w2"), "-")

                # Selecting a week from sheet updates active week
                app._select_week_from_sheet(3)
                self.assertEqual(app.current_week, 3)

                # Focus returns to active Excel sheet body when class filter changes
                with patch.object(app.sheet.body_canvas, "focus_set") as focus_mock:
                    app._on_class_filter_changed()
                focus_mock.assert_called_once()
        finally:
            root.destroy()


if __name__ == "__main__":
    unittest.main()
