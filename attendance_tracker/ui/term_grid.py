import tkinter as tk
from tkinter import ttk
from typing import Callable, Optional

from ..models import Student
from ..scoring import ScoringConfig, format_number


class TermGridFrame(ttk.Frame):
    """Multi-week matrix view showing every student's status across all configured weeks."""

    def __init__(
        self,
        parent: tk.Misc,
        on_set_cell_status: Callable[[int, int, Optional[str]], None],
        on_jump_to_week: Callable[[int], None],
    ):
        super().__init__(parent, padding=(10, 4, 10, 4))
        self.on_set_cell_status = on_set_cell_status
        self.on_jump_to_week = on_jump_to_week
        self._students: list[Student] = []
        self._config: ScoringConfig = ScoringConfig.default()
        self._visible_indices: list[int] = []
        self._col_keys: list[str] = []

        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)

        self.tree = ttk.Treeview(self, show="headings", selectmode="browse")
        self.y_scroll = ttk.Scrollbar(self, orient=tk.VERTICAL, command=self.tree.yview)
        self.x_scroll = ttk.Scrollbar(self, orient=tk.HORIZONTAL, command=self.tree.xview)
        self.tree.configure(yscrollcommand=self.y_scroll.set, xscrollcommand=self.x_scroll.set)

        self.tree.grid(row=0, column=0, sticky=tk.NSEW)
        self.y_scroll.grid(row=0, column=1, sticky=tk.NS)
        self.x_scroll.grid(row=1, column=0, sticky=tk.EW)

        self.tree.bind("<Double-1>", self._on_double_click)
        self.tree.bind("<Button-3>", self._on_right_click)

        self.context_menu = tk.Menu(self, tearoff=0)

    def _rebuild_columns(self, config: ScoringConfig):
        week_cols = [f"w{w}" for w in range(1, config.total_weeks + 1)]
        col_keys = ["id", "name", "class", *week_cols, "breakdown", "total", "score"]
        if col_keys == self._col_keys:
            self.tree.heading("total", text=config.total_column_header)
            self.tree.heading("score", text=f"Score ({config.target_scale:g}pt)")
            return

        self._col_keys = col_keys
        self.tree.configure(columns=col_keys)

        self.tree.heading("id", text="ID")
        self.tree.heading("name", text="Name")
        self.tree.heading("class", text="Class")
        for wk in range(1, config.total_weeks + 1):
            self.tree.heading(f"w{wk}", text=f"W{wk}")
        self.tree.heading("breakdown", text="Summary")
        self.tree.heading("total", text=config.total_column_header)
        self.tree.heading("score", text=f"Score ({config.target_scale:g}pt)")

        self.tree.column("id", width=68, minwidth=55, stretch=False, anchor=tk.CENTER)
        self.tree.column("name", width=180, minwidth=130, stretch=True, anchor=tk.W)
        self.tree.column("class", width=95, minwidth=75, stretch=False, anchor=tk.CENTER)
        for wk in range(1, config.total_weeks + 1):
            self.tree.column(f"w{wk}", width=42, minwidth=36, stretch=False, anchor=tk.CENTER)
        self.tree.column("breakdown", width=115, minwidth=90, stretch=False, anchor=tk.CENTER)
        self.tree.column("total", width=95, minwidth=80, stretch=False, anchor=tk.CENTER)
        self.tree.column("score", width=100, minwidth=85, stretch=False, anchor=tk.CENTER)

    def refresh(self, students: list[Student], visible_indices: list[int], config: ScoringConfig):
        self._students = students
        self._visible_indices = list(visible_indices)
        self._config = config
        self._rebuild_columns(config)

        for item in self.tree.get_children():
            self.tree.delete(item)

        self.tree.tag_configure("normal", background="#FFFFFF", foreground="#1A1A1A")
        self.tree.tag_configure("at_risk", background="#FFF3F0", foreground="#B71C1C")

        codes = config.short_codes_map()
        dec = config.decimal_places

        for idx in self._visible_indices:
            student = students[idx]
            week_vals = []
            for wk in range(1, config.total_weeks + 1):
                if not student.is_week_marked(wk):
                    week_vals.append("-")
                else:
                    st = student.week_status_text(wk)
                    week_vals.append(codes.get(st, st[:2]))

            tag = "at_risk" if student.is_at_risk() else "normal"
            values = (
                student.student_id,
                student.display_name,
                student.your_class,
                *week_vals,
                student.breakdown_text(),
                format_number(student.total_score, dec),
                format_number(student.scaled_score, dec),
            )
            self.tree.insert("", tk.END, iid=str(idx), values=values, tags=(tag,))

    def _identify_cell(self, event) -> tuple[Optional[int], Optional[int]]:
        row_id = self.tree.identify_row(event.y)
        col_ref = self.tree.identify_column(event.x)
        if not row_id or not col_ref or not col_ref.startswith("#"):
            return None, None
        try:
            student_idx = int(row_id)
            col_pos = int(col_ref[1:]) - 1
        except ValueError:
            return None, None
        if not (0 <= col_pos < len(self._col_keys)):
            return student_idx, None
        col_key = self._col_keys[col_pos]
        if col_key.startswith("w") and col_key[1:].isdigit():
            return student_idx, int(col_key[1:])
        return student_idx, None

    def _on_double_click(self, event):
        _student_idx, week_num = self._identify_cell(event)
        if week_num is not None:
            self.on_jump_to_week(week_num)

    def _on_right_click(self, event):
        student_idx, week_num = self._identify_cell(event)
        if student_idx is None:
            return
        self.tree.selection_set(str(student_idx))
        self.tree.focus(str(student_idx))

        if week_num is None:
            return
        self.context_menu.delete(0, tk.END)
        student = self._students[student_idx]
        self.context_menu.add_command(label=f"{student.display_name} — Week {week_num}", state=tk.DISABLED)
        self.context_menu.add_separator()
        for rule in self._config.statuses:
            self.context_menu.add_command(
                label=f"Set {rule.name} ({rule.weight:g})",
                command=lambda s=student_idx, w=week_num, n=rule.name: self.on_set_cell_status(s, w, n),
            )
        self.context_menu.add_command(
            label="Clear Week Status",
            command=lambda s=student_idx, w=week_num: self.on_set_cell_status(s, w, None),
        )
        self.context_menu.add_separator()
        self.context_menu.add_command(
            label=f"Open Week {week_num} in Roll Call",
            command=lambda w=week_num: self.on_jump_to_week(w),
        )
        self.context_menu.tk_popup(event.x_root, event.y_root)
