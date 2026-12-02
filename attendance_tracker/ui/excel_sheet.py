import math
import tkinter as tk
from tkinter import ttk
from typing import Callable, Optional

from ..models import Student
from ..scoring import ScoringConfig, format_number, pastel_tint

GRID_LINE = "#D0D7DE"
HEADER_BG = "#F3F6FA"
HEADER_ACTIVE_BG = "#D9EAD3"
HEADER_HOLIDAY_BG = "#E8EAED"
GUTTER_ACTIVE_BG = "#E2EFDA"
ROW_ALT_BG = "#FAFCFE"
ROW_RISK_BG = "#FFF3F0"
EXCEL_SELECT_COLOR = "#217346"


class ExcelSheetFrame(ttk.Frame):
    """Canvas-backed Excel-style attendance grid with cell borders, color fills, and pinned headers."""

    ROW_HEIGHT = 25
    HEADER_HEIGHT = 28

    def __init__(
        self,
        parent: tk.Misc,
        on_select_cell: Callable[[int, Optional[int]], None],
        on_cycle_cell: Callable[[int, int], None],
        on_edit_student: Callable[[int], None],
        on_context_menu: Callable[[tk.Event, int, Optional[int]], None],
        on_sort_column: Callable[[str], None],
        on_select_week: Callable[[int], None],
    ):
        super().__init__(parent)
        self.on_select_cell = on_select_cell
        self.on_cycle_cell = on_cycle_cell
        self.on_edit_student = on_edit_student
        self.on_context_menu = on_context_menu
        self.on_sort_column = on_sort_column
        self.on_select_week = on_select_week

        self._students: list[Student] = []
        self._visible_indices: list[int] = []
        self._config: ScoringConfig = ScoringConfig.default()
        self._active_week: int = 1
        self._sort_column: Optional[str] = None
        self._sort_reverse: bool = False
        self._show_full_text: bool = False

        self.selected_student_idx: Optional[int] = None
        self.selected_col_key: str = "w1"
        self._columns: list[tuple[str, str, int, str]] = []
        self._col_bounds: list[tuple[str, int, int]] = []
        self._cell_cache: dict[tuple[int, str], tuple[str, str]] = {}

        self.rowconfigure(1, weight=1)
        self.columnconfigure(0, weight=1)

        self.header_canvas = tk.Canvas(
            self,
            height=self.HEADER_HEIGHT,
            bg=HEADER_BG,
            highlightthickness=0,
            bd=0,
        )
        self.body_canvas = tk.Canvas(
            self,
            bg="#FFFFFF",
            highlightthickness=0,
            bd=0,
            takefocus=1,
        )
        self.y_scroll = ttk.Scrollbar(self, orient=tk.VERTICAL, command=self._on_yscroll)
        self.x_scroll = ttk.Scrollbar(self, orient=tk.HORIZONTAL, command=self._on_xscroll)

        self.body_canvas.configure(
            yscrollcommand=self.y_scroll.set,
            xscrollcommand=self._sync_xscroll,
        )

        self.header_canvas.grid(row=0, column=0, sticky=tk.EW)
        self.body_canvas.grid(row=1, column=0, sticky=tk.NSEW)
        self.y_scroll.grid(row=1, column=1, sticky=tk.NS)
        self.x_scroll.grid(row=2, column=0, sticky=tk.EW)

        self.header_canvas.bind("<Button-1>", self._on_header_click)
        self.body_canvas.bind("<Button-1>", self._on_body_click)
        self.body_canvas.bind("<Double-1>", self._on_body_double_click)
        self.body_canvas.bind("<Button-3>", self._on_body_right_click)
        self.body_canvas.bind("<MouseWheel>", self._on_mousewheel)
        self.body_canvas.bind("<Shift-MouseWheel>", self._on_shift_mousewheel)
        self.body_canvas.bind("<Up>", lambda _e: self.move_row(-1))
        self.body_canvas.bind("<Down>", lambda _e: self.move_row(1))
        self.body_canvas.bind("<Tab>", lambda _e: self._on_tab(1))
        self.body_canvas.bind("<Shift-Tab>", lambda _e: self._on_tab(-1))

    def _on_yscroll(self, *args):
        self.body_canvas.yview(*args)

    def _on_xscroll(self, *args):
        self.body_canvas.xview(*args)
        self.header_canvas.xview(*args)

    def _sync_xscroll(self, first, last):
        self.x_scroll.set(first, last)
        self.header_canvas.xview_moveto(first)

    def _on_mousewheel(self, event):
        if not self._visible_indices:
            return
        delta = -1 if event.delta > 0 else 1
        self.body_canvas.yview_scroll(delta, "units")

    def _on_shift_mousewheel(self, event):
        if not self._columns:
            return
        delta = -1 if event.delta > 0 else 1
        self.body_canvas.xview_scroll(delta, "units")
        self.header_canvas.xview_moveto(self.body_canvas.xview()[0])

    def _build_columns(self):
        wk_width = 74 if self._show_full_text else 44
        cols: list[tuple[str, str, int, str]] = [
            ("_row", "#", 36, "center"),
            ("id", "ID", 66, "center"),
            ("name", "Name", 185, "w"),
            ("gender", "Gender", 62, "center"),
            ("class", "Class", 90, "center"),
        ]
        for wk in range(1, self._config.total_weeks + 1):
            is_hol = abs(self._config.week_weight(wk)) <= 1e-9
            label = f"W{wk}*" if is_hol else f"W{wk}"
            cols.append((f"w{wk}", label, wk_width, "center"))
        cols.extend([
            ("breakdown", "Summary", 100, "center"),
            ("bonus", "Bonus", 56, "center"),
            ("total", self._config.total_column_header, 94, "center"),
            ("score", f"Score ({self._config.target_scale:g}pt)", 92, "center"),
        ])
        self._columns = cols

        self._col_bounds = []
        x = 0
        for key, _title, width, _anchor in cols:
            self._col_bounds.append((key, x, x + width))
            x += width
        return x

    def set_show_full_text(self, show_full: bool):
        self._show_full_text = bool(show_full)

    def set_selected_cell(self, student_idx: Optional[int], week_num: Optional[int] = None):
        self.selected_student_idx = student_idx
        if week_num is not None:
            self.selected_col_key = f"w{max(1, min(self._config.total_weeks, int(week_num)))}"
        self._draw_selection_only()

    def refresh(
        self,
        students: list[Student],
        visible_indices: list[int],
        config: ScoringConfig,
        active_week: int = 1,
        sort_column: Optional[str] = None,
        sort_reverse: bool = False,
        selected_student_idx: Optional[int] = None,
    ):
        self._students = students
        self._visible_indices = list(visible_indices)
        self._config = config
        self._active_week = max(1, min(config.total_weeks, int(active_week)))
        self._sort_column = sort_column
        self._sort_reverse = sort_reverse
        if selected_student_idx is not None:
            self.selected_student_idx = selected_student_idx
        elif self.selected_student_idx not in self._visible_indices:
            self.selected_student_idx = self._visible_indices[0] if self._visible_indices else None

        if self.selected_col_key.startswith("w") and self.selected_col_key[1:].isdigit():
            self.selected_col_key = f"w{self._active_week}"

        total_width = self._build_columns()
        total_height = max(1, len(self._visible_indices) * self.ROW_HEIGHT)

        self.header_canvas.configure(scrollregion=(0, 0, total_width, self.HEADER_HEIGHT))
        self.body_canvas.configure(scrollregion=(0, 0, total_width, total_height))

        self._draw_headers()
        self._draw_body(total_width)

    def _draw_headers(self):
        self.header_canvas.delete("all")
        h = self.HEADER_HEIGHT
        for (key, title, width, _anchor), (_k, x1, x2) in zip(self._columns, self._col_bounds):
            bg = HEADER_BG
            if key == f"w{self._active_week}":
                bg = HEADER_ACTIVE_BG
            elif key.startswith("w") and key[1:].isdigit():
                wk = int(key[1:])
                if abs(self._config.week_weight(wk)) <= 1e-9:
                    bg = HEADER_HOLIDAY_BG

            label = title
            if self._sort_column == key:
                label = f"{title} {'v' if self._sort_reverse else '^'}"

            self.header_canvas.create_rectangle(x1, 0, x2, h, fill=bg, outline=GRID_LINE, width=1)
            self.header_canvas.create_text(
                (x1 + x2) // 2,
                h // 2,
                text=label,
                font=("Segoe UI", 9, "bold"),
                fill="#1F2937",
                width=max(10, width - 6),
            )

    def _draw_body(self, total_width: int):
        self.body_canvas.delete("all")
        self._cell_cache.clear()
        codes = self._config.short_codes_map()
        dec = self._config.decimal_places
        rh = self.ROW_HEIGHT

        for vis_row, student_idx in enumerate(self._visible_indices):
            student = self._students[student_idx]
            y1 = vis_row * rh
            y2 = y1 + rh
            is_risk = student.is_at_risk()
            is_active_row = student_idx == self.selected_student_idx
            base_bg = ROW_RISK_BG if is_risk else ("#FFFFFF" if vis_row % 2 == 0 else ROW_ALT_BG)

            row_vals: dict[str, str] = {
                "_row": str(vis_row + 1),
                "id": student.student_id,
                "name": student.display_name,
                "gender": student.gender,
                "class": student.your_class,
                "breakdown": f"! {student.breakdown_text()}" if is_risk else student.breakdown_text(),
                "bonus": f"{student.adjustment:+g}" if abs(student.adjustment) > 1e-9 else "-",
                "total": format_number(student.total_score, dec),
                "score": format_number(student.scaled_score, dec),
            }

            for (key, _title, width, anchor), (_k, x1, x2) in zip(self._columns, self._col_bounds):
                cell_bg = base_bg
                text_color = "#B71C1C" if (is_risk and key in ("_row", "id", "name", "breakdown")) else "#1F2937"
                font_spec = ("Segoe UI", 9, "bold") if key in ("score", "_row") else ("Segoe UI", 9)

                if key == "_row":
                    cell_bg = GUTTER_ACTIVE_BG if is_active_row else HEADER_BG
                    val = row_vals[key]
                elif key.startswith("w") and key[1:].isdigit():
                    wk = int(key[1:])
                    is_hol = abs(self._config.week_weight(wk)) <= 1e-9
                    if not student.is_week_marked(wk):
                        val = "-"
                        cell_bg = HEADER_HOLIDAY_BG if is_hol else base_bg
                        text_color = "#90A4AE"
                    else:
                        st_name = student.week_status_text(wk)
                        rule = self._config.get_status(st_name)
                        val = st_name if self._show_full_text else codes.get(st_name, st_name[:2])
                        if rule is not None:
                            cell_bg = pastel_tint(rule.color, 0.78)
                            text_color = "#1A1A1A"
                            font_spec = ("Segoe UI", 9, "bold")
                        else:
                            cell_bg = "#ECEFF1"
                else:
                    val = row_vals.get(key, "")

                self._cell_cache[(student_idx, key)] = (val, cell_bg)
                self.body_canvas.create_rectangle(x1, y1, x2, y2, fill=cell_bg, outline=GRID_LINE, width=1)

                if anchor == "w":
                    self.body_canvas.create_text(
                        x1 + 6,
                        (y1 + y2) // 2,
                        text=val,
                        anchor=tk.W,
                        font=font_spec,
                        fill=text_color,
                    )
                else:
                    self.body_canvas.create_text(
                        (x1 + x2) // 2,
                        (y1 + y2) // 2,
                        text=val,
                        anchor=tk.CENTER,
                        font=font_spec,
                        fill=text_color,
                    )

        self._draw_selection_only()

    def _draw_selection_only(self):
        self.body_canvas.delete("excel_sel")
        if self.selected_student_idx not in self._visible_indices:
            return
        vis_row = self._visible_indices.index(self.selected_student_idx)
        y1 = vis_row * self.ROW_HEIGHT
        y2 = y1 + self.ROW_HEIGHT

        bounds = next(((x1, x2) for k, x1, x2 in self._col_bounds if k == self.selected_col_key), None)
        if bounds is None and self._col_bounds:
            _k, x1, x2 = self._col_bounds[1]
        elif bounds is not None:
            x1, x2 = bounds
        else:
            return

        self.body_canvas.create_rectangle(
            x1 + 1,
            y1 + 1,
            x2 - 1,
            y2 - 1,
            outline=EXCEL_SELECT_COLOR,
            width=2,
            tags="excel_sel",
        )
        self._ensure_cell_visible(x1, y1, x2, y2)

    def _ensure_cell_visible(self, x1: int, y1: int, x2: int, y2: int):
        total_h = max(1, len(self._visible_indices) * self.ROW_HEIGHT)
        total_w = max(1, self._col_bounds[-1][2] if self._col_bounds else 1)
        vy0, vy1 = self.body_canvas.yview()
        vx0, vx1 = self.body_canvas.xview()

        top_frac = y1 / total_h
        bot_frac = y2 / total_h
        if top_frac < vy0:
            self.body_canvas.yview_moveto(top_frac)
        elif bot_frac > vy1:
            self.body_canvas.yview_moveto(max(0.0, bot_frac - (vy1 - vy0)))

        left_frac = x1 / total_w
        right_frac = x2 / total_w
        if left_frac < vx0:
            self.body_canvas.xview_moveto(left_frac)
            self.header_canvas.xview_moveto(left_frac)
        elif right_frac > vx1:
            new_x = max(0.0, right_frac - (vx1 - vx0))
            self.body_canvas.xview_moveto(new_x)
            self.header_canvas.xview_moveto(new_x)

    def get_cell_value(self, student_idx: int, col_key: str) -> str:
        item = self._cell_cache.get((student_idx, col_key))
        return item[0] if item else ""

    def get_cell_bg(self, student_idx: int, col_key: str) -> str:
        item = self._cell_cache.get((student_idx, col_key))
        return item[1] if item else ""

    def _col_at_x(self, canvas_x: float) -> Optional[str]:
        for key, x1, x2 in self._col_bounds:
            if x1 <= canvas_x < x2:
                return key
        return None

    def _cell_at_event(self, event) -> tuple[Optional[int], Optional[str]]:
        if not self._visible_indices:
            return None, None
        cx = self.body_canvas.canvasx(event.x)
        cy = self.body_canvas.canvasy(event.y)
        row_pos = int(cy // self.ROW_HEIGHT)
        if not (0 <= row_pos < len(self._visible_indices)):
            return None, None
        col_key = self._col_at_x(cx)
        return self._visible_indices[row_pos], col_key

    def _on_header_click(self, event):
        cx = self.header_canvas.canvasx(event.x)
        col_key = self._col_at_x(cx)
        if not col_key or col_key == "_row":
            return
        if col_key.startswith("w") and col_key[1:].isdigit():
            self.on_select_week(int(col_key[1:]))
        else:
            self.on_sort_column(col_key)

    def _on_body_click(self, event):
        self.body_canvas.focus_set()
        student_idx, col_key = self._cell_at_event(event)
        if student_idx is None:
            return
        self.selected_student_idx = student_idx
        week_num = None
        if col_key:
            self.selected_col_key = col_key
            if col_key.startswith("w") and col_key[1:].isdigit():
                week_num = int(col_key[1:])
        self._draw_selection_only()
        self.on_select_cell(student_idx, week_num)

    def _on_body_double_click(self, event):
        student_idx, col_key = self._cell_at_event(event)
        if student_idx is None:
            return
        if col_key and col_key.startswith("w") and col_key[1:].isdigit():
            self.on_cycle_cell(student_idx, int(col_key[1:]))
        else:
            self.on_edit_student(student_idx)

    def _on_body_right_click(self, event):
        self.body_canvas.focus_set()
        student_idx, col_key = self._cell_at_event(event)
        if student_idx is None:
            return
        self.selected_student_idx = student_idx
        week_num = None
        if col_key:
            self.selected_col_key = col_key
            if col_key.startswith("w") and col_key[1:].isdigit():
                week_num = int(col_key[1:])
        self._draw_selection_only()
        self.on_select_cell(student_idx, week_num)
        self.on_context_menu(event, student_idx, week_num)

    def move_row(self, delta: int) -> str:
        if not self._visible_indices:
            return "break"
        if self.selected_student_idx not in self._visible_indices:
            new_idx = self._visible_indices[0]
        else:
            pos = self._visible_indices.index(self.selected_student_idx)
            new_pos = max(0, min(len(self._visible_indices) - 1, pos + delta))
            new_idx = self._visible_indices[new_pos]
        self.selected_student_idx = new_idx
        self._draw_selection_only()
        week_num = int(self.selected_col_key[1:]) if self.selected_col_key.startswith("w") and self.selected_col_key[1:].isdigit() else None
        self.on_select_cell(new_idx, week_num)
        return "break"

    def _on_tab(self, delta: int) -> str:
        if not self._visible_indices:
            return "break"
        cur_wk = self._active_week
        if self.selected_col_key.startswith("w") and self.selected_col_key[1:].isdigit():
            cur_wk = int(self.selected_col_key[1:])
        new_wk = max(1, min(self._config.total_weeks, cur_wk + delta))
        self.selected_col_key = f"w{new_wk}"
        self._draw_selection_only()
        self.on_select_week(new_wk)
        return "break"
