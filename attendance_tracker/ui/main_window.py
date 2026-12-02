import copy
import math
import os
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Optional

from ..constants import CONFIG_FILENAME
from ..models import Student
from ..reports import save_html_report
from ..scoring import ScoringConfig, format_number, pastel_tint
from ..storage import load_students_with_meta, migrate_student_statuses, save_students_to_file
from .excel_sheet import ExcelSheetFrame
from .roster_dialog import PasteRosterDialog
from .score_dialog import ScoreSettingsDialog
from .student_dialog import StudentDialog
from .theme import apply_app_styles, make_action_button

MAX_UNDO_STEPS = 50


class AttendanceGUI:
    """Main Tkinter desktop window with an Excel-style attendance sheet and customizable scoring."""

    def __init__(
        self,
        root,
        students,
        csv_filename,
        config: Optional[ScoringConfig] = None,
        config_path: Optional[str] = None,
        preserved_columns: Optional[list[str]] = None,
    ):
        self.root = root
        self.config = config if config is not None else ScoringConfig.default()
        self.config_path = config_path or os.path.join(
            os.path.dirname(os.path.abspath(csv_filename)), CONFIG_FILENAME
        )
        self.students = students
        for student in self.students:
            student.set_config(self.config)
        self.csv_filename = csv_filename
        self.preserved_columns = list(preserved_columns or [])
        self.current_week = 1
        self.dirty = False
        self.sort_column = None
        self.sort_reverse = False
        self.visible_indices: list[int] = []
        self.status_buttons: list[tk.Button] = []
        self._search_after_id: Optional[str] = None
        self._undo_stack: list[tuple[str, list[Student], bool, int]] = []

        self.root.geometry("1160x700")
        self.root.minsize(900, 560)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        apply_app_styles(self.root)
        self._setup_menu()
        self.setup_ui()
        self._refresh_class_filter()
        self._rebuild_status_buttons()
        self._apply_tree_headers_and_tags()
        self._update_undo_controls()
        self.load_week_data()
        self._update_window_title()

    def _setup_menu(self):
        menubar = tk.Menu(self.root)

        file_menu = tk.Menu(menubar, tearoff=0)
        file_menu.add_command(label="New Blank Roster / Paste...", command=self.new_roster_dialog)
        file_menu.add_command(label="Open CSV / Excel...", accelerator="Ctrl+O", command=self.open_file_dialog)
        file_menu.add_command(label="Save", accelerator="Ctrl+S", command=self.save_data)
        file_menu.add_command(label="Save As (CSV / Excel)...", command=self.save_as_dialog)
        file_menu.add_command(label="Export HTML Report...", command=self.export_html_report_dialog)
        file_menu.add_separator()
        file_menu.add_command(label="Exit", command=self._on_close)
        menubar.add_cascade(label="File", menu=file_menu)

        self.edit_menu = tk.Menu(menubar, tearoff=0)
        self.edit_menu.add_command(label="Undo", accelerator="Ctrl+Z", command=self.undo, state=tk.DISABLED)
        menubar.add_cascade(label="Edit", menu=self.edit_menu)

        student_menu = tk.Menu(menubar, tearoff=0)
        student_menu.add_command(label="Add Student...", command=self.add_student_dialog)
        student_menu.add_command(label="Quick Paste / Import Students...", command=self.paste_import_dialog)
        student_menu.add_command(label="Edit Selected / Bonus...", command=self.edit_selected_student_dialog)
        student_menu.add_command(label="Delete Selected", command=self.delete_selected_student)
        student_menu.add_separator()
        student_menu.add_command(
            label="Mark All Visible Primary Status",
            command=lambda: self.mark_visible_students(self._primary_positive_status(), only_unmarked=False),
        )
        student_menu.add_command(
            label="Mark Unmarked Primary Status",
            command=lambda: self.mark_visible_students(self._primary_positive_status(), only_unmarked=True),
        )
        student_menu.add_command(label="Clear Selected Status", command=self.clear_selected_status)
        menubar.add_cascade(label="Students", menu=student_menu)

        settings_menu = tk.Menu(menubar, tearoff=0)
        settings_menu.add_command(label="Customize Score & Rules...", command=self.open_score_settings)
        menubar.add_cascade(label="Settings", menu=settings_menu)

        help_menu = tk.Menu(menubar, tearoff=0)
        help_menu.add_command(label="Keyboard Shortcuts", command=self.show_shortcuts_help)
        menubar.add_cascade(label="Help", menu=help_menu)

        self.root.config(menu=menubar)

    def setup_ui(self):
        # Row 1: Compact File & Settings bar
        bar1 = ttk.Frame(self.root, padding=(10, 6, 10, 3))
        bar1.pack(fill=tk.X)

        self.file_label_var = tk.StringVar()
        ttk.Label(bar1, textvariable=self.file_label_var, font=("Segoe UI", 9, "bold")).pack(side=tk.LEFT)

        ttk.Button(bar1, text="Score Rules", style="Compact.TButton", command=self.open_score_settings).pack(side=tk.RIGHT, padx=(4, 0))
        ttk.Button(bar1, text="Report", style="Compact.TButton", command=self.export_html_report_dialog).pack(side=tk.RIGHT, padx=(4, 0))
        ttk.Button(bar1, text="Save As", style="Compact.TButton", command=self.save_as_dialog).pack(side=tk.RIGHT, padx=(4, 0))
        ttk.Button(bar1, text="Open", style="Compact.TButton", command=self.open_file_dialog).pack(side=tk.RIGHT, padx=(4, 0))
        ttk.Button(bar1, text="New", style="Compact.TButton", command=self.new_roster_dialog).pack(side=tk.RIGHT, padx=(4, 0))

        # Row 2: Week selector, filters, search, display options
        bar2 = ttk.Frame(self.root, padding=(10, 3, 10, 3))
        bar2.pack(fill=tk.X)

        ttk.Label(bar2, text="Week:", font=("Segoe UI", 9, "bold")).pack(side=tk.LEFT, padx=(0, 3))
        ttk.Button(bar2, text="<", width=2, style="Compact.TButton", command=lambda: self._step_week(-1, focus_view=True)).pack(side=tk.LEFT)

        self.week_var = tk.IntVar(value=1)
        self.week_spinbox = ttk.Spinbox(
            bar2,
            from_=1,
            to=self.config.total_weeks,
            textvariable=self.week_var,
            width=4,
            font=("Segoe UI", 9),
            command=self.load_week_data,
        )
        self.week_spinbox.pack(side=tk.LEFT, padx=3)
        self.week_spinbox.bind("<Return>", lambda _e: self._apply_week_from_spinbox())
        self.week_spinbox.bind("<FocusOut>", lambda _e: self.load_week_data())

        ttk.Button(bar2, text=">", width=2, style="Compact.TButton", command=lambda: self._step_week(1, focus_view=True)).pack(side=tk.LEFT)

        self.week_info_var = tk.StringVar()
        ttk.Label(bar2, textvariable=self.week_info_var, foreground="#455A64", font=("Segoe UI", 9)).pack(side=tk.LEFT, padx=(6, 12))

        ttk.Label(bar2, text="Class:", font=("Segoe UI", 9)).pack(side=tk.LEFT, padx=(0, 3))
        self.class_filter_var = tk.StringVar(value="All Classes")
        self.class_combo = ttk.Combobox(bar2, textvariable=self.class_filter_var, state="readonly", width=14, font=("Segoe UI", 9))
        self.class_combo.pack(side=tk.LEFT, padx=(0, 10))
        self.class_combo.bind("<<ComboboxSelected>>", self._on_class_filter_changed)

        ttk.Label(bar2, text="Search:", font=("Segoe UI", 9)).pack(side=tk.LEFT, padx=(0, 3))
        self.search_var = tk.StringVar()
        self.search_entry = ttk.Entry(bar2, textvariable=self.search_var, width=18, font=("Segoe UI", 9))
        self.search_entry.pack(side=tk.LEFT)
        self.search_var.trace_add("write", self._schedule_search_refresh)
        self.search_entry.bind("<Return>", self._on_search_return)
        ttk.Button(bar2, text="Clear", width=5, style="Compact.TButton", command=self._clear_search).pack(side=tk.LEFT, padx=(3, 10))

        self.at_risk_only_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            bar2,
            text="At Risk",
            variable=self.at_risk_only_var,
            command=self._on_filter_toggled,
        ).pack(side=tk.LEFT, padx=(0, 8))

        self.full_text_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            bar2,
            text="Full Text",
            variable=self.full_text_var,
            command=self._on_full_text_toggled,
        ).pack(side=tk.LEFT)

        # Row 3: Compact Roster & Quick Actions toolbar
        bar3 = ttk.Frame(self.root, padding=(10, 2, 10, 3))
        bar3.pack(fill=tk.X)

        ttk.Button(bar3, text="+ Student", style="Compact.TButton", command=self.add_student_dialog).pack(side=tk.LEFT, padx=(0, 4))
        ttk.Button(bar3, text="Paste", style="Compact.TButton", command=self.paste_import_dialog).pack(side=tk.LEFT, padx=(0, 4))
        ttk.Button(bar3, text="Edit", style="Compact.TButton", command=self.edit_selected_student_dialog).pack(side=tk.LEFT, padx=(0, 4))
        ttk.Button(bar3, text="Delete", style="Compact.TButton", command=self.delete_selected_student).pack(side=tk.LEFT, padx=(0, 4))
        ttk.Button(bar3, text="Clear Cell", style="Compact.TButton", command=self.clear_selected_status).pack(side=tk.LEFT, padx=(0, 4))
        self.mark_unmarked_btn = ttk.Button(
            bar3,
            text="Mark Unmarked",
            style="Compact.TButton",
            command=lambda: self.mark_visible_students(self._primary_positive_status(), only_unmarked=True),
        )
        self.mark_unmarked_btn.pack(side=tk.LEFT, padx=(0, 4))
        self.undo_btn = ttk.Button(bar3, text="Undo", style="Compact.TButton", command=self.undo, state=tk.DISABLED)
        self.undo_btn.pack(side=tk.RIGHT)

        # Summary Bar
        self.summary_var = tk.StringVar()
        summary_frame = ttk.Frame(self.root, padding=(12, 2, 12, 3))
        summary_frame.pack(fill=tk.X)
        ttk.Label(summary_frame, textvariable=self.summary_var, foreground="#37474F", font=("Segoe UI", 9)).pack(anchor=tk.W)

        # Main Tabbed Area (Excel Sheet View first, Weekly Roll Call second)
        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 4))

        self.sheet = ExcelSheetFrame(
            self.notebook,
            on_select_cell=self._on_sheet_select_cell,
            on_cycle_cell=self._on_sheet_cycle_cell,
            on_edit_student=self._on_sheet_edit_student,
            on_context_menu=self._on_sheet_context_menu,
            on_sort_column=self._sort_by_column,
            on_select_week=self._select_week_from_sheet,
        )
        self.notebook.add(self.sheet, text="Attendance Sheet (Excel)")

        roll_tab = ttk.Frame(self.notebook)
        self.notebook.add(roll_tab, text="Weekly Roll Call")
        roll_tab.rowconfigure(0, weight=1)
        roll_tab.columnconfigure(0, weight=1)

        columns = ("id", "name", "gender", "class", "status", "breakdown", "bonus", "total", "score")
        self.tree = ttk.Treeview(roll_tab, columns=columns, show="headings", selectmode="browse")

        self.tree.column("id", width=70, minwidth=55, stretch=False, anchor=tk.CENTER)
        self.tree.column("name", width=210, minwidth=140, stretch=True, anchor=tk.W)
        self.tree.column("gender", width=70, minwidth=60, stretch=False, anchor=tk.CENTER)
        self.tree.column("class", width=105, minwidth=75, stretch=False, anchor=tk.CENTER)
        self.tree.column("status", width=115, minwidth=95, stretch=False, anchor=tk.CENTER)
        self.tree.column("breakdown", width=115, minwidth=90, stretch=False, anchor=tk.CENTER)
        self.tree.column("bonus", width=65, minwidth=55, stretch=False, anchor=tk.CENTER)
        self.tree.column("total", width=100, minwidth=80, stretch=False, anchor=tk.CENTER)
        self.tree.column("score", width=110, minwidth=90, stretch=False, anchor=tk.CENTER)

        y_scrollbar = ttk.Scrollbar(roll_tab, orient=tk.VERTICAL, command=self.tree.yview)
        x_scrollbar = ttk.Scrollbar(roll_tab, orient=tk.HORIZONTAL, command=self.tree.xview)
        self.tree.configure(yscrollcommand=y_scrollbar.set, xscrollcommand=x_scrollbar.set)
        self.tree.grid(row=0, column=0, sticky=tk.NSEW)
        y_scrollbar.grid(row=0, column=1, sticky=tk.NS)
        x_scrollbar.grid(row=1, column=0, sticky=tk.EW)

        self.row_context_menu = tk.Menu(self.root, tearoff=0)
        self.tree.bind("<Double-1>", lambda _e: self.edit_selected_student_dialog())
        self.tree.bind("<Button-3>", self._on_tree_right_click)
        self.notebook.bind("<<NotebookTabChanged>>", lambda _e: self._focus_active_view())

        # Keyboard shortcuts (guarded against text input focus)
        self.root.bind("<Left>", lambda _e: self._on_hotkey_cycle(-1))
        self.root.bind("<Right>", lambda _e: self._on_hotkey_cycle(1))
        self.root.bind("<space>", lambda _e: self._on_hotkey_cycle(1))
        self.root.bind("<Delete>", lambda _e: self._on_hotkey_clear())
        self.root.bind("<BackSpace>", lambda _e: self._on_hotkey_clear())
        self.root.bind("<Control-s>", lambda _e: self.save_data())
        self.root.bind("<Control-S>", lambda _e: self.save_data())
        self.root.bind("<Control-o>", lambda _e: self.open_file_dialog())
        self.root.bind("<Control-O>", lambda _e: self.open_file_dialog())
        self.root.bind("<Control-z>", lambda _e: self._on_hotkey_undo())
        self.root.bind("<Control-Z>", lambda _e: self._on_hotkey_undo())
        for num in range(1, 10):
            self.root.bind(f"<Key-{num}>", lambda _e, idx=num - 1: self._on_number_hotkey(idx))
            self.root.bind(f"<KP_{num}>", lambda _e, idx=num - 1: self._on_number_hotkey(idx))

        # Bottom Controls: Compact Status Buttons + Save
        bottom_outer = ttk.Frame(self.root, padding=(10, 4, 10, 8))
        bottom_outer.pack(fill=tk.X)

        self.status_buttons_frame = ttk.Frame(bottom_outer)
        self.status_buttons_frame.pack(side=tk.LEFT, fill=tk.X, expand=True)

        save_wrap = ttk.Frame(bottom_outer)
        save_wrap.pack(side=tk.RIGHT, anchor=tk.S, padx=(8, 0))
        self.save_btn = make_action_button(save_wrap, "Save", "#1976D2", self.save_data, padx=14, pady=3)
        self.save_btn.pack()

    def _focus_active_view(self):
        try:
            current_tab = self.notebook.index("current")
        except tk.TclError:
            current_tab = 0
        if current_tab == 0:
            self.sheet.body_canvas.focus_set()
        else:
            self.tree.focus_set()

    def _apply_week_from_spinbox(self):
        self.load_week_data()
        self._focus_active_view()

    def _on_class_filter_changed(self, _event=None):
        self.refresh_table()
        self._focus_active_view()

    def _on_filter_toggled(self):
        self.refresh_table()
        self._focus_active_view()

    def _on_full_text_toggled(self):
        self.sheet.set_show_full_text(self.full_text_var.get())
        self.refresh_table()
        self._focus_active_view()

    def _on_search_return(self, _event=None):
        if self._search_after_id is not None:
            self.root.after_cancel(self._search_after_id)
            self._search_after_id = None
        self.refresh_table()
        self._focus_active_view()

    def _clear_search(self):
        self.search_var.set("")
        if self._search_after_id is not None:
            self.root.after_cancel(self._search_after_id)
            self._search_after_id = None
        self.refresh_table()
        self._focus_active_view()

    def _schedule_search_refresh(self, *_args):
        if self._search_after_id is not None:
            self.root.after_cancel(self._search_after_id)
        self._search_after_id = self.root.after(80, self._run_debounced_search)

    def _run_debounced_search(self):
        self._search_after_id = None
        self.refresh_table()

    def _is_typing_in_input(self) -> bool:
        focused = self.root.focus_get()
        return isinstance(focused, (tk.Entry, ttk.Entry, ttk.Spinbox, tk.Text, ttk.Combobox))

    def _on_hotkey_cycle(self, direction: int):
        if self._is_typing_in_input():
            return
        self.change_status_keyboard(direction)

    def _on_hotkey_clear(self):
        if self._is_typing_in_input():
            return
        self.clear_selected_status()

    def _on_hotkey_undo(self):
        if self._is_typing_in_input():
            return
        self.undo()

    def _on_number_hotkey(self, status_idx: int):
        if self._is_typing_in_input():
            return
        if 0 <= status_idx < len(self.config.statuses):
            self.set_status_for_selected(self.config.statuses[status_idx].name)

    def _primary_positive_status(self) -> str:
        return max(self.config.statuses, key=lambda r: r.weight).name

    def _rebuild_status_buttons(self):
        for widget in self.status_buttons_frame.winfo_children():
            widget.destroy()
        self.status_buttons.clear()

        max_per_row = 5
        for idx, rule in enumerate(self.config.statuses):
            shortcut = f"{idx + 1} " if idx < 9 else ""
            label = f"{shortcut}{rule.name} ({rule.weight:g})"
            btn = make_action_button(
                self.status_buttons_frame,
                text=label,
                bg=rule.color,
                command=lambda name=rule.name: self.set_status_for_selected(name),
                padx=8,
                pady=3,
            )
            r = idx // max_per_row
            c = idx % max_per_row
            btn.grid(row=r, column=c, padx=(0, 5), pady=(0, 3 if len(self.config.statuses) > max_per_row else 0), sticky=tk.W)
            self.status_buttons.append(btn)

        if hasattr(self, "mark_unmarked_btn"):
            self.mark_unmarked_btn.configure(text=f"Mark Unmarked {self._primary_positive_status()}")

    def _apply_tree_headers_and_tags(self):
        headers = {
            "id": "ID",
            "name": "Name",
            "gender": "Gender",
            "class": "Class",
            "status": f"Week {self.current_week} Status",
            "breakdown": "Summary",
            "bonus": "Bonus",
            "total": self.config.total_column_header,
            "score": f"Score ({self.config.target_scale:g}pt)",
        }
        for col_id, title in headers.items():
            arrow = ""
            if self.sort_column == col_id:
                arrow = " v" if self.sort_reverse else " ^"
            self.tree.heading(col_id, text=title + arrow, command=lambda c=col_id: self._sort_by_column(c))

        self.tree.tag_configure("unmarked", background="#FFFFFF", foreground="#78909C")
        self.tree.tag_configure("unmarked_risk", background="#FFF3F0", foreground="#B71C1C")
        self.tree.tag_configure("custom_numeric", background="#ECEFF1", foreground="#263238")
        for rule in self.config.statuses:
            self.tree.tag_configure(
                f"status::{rule.name}",
                background=pastel_tint(rule.color),
                foreground="#1A1A1A",
            )
            self.tree.tag_configure(
                f"status::{rule.name}::risk",
                background=pastel_tint(rule.color),
                foreground="#B71C1C",
            )

    def _refresh_class_filter(self):
        classes = sorted({s.your_class for s in self.students if s.your_class})
        options = ["All Classes", *classes]
        current = self.class_filter_var.get()
        self.class_combo.configure(values=options)
        if current not in options:
            self.class_filter_var.set("All Classes")

    def _step_week(self, delta: int, focus_view: bool = False):
        new_week = max(1, min(self.config.total_weeks, self.current_week + delta))
        if new_week != self.current_week:
            self.week_var.set(new_week)
            self.load_week_data()
        if focus_view:
            self._focus_active_view()

    def _select_week_from_sheet(self, week_num: int):
        wk = max(1, min(self.config.total_weeks, int(week_num)))
        if wk != self.current_week:
            self.week_var.set(wk)
            self.load_week_data()

    def _on_sheet_select_cell(self, student_idx: int, week_num: Optional[int]):
        if self.tree.exists(str(student_idx)):
            self.tree.selection_set(str(student_idx))
            self.tree.focus(str(student_idx))
        if week_num is not None and week_num != self.current_week:
            self.week_var.set(week_num)
            self.load_week_data()

    def _on_sheet_cycle_cell(self, student_idx: int, week_num: int):
        if not (0 <= student_idx < len(self.students)):
            return
        self._push_undo("Cycle Cell")
        if week_num != self.current_week:
            self.current_week = week_num
            self.week_var.set(week_num)
            for s in self.students:
                s.set_active_week(week_num)
        self.students[student_idx].cycle_status(1)
        self._mark_dirty(True)
        self.load_week_data()

    def _on_sheet_edit_student(self, student_idx: int):
        if self.tree.exists(str(student_idx)):
            self.tree.selection_set(str(student_idx))
            self.tree.focus(str(student_idx))
            self.edit_selected_student_dialog()

    def _on_sheet_context_menu(self, event, student_idx: int, week_num: Optional[int]):
        target_week = week_num if week_num is not None else self.current_week
        self._show_row_context_menu(event, student_idx, target_week)

    def _on_grid_cell_status(self, student_idx: int, week_num: int, status_name: Optional[str]):
        if not (0 <= student_idx < len(self.students)):
            return
        self._push_undo("Edit Sheet Cell")
        student = self.students[student_idx]
        if status_name is None:
            student.clear_status(week_num=week_num)
        else:
            student.set_status(status_name, week_num=week_num)
        self._mark_dirty(True)
        self.refresh_table()

    def load_week_data(self):
        try:
            wk = int(self.week_var.get())
        except (ValueError, tk.TclError):
            wk = self.current_week
        wk = max(1, min(self.config.total_weeks, wk))
        self.current_week = wk
        self.week_var.set(wk)
        self.week_spinbox.configure(to=self.config.total_weeks)

        for student in self.students:
            student.set_active_week(self.current_week)

        wk_weight = self.config.week_weight(self.current_week)
        if math.isclose(wk_weight, 0.0, abs_tol=1e-9):
            wk_desc = f"of {self.config.total_weeks}  |  Holiday (0x)"
        elif math.isclose(wk_weight, 1.0, abs_tol=1e-9):
            wk_desc = f"of {self.config.total_weeks}"
        else:
            wk_desc = f"of {self.config.total_weeks}  |  {wk_weight:g}x"
        self.week_info_var.set(wk_desc)

        self._apply_tree_headers_and_tags()
        self.refresh_table()

    def _filtered_student_indices(self, cached_metrics: Optional[dict[int, tuple]] = None) -> list[int]:
        class_filter = self.class_filter_var.get()
        query = self.search_var.get().strip().lower()
        at_risk_only = self.at_risk_only_var.get()
        matched = []
        for idx, student in enumerate(self.students):
            if class_filter != "All Classes" and student.your_class != class_filter:
                continue
            if at_risk_only:
                risk = cached_metrics[idx][2] if cached_metrics and idx in cached_metrics else student.is_at_risk()
                if not risk:
                    continue
            if query:
                haystack = f"{student.student_id} {student.display_name} {student.your_class}".lower()
                if query not in haystack:
                    continue
            matched.append(idx)

        if self.sort_column:
            matched.sort(
                key=lambda idx: self._sort_key(
                    self.students[idx],
                    self.sort_column,
                    cached_metrics.get(idx) if cached_metrics else None,
                ),
                reverse=self.sort_reverse,
            )
        return matched

    @staticmethod
    def _sort_key(student: Student, column: str, metrics: Optional[tuple] = None):
        if column == "id":
            sid = student.student_id
            return (0, int(sid)) if sid.isdigit() else (1, sid.lower())
        if column == "name":
            return student.display_name.lower()
        if column == "gender":
            return student.gender.lower()
        if column == "class":
            return student.your_class.lower()
        if column == "status":
            return student.week_display_text().lower()
        if column == "breakdown":
            return student.breakdown_text().lower()
        if column == "bonus":
            return student.adjustment
        if column == "total":
            return metrics[0] if metrics is not None else student.total_score
        if column == "score":
            return metrics[1] if metrics is not None else student.scaled_score
        return student.student_id

    def _sort_by_column(self, column: str):
        if self.sort_column == column:
            self.sort_reverse = not self.sort_reverse
        else:
            self.sort_column = column
            self.sort_reverse = False
        self._apply_tree_headers_and_tags()
        self.refresh_table()

    def _row_values_and_tag(
        self,
        student: Student,
        metrics: Optional[tuple] = None,
    ) -> tuple[tuple, str]:
        dec = self.config.decimal_places
        bonus_str = f"{student.adjustment:+g}" if abs(student.adjustment) > 1e-9 else "-"
        status_text = student.week_display_text()
        if metrics is not None:
            total_val, scaled_val, at_risk, breakdown = metrics
        else:
            total_val = student.total_score
            scaled_val = student.scaled_score
            at_risk = student.is_at_risk()
            breakdown = student.breakdown_text()

        breakdown_display = f"! {breakdown}" if at_risk else breakdown

        if not student.is_week_marked():
            tag = "unmarked_risk" if at_risk else "unmarked"
        elif self.config.get_status(status_text) is not None:
            tag = f"status::{status_text}::risk" if at_risk else f"status::{status_text}"
        else:
            tag = "custom_numeric"

        values = (
            student.student_id,
            student.display_name,
            student.gender,
            student.your_class,
            status_text,
            breakdown_display,
            bonus_str,
            format_number(total_val, dec),
            format_number(scaled_val, dec),
        )
        return values, tag

    def refresh_table(self):
        selected = self.tree.selection()
        selected_iid = selected[0] if selected else None

        for item in self.tree.get_children():
            self.tree.delete(item)

        cached_metrics = {
            idx: (student.total_score, student.scaled_score, student.is_at_risk(), student.breakdown_text())
            for idx, student in enumerate(self.students)
        }
        self.visible_indices = self._filtered_student_indices(cached_metrics=cached_metrics)
        for idx in self.visible_indices:
            student = self.students[idx]
            values, tag = self._row_values_and_tag(student, metrics=cached_metrics[idx])
            self.tree.insert("", tk.END, iid=str(idx), values=values, tags=(tag,))

        active_idx: Optional[int] = None
        if selected_iid and self.tree.exists(selected_iid):
            self.tree.selection_set(selected_iid)
            self.tree.focus(selected_iid)
            active_idx = int(selected_iid)
        elif self.visible_indices:
            first_iid = str(self.visible_indices[0])
            self.tree.selection_set(first_iid)
            self.tree.focus(first_iid)
            active_idx = self.visible_indices[0]

        self._update_summary_bar(cached_metrics=cached_metrics)
        self.sheet.refresh(
            self.students,
            self.visible_indices,
            self.config,
            active_week=self.current_week,
            sort_column=self.sort_column,
            sort_reverse=self.sort_reverse,
            selected_student_idx=active_idx,
        )

    def update_row(self, idx: int):
        if not self.tree.exists(str(idx)):
            return
        values, tag = self._row_values_and_tag(self.students[idx])
        self.tree.item(str(idx), values=values, tags=(tag,))
        self._update_summary_bar()
        self.sheet.refresh(
            self.students,
            self.visible_indices,
            self.config,
            active_week=self.current_week,
            sort_column=self.sort_column,
            sort_reverse=self.sort_reverse,
            selected_student_idx=idx,
        )

    def _update_summary_bar(self, cached_metrics: Optional[dict[int, tuple]] = None):
        counts = {rule.name: 0 for rule in self.config.statuses}
        unmarked = 0
        at_risk_count = 0
        scaled_sum = 0.0
        for idx in self.visible_indices:
            student = self.students[idx]
            if not student.is_week_marked():
                unmarked += 1
            else:
                st = student.week_status_text()
                if st in counts:
                    counts[st] += 1
            if cached_metrics and idx in cached_metrics:
                scaled_sum += cached_metrics[idx][1]
                if cached_metrics[idx][2]:
                    at_risk_count += 1
            else:
                scaled_sum += student.scaled_score
                if student.is_at_risk():
                    at_risk_count += 1

        avg_scaled = scaled_sum / len(self.visible_indices) if self.visible_indices else 0.0
        parts = [f"Showing {len(self.visible_indices)}/{len(self.students)}"]
        for name, cnt in counts.items():
            parts.append(f"{name}: {cnt}")
        parts.append(f"Unmarked: {unmarked}")
        if self.config.absence_warning_limit is not None or self.config.min_passing_percent is not None:
            parts.append(f"At Risk: {at_risk_count}")
        parts.append(
            f"Avg: {format_number(avg_scaled, self.config.decimal_places)} / {self.config.target_scale:g}pt"
        )
        self.summary_var.set("  |  ".join(parts))

    def _push_undo(self, label: str):
        snapshot = copy.deepcopy(self.students)
        self._undo_stack.append((label, snapshot, self.dirty, self.current_week))
        if len(self._undo_stack) > MAX_UNDO_STEPS:
            self._undo_stack.pop(0)
        self._update_undo_controls()

    def _update_undo_controls(self):
        has_undo = bool(self._undo_stack)
        if hasattr(self, "undo_btn"):
            if has_undo:
                last_label = self._undo_stack[-1][0]
                self.undo_btn.configure(state=tk.NORMAL, text=f"Undo ({last_label})")
            else:
                self.undo_btn.configure(state=tk.DISABLED, text="Undo")
        if hasattr(self, "edit_menu"):
            self.edit_menu.entryconfig(
                0,
                state=tk.NORMAL if has_undo else tk.DISABLED,
                label=f"Undo {self._undo_stack[-1][0]}" if has_undo else "Undo",
            )

    def undo(self):
        if not self._undo_stack:
            return
        _label, snapshot, prev_dirty, prev_week = self._undo_stack.pop()
        self.students[:] = snapshot
        for student in self.students:
            student.set_config(self.config)
        self.current_week = max(1, min(self.config.total_weeks, prev_week))
        self.week_var.set(self.current_week)
        self._refresh_class_filter()
        self._update_undo_controls()
        self._mark_dirty(prev_dirty)
        self.load_week_data()

    def _mark_dirty(self, dirty: bool = True):
        self.dirty = dirty
        self._update_window_title()

    def _update_window_title(self):
        basename = os.path.basename(self.csv_filename) if self.csv_filename else "Untitled"
        star = "*" if self.dirty else ""
        self.root.title(f"Student Attendance Tracker - {basename}{star}")
        self.file_label_var.set(f"File: {basename}{star}  ({len(self.students)} students)")

    def _show_row_context_menu(self, event, idx: int, week_num: int):
        student = self.students[idx]
        self.row_context_menu.delete(0, tk.END)
        self.row_context_menu.add_command(
            label=f"{student.display_name} — Week {week_num}",
            state=tk.DISABLED,
        )
        self.row_context_menu.add_separator()
        for rule in self.config.statuses:
            self.row_context_menu.add_command(
                label=f"Mark {rule.name} ({rule.weight:g})",
                command=lambda s=idx, w=week_num, n=rule.name: self._on_grid_cell_status(s, w, n),
            )
        self.row_context_menu.add_command(
            label="Clear Status",
            command=lambda s=idx, w=week_num: self._on_grid_cell_status(s, w, None),
        )
        self.row_context_menu.add_separator()
        self.row_context_menu.add_command(label="Edit Student / Bonus...", command=self.edit_selected_student_dialog)
        self.row_context_menu.add_command(label="Delete Student", command=self.delete_selected_student)
        self.row_context_menu.tk_popup(event.x_root, event.y_root)

    def _on_tree_right_click(self, event):
        row_id = self.tree.identify_row(event.y)
        if not row_id:
            return
        self.tree.selection_set(row_id)
        self.tree.focus(row_id)
        self._show_row_context_menu(event, int(row_id), self.current_week)

    def set_status_for_selected(self, status: str):
        selected = self.tree.selection()
        if not selected:
            return
        idx = int(selected[0])
        self._push_undo(f"Mark {status}")
        self.students[idx].set_status(status)
        self.update_row(idx)
        self._mark_dirty(True)
        self.move_selection_down()

    def clear_selected_status(self):
        selected = self.tree.selection()
        if not selected:
            return
        idx = int(selected[0])
        if not self.students[idx].is_week_marked():
            return
        self._push_undo("Clear Status")
        self.students[idx].clear_status()
        self.update_row(idx)
        self._mark_dirty(True)

    def change_status_keyboard(self, direction: int):
        selected = self.tree.selection()
        if not selected:
            return
        idx = int(selected[0])
        self._push_undo("Cycle Status")
        self.students[idx].cycle_status(direction)
        self.update_row(idx)
        self._mark_dirty(True)

    def move_selection_down(self):
        selected = self.tree.selection()
        if not selected:
            return
        children = self.tree.get_children()
        if not children:
            return
        try:
            pos = children.index(selected[0])
        except ValueError:
            return
        if pos < len(children) - 1:
            next_iid = children[pos + 1]
            self.tree.selection_set(next_iid)
            self.tree.focus(next_iid)
            self.tree.see(next_iid)
            self.sheet.set_selected_cell(int(next_iid), self.current_week)

    def mark_visible_students(self, status_name: str, only_unmarked: bool = True):
        if self.config.get_status(status_name) is None:
            status_name = self._primary_positive_status()
        targets = [
            idx
            for idx in self.visible_indices
            if not (only_unmarked and self.students[idx].is_week_marked())
        ]
        if not targets:
            return
        self._push_undo(f"Bulk {status_name}")
        for idx in targets:
            self.students[idx].set_status(status_name)
        self._mark_dirty(True)
        self.refresh_table()

    def add_student_dialog(self):
        existing_ids = {s.student_id for s in self.students}
        default_cls = self.class_filter_var.get()
        if default_cls == "All Classes":
            default_cls = self.students[0].your_class if self.students else "Class A"
        dlg = StudentDialog(self.root, "Add Student", existing_ids, default_class=default_cls)
        if dlg.result is None:
            return
        self._push_undo("Add Student")
        data = dlg.result
        new_student = Student(
            student_id=data["student_id"],
            first_name=data["first_name"],
            last_name=data["last_name"],
            gender=data["gender"],
            your_class=data["your_class"],
            weeks_data={},
            config=self.config,
            adjustment=data["adjustment"],
            notes=data["notes"],
        )
        new_student.set_active_week(self.current_week)
        self.students.append(new_student)
        self._mark_dirty(True)
        self._refresh_class_filter()
        self.refresh_table()
        new_iid = str(len(self.students) - 1)
        if self.tree.exists(new_iid):
            self.tree.selection_set(new_iid)
            self.tree.see(new_iid)
            self.sheet.set_selected_cell(len(self.students) - 1, self.current_week)

    def paste_import_dialog(self):
        existing_ids = {s.student_id for s in self.students}
        default_cls = self.class_filter_var.get()
        if default_cls == "All Classes":
            default_cls = self.students[0].your_class if self.students else "Class A"
        dlg = PasteRosterDialog(self.root, mode="append", existing_ids=existing_ids, default_class=default_cls)
        if not dlg.result:
            return
        self._push_undo("Paste Students")
        for item in dlg.result:
            st = Student(
                student_id=item["student_id"],
                first_name=item["first_name"],
                last_name=item["last_name"],
                gender=item["gender"],
                your_class=item["your_class"],
                weeks_data={},
                config=self.config,
            )
            st.set_active_week(self.current_week)
            self.students.append(st)
        self._mark_dirty(True)
        self._refresh_class_filter()
        self.refresh_table()

    def new_roster_dialog(self):
        if not self._confirm_discard_unsaved():
            return
        dlg = PasteRosterDialog(self.root, mode="new", default_class="Class A")
        if dlg.result is None:
            return
        save_path = filedialog.asksaveasfilename(
            parent=self.root,
            title="Choose Location for New Roster",
            defaultextension=".csv",
            initialfile="new_roster.csv",
            filetypes=[("CSV File", "*.csv"), ("Excel Workbook", "*.xlsx")],
        )
        if not save_path:
            return

        new_students = [
            Student(
                student_id=item["student_id"],
                first_name=item["first_name"],
                last_name=item["last_name"],
                gender=item["gender"],
                your_class=item["your_class"],
                weeks_data={},
                config=self.config,
            )
            for item in dlg.result
        ]
        self.students = new_students
        self.preserved_columns = []
        self.csv_filename = save_path
        self._undo_stack.clear()
        self._update_undo_controls()
        self._refresh_class_filter()
        self.load_week_data()
        self._mark_dirty(True)

    def edit_selected_student_dialog(self):
        selected = self.tree.selection()
        if not selected:
            return
        idx = int(selected[0])
        student = self.students[idx]
        existing_ids = {s.student_id for s in self.students}
        dlg = StudentDialog(self.root, "Edit Student & Bonus Score", existing_ids, student=student)
        if dlg.result is None:
            return
        self._push_undo("Edit Student")
        data = dlg.result
        student.student_id = data["student_id"]
        student.first_name = data["first_name"]
        student.last_name = data["last_name"]
        student.gender = data["gender"]
        student.your_class = data["your_class"]
        student.adjustment = data["adjustment"]
        student.notes = data["notes"]
        self._mark_dirty(True)
        self._refresh_class_filter()
        self.refresh_table()

    def delete_selected_student(self):
        selected = self.tree.selection()
        if not selected:
            return
        idx = int(selected[0])
        student = self.students[idx]
        confirm = messagebox.askyesno(
            "Delete Student",
            f"Remove {student.display_name} (ID: {student.student_id}) from the list?",
            parent=self.root,
        )
        if not confirm:
            return
        self._push_undo("Delete Student")
        del self.students[idx]
        self._mark_dirty(True)
        self._refresh_class_filter()
        self.refresh_table()

    def _collect_usage_metadata(self) -> tuple[set[str], int]:
        used_statuses: set[str] = set()
        max_marked_week = 0
        for student in self.students:
            for wk in range(1, max(self.config.total_weeks, 52) + 1):
                raw = student.weeks.get(f"Week {wk}", "")
                if str(raw).strip():
                    max_marked_week = max(max_marked_week, wk)
                status_name, _, marked = self.config.resolve_cell(raw)
                if marked and status_name:
                    used_statuses.add(status_name)
        return used_statuses, max_marked_week

    def open_score_settings(self):
        used_statuses, max_marked_week = self._collect_usage_metadata()
        dlg = ScoreSettingsDialog(
            self.root,
            self.config,
            current_week=self.current_week,
            used_statuses=used_statuses,
            max_marked_week=max_marked_week,
        )
        if dlg.result is None:
            return
        if dlg.status_renames or dlg.status_removed:
            self._push_undo("Migrate Statuses")
        self.config = dlg.result
        migrate_student_statuses(self.students, dlg.status_renames, dlg.status_removed)
        for student in self.students:
            student.set_config(self.config)
        try:
            self.config.save_for_data_file(self.config_path, self.csv_filename)
        except OSError as exc:
            messagebox.showwarning("Config Save Warning", f"Could not save config file:\n{exc}", parent=self.root)

        self.current_week = max(1, min(self.config.total_weeks, self.current_week))
        self.week_var.set(self.current_week)
        self._rebuild_status_buttons()
        self.load_week_data()
        self._mark_dirty(True)

    def _confirm_discard_unsaved(self) -> bool:
        if not self.dirty:
            return True
        choice = messagebox.askyesnocancel(
            "Unsaved Changes",
            "You have unsaved attendance changes. Save before continuing?",
            parent=self.root,
        )
        if choice is None:
            return False
        if choice:
            return self.save_data()
        return True

    def open_file_dialog(self):
        if not self._confirm_discard_unsaved():
            return
        path = filedialog.askopenfilename(
            parent=self.root,
            title="Open Student Attendance File",
            filetypes=[("Attendance Files", "*.csv *.xlsx *.xls"), ("CSV Files", "*.csv"), ("Excel Files", "*.xlsx *.xls")],
        )
        if not path:
            return
        file_config = ScoringConfig.load_for_data_file(self.config_path, path)
        try:
            students, preserved = load_students_with_meta(path, config=file_config, sync_weeks=True)
            if not students:
                raise ValueError("No valid student rows found in the selected file.")
        except (OSError, ValueError, ImportError) as exc:
            messagebox.showerror("Open Failed", str(exc), parent=self.root)
            return

        self.config = file_config
        self.students = students
        self.preserved_columns = preserved
        self.csv_filename = path
        self._undo_stack.clear()
        self._update_undo_controls()
        self.current_week = min(self.current_week, self.config.total_weeks)
        self.week_var.set(self.current_week)
        self._refresh_class_filter()
        self._rebuild_status_buttons()
        self.load_week_data()
        self._mark_dirty(False)

    def save_as_dialog(self):
        path = filedialog.asksaveasfilename(
            parent=self.root,
            title="Save Attendance As",
            defaultextension=".csv",
            filetypes=[("CSV File", "*.csv"), ("Excel Workbook", "*.xlsx")],
        )
        if not path:
            return
        self.save_data(target_path=path)

    def export_html_report_dialog(self):
        default_name = os.path.splitext(os.path.basename(self.csv_filename or "attendance"))[0] + "_report.html"
        path = filedialog.asksaveasfilename(
            parent=self.root,
            title="Export HTML Attendance Report",
            defaultextension=".html",
            initialfile=default_name,
            filetypes=[("HTML Report", "*.html")],
        )
        if not path:
            return
        export_students = [self.students[idx] for idx in self.visible_indices] if self.visible_indices else self.students
        try:
            save_html_report(
                path,
                export_students,
                self.config,
                source_name=os.path.basename(self.csv_filename),
            )
            messagebox.showinfo("Report Exported", f"HTML attendance report saved to:\n{path}", parent=self.root)
        except OSError as exc:
            messagebox.showerror("Export Failed", f"Could not export HTML report: {exc}", parent=self.root)

    def save_data(self, target_path: Optional[str] = None) -> bool:
        config = getattr(self, "config", None) or ScoringConfig.default()
        preserved = getattr(self, "preserved_columns", None)
        destination = target_path or self.csv_filename
        try:
            save_students_to_file(destination, self.students, config, preserved)
            self.csv_filename = destination
            if hasattr(self, "root"):
                self._mark_dirty(False)
            messagebox.showinfo("Success", f"Attendance data saved successfully to:\n{self.csv_filename}")
            return True
        except Exception as exc:
            messagebox.showerror("Error", f"Could not save file: {exc}")
            return False

    def _on_close(self):
        if self._confirm_discard_unsaved():
            if self._search_after_id is not None:
                self.root.after_cancel(self._search_after_id)
                self._search_after_id = None
            self.root.destroy()

    def show_shortcuts_help(self):
        shortcuts = [
            "Click Any Sheet Cell : Select student & week directly",
            "Left / Right / Space : Cycle status for selected cell",
            "1 - 9 / Numpad       : Assign status and move down one row",
            "Tab / Shift+Tab      : Move across week columns in sheet",
            "Delete / Backspace   : Clear status (set back to Unmarked)",
            "Right-Click Cell/Row : Quick status / edit menu",
            "Double-Click Week    : Cycle cell status in sheet",
            "Double-Click Name    : Edit student details, Bonus (+/-), or Notes",
            "Ctrl + Z             : Undo last change",
            "Ctrl + S / Ctrl + O  : Save / Open attendance file",
        ]
        messagebox.showinfo("Keyboard Shortcuts & Tips", "\n".join(shortcuts), parent=self.root)
