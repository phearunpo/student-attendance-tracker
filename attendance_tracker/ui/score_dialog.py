import copy
import math
import tkinter as tk
from tkinter import colorchooser, messagebox, ttk
from typing import Optional

from ..constants import CALCULATION_MODES, MAX_WEEKS, MIN_WEEKS, get_scoring_presets
from ..models import Student
from ..scoring import ScoringConfig, StatusRule, format_number, is_valid_hex_color, safe_finite_float
from .theme import center_dialog


class ScoreSettingsDialog(tk.Toplevel):
    """Dialog for customizing status weights, score scales, weeks, and holiday multipliers."""

    def __init__(
        self,
        parent: tk.Misc,
        config: ScoringConfig,
        current_week: int = 1,
        used_statuses: Optional[set[str]] = None,
        max_marked_week: int = 0,
    ):
        super().__init__(parent)
        self.title("Customize Score & App Flexibility")
        self.resizable(True, True)
        self.minsize(640, 540)
        self.transient(parent)
        self.grab_set()

        self.working_config = config.copy()
        self.current_week = current_week
        self.used_statuses = {s.strip().lower() for s in (used_statuses or set()) if s.strip()}
        self.max_marked_week = max_marked_week
        self.status_origins: list[Optional[str]] = [rule.name for rule in self.working_config.statuses]
        self.removed_origins: dict[str, Optional[str]] = {}
        self.status_renames: dict[str, str] = {}
        self.status_removed: dict[str, Optional[str]] = {}
        self._status_editor_dirty = False
        self._loading_status_editor = False
        self.result: Optional[ScoringConfig] = None

        self._build_ui()
        self._load_values_into_ui()
        center_dialog(self, parent, 700, 580)
        self.wait_window(self)

    def _build_ui(self):
        outer = ttk.Frame(self, padding=12)
        outer.pack(fill=tk.BOTH, expand=True)

        preset_frame = ttk.LabelFrame(outer, text="Quick Presets", padding=8)
        preset_frame.pack(fill=tk.X, pady=(0, 8))

        self.preset_var = tk.StringVar(value="Standard ITE (10pt)")
        presets = list(get_scoring_presets().keys())
        self.preset_combo = ttk.Combobox(
            preset_frame, textvariable=self.preset_var, values=presets, state="readonly", width=36
        )
        self.preset_combo.pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(preset_frame, text="Apply Preset", command=self._apply_preset).pack(side=tk.LEFT)

        self.notebook = ttk.Notebook(outer)
        self.notebook.pack(fill=tk.BOTH, expand=True)

        self._build_statuses_tab()
        self._build_scale_tab()
        self._build_week_weights_tab()

        self.preview_var = tk.StringVar()
        preview_box = ttk.LabelFrame(outer, text="Live Score Preview", padding=8)
        preview_box.pack(fill=tk.X, pady=(8, 8))
        ttk.Label(preview_box, textvariable=self.preview_var, wraplength=650).pack(anchor=tk.W)

        actions = ttk.Frame(outer)
        actions.pack(fill=tk.X)
        ttk.Button(actions, text="Reset Defaults", command=self._reset_defaults).pack(side=tk.LEFT)
        ttk.Button(actions, text="Cancel", command=self.destroy).pack(side=tk.RIGHT, padx=(6, 0))
        ttk.Button(actions, text="Save & Apply", command=self._on_apply).pack(side=tk.RIGHT)

        self.bind("<Escape>", lambda _e: self.destroy())

    def _build_statuses_tab(self):
        tab = ttk.Frame(self.notebook, padding=10)
        self.notebook.add(tab, text="Status Scores & Colors")

        list_frame = ttk.Frame(tab)
        list_frame.pack(fill=tk.BOTH, expand=True)

        self.status_tree = ttk.Treeview(
            list_frame, columns=("name", "weight", "color"), show="headings", height=7, selectmode="browse"
        )
        self.status_tree.heading("name", text="Status Name")
        self.status_tree.heading("weight", text="Points / Week")
        self.status_tree.heading("color", text="Badge Color")
        self.status_tree.column("name", width=220, anchor=tk.W)
        self.status_tree.column("weight", width=130, anchor=tk.CENTER)
        self.status_tree.column("color", width=130, anchor=tk.CENTER)
        self.status_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.status_tree.bind("<<TreeviewSelect>>", self._on_status_select)

        order_btns = ttk.Frame(list_frame)
        order_btns.pack(side=tk.LEFT, fill=tk.Y, padx=(8, 0))
        ttk.Button(order_btns, text="Move Up", command=lambda: self._move_status(-1)).pack(fill=tk.X, pady=2)
        ttk.Button(order_btns, text="Move Down", command=lambda: self._move_status(1)).pack(fill=tk.X, pady=2)
        ttk.Button(order_btns, text="Remove", command=self._remove_status).pack(fill=tk.X, pady=(12, 2))

        editor = ttk.LabelFrame(tab, text="Add or Edit Status", padding=10)
        editor.pack(fill=tk.X, pady=(10, 0))

        self.status_name_var = tk.StringVar()
        self.status_weight_var = tk.StringVar(value="1.0")
        self.status_color_var = tk.StringVar(value="#2196F3")
        for var in (self.status_name_var, self.status_weight_var, self.status_color_var):
            var.trace_add("write", self._mark_status_editor_dirty)

        ttk.Label(editor, text="Name:").grid(row=0, column=0, sticky=tk.W, padx=(0, 6))
        ttk.Entry(editor, textvariable=self.status_name_var, width=20).grid(row=0, column=1, padx=(0, 12))

        ttk.Label(editor, text="Score Points:").grid(row=0, column=2, sticky=tk.W, padx=(0, 6))
        ttk.Entry(editor, textvariable=self.status_weight_var, width=10).grid(row=0, column=3, padx=(0, 12))

        ttk.Label(editor, text="Color:").grid(row=0, column=4, sticky=tk.W, padx=(0, 6))
        self.color_preview = tk.Label(editor, text="   ", bg=self.status_color_var.get(), relief=tk.SOLID, borderwidth=1)
        self.color_preview.grid(row=0, column=5, padx=(0, 6))
        ttk.Button(editor, text="Pick...", command=self._pick_color).grid(row=0, column=6)

        btn_bar = ttk.Frame(editor)
        btn_bar.grid(row=1, column=0, columnspan=7, sticky=tk.W, pady=(10, 0))
        ttk.Button(btn_bar, text="Update Selected", command=self._update_selected_status).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(btn_bar, text="Add as New Status", command=self._add_new_status).pack(side=tk.LEFT)

        ttk.Label(
            tab,
            text="Tip: Button order matches table order and numeric shortcuts (1, 2, 3...). Two statuses can share the same points!",
        ).pack(anchor=tk.W, pady=(8, 0))

    def _build_scale_tab(self):
        tab = ttk.Frame(self.notebook, padding=12)
        self.notebook.add(tab, text="Scale, Weeks & Rules")

        self.weeks_var = tk.StringVar()
        self.scale_var = tk.StringVar()
        self.custom_max_enabled_var = tk.BooleanVar()
        self.custom_max_var = tk.StringVar()
        self.calc_mode_var = tk.StringVar()
        self.decimals_var = tk.StringVar()
        self.cap_var = tk.BooleanVar()
        self.export_format_var = tk.StringVar()
        self.absence_warn_enabled_var = tk.BooleanVar()
        self.absence_warn_var = tk.StringVar(value="3")
        self.min_pct_enabled_var = tk.BooleanVar()
        self.min_pct_var = tk.StringVar(value="80")

        row = 0
        ttk.Label(tab, text="Total Weeks / Sessions (1 - 52):").grid(row=row, column=0, sticky=tk.W, pady=6)
        weeks_spin = ttk.Spinbox(tab, from_=MIN_WEEKS, to=MAX_WEEKS, textvariable=self.weeks_var, width=10)
        weeks_spin.grid(row=row, column=1, sticky=tk.W, pady=6)
        row += 1

        ttk.Label(tab, text="Final Score Scale (e.g. 10, 15, 20, 100):").grid(row=row, column=0, sticky=tk.W, pady=6)
        scale_combo = ttk.Combobox(tab, textvariable=self.scale_var, values=["10", "15", "20", "100"], width=12)
        scale_combo.grid(row=row, column=1, sticky=tk.W, pady=6)
        row += 1

        ttk.Label(tab, text="Max Points per Week:").grid(row=row, column=0, sticky=tk.W, pady=6)
        max_frame = ttk.Frame(tab)
        max_frame.grid(row=row, column=1, sticky=tk.W, pady=6)
        ttk.Checkbutton(
            max_frame,
            text="Custom value:",
            variable=self.custom_max_enabled_var,
            command=self._toggle_custom_max_entry,
        ).pack(side=tk.LEFT)
        self.custom_max_entry = ttk.Entry(max_frame, textvariable=self.custom_max_var, width=10)
        self.custom_max_entry.pack(side=tk.LEFT, padx=(6, 0))
        row += 1

        ttk.Label(tab, text="Calculation Mode:").grid(row=row, column=0, sticky=tk.NW, pady=6)
        mode_frame = ttk.Frame(tab)
        mode_frame.grid(row=row, column=1, sticky=tk.W, pady=6)
        for key, label in CALCULATION_MODES.items():
            ttk.Radiobutton(
                mode_frame,
                text=label,
                value=key,
                variable=self.calc_mode_var,
                command=self._refresh_preview,
            ).pack(anchor=tk.W)
        row += 1

        ttk.Label(tab, text="Decimal Places:").grid(row=row, column=0, sticky=tk.W, pady=6)
        ttk.Combobox(tab, textvariable=self.decimals_var, values=["0", "1", "2", "3"], state="readonly", width=8).grid(
            row=row, column=1, sticky=tk.W, pady=6
        )
        row += 1

        ttk.Checkbutton(
            tab,
            text="Cap final score between 0 and max scale (even with bonuses)",
            variable=self.cap_var,
            command=self._refresh_preview,
        ).grid(row=row, column=0, columnspan=2, sticky=tk.W, pady=6)
        row += 1

        ttk.Label(tab, text="Save Week Cells in CSV As:").grid(row=row, column=0, sticky=tk.W, pady=6)
        fmt_frame = ttk.Frame(tab)
        fmt_frame.grid(row=row, column=1, sticky=tk.W, pady=6)
        ttk.Radiobutton(
            fmt_frame,
            text="Status Names (recommended — recalculates if weights change)",
            value="status",
            variable=self.export_format_var,
        ).pack(anchor=tk.W)
        ttk.Radiobutton(
            fmt_frame,
            text="Numeric Points",
            value="score",
            variable=self.export_format_var,
        ).pack(anchor=tk.W)
        row += 1

        ttk.Label(tab, text="At-Risk Warnings:").grid(row=row, column=0, sticky=tk.NW, pady=6)
        warn_frame = ttk.Frame(tab)
        warn_frame.grid(row=row, column=1, sticky=tk.W, pady=6)

        abs_row = ttk.Frame(warn_frame)
        abs_row.pack(anchor=tk.W, pady=2)
        ttk.Checkbutton(
            abs_row,
            text="Flag when Absences >=",
            variable=self.absence_warn_enabled_var,
            command=self._toggle_warning_entries,
        ).pack(side=tk.LEFT)
        self.absence_warn_entry = ttk.Entry(abs_row, textvariable=self.absence_warn_var, width=6)
        self.absence_warn_entry.pack(side=tk.LEFT, padx=(6, 0))

        pct_row = ttk.Frame(warn_frame)
        pct_row.pack(anchor=tk.W, pady=2)
        ttk.Checkbutton(
            pct_row,
            text="Flag when Attendance % <",
            variable=self.min_pct_enabled_var,
            command=self._toggle_warning_entries,
        ).pack(side=tk.LEFT)
        self.min_pct_entry = ttk.Entry(pct_row, textvariable=self.min_pct_var, width=6)
        self.min_pct_entry.pack(side=tk.LEFT, padx=(6, 0))

        for var in (self.weeks_var, self.scale_var, self.custom_max_var, self.decimals_var):
            var.trace_add("write", lambda *_args: self._refresh_preview())

    def _build_week_weights_tab(self):
        tab = ttk.Frame(self.notebook, padding=10)
        self.notebook.add(tab, text="Week Weights / Holidays")

        ttk.Label(
            tab,
            text="Customize individual weeks (e.g., 0 = Holiday/Excluded, 1 = Normal, 2 = Double Session):",
        ).pack(anchor=tk.W, pady=(0, 8))

        body = ttk.Frame(tab)
        body.pack(fill=tk.BOTH, expand=True)

        self.week_tree = ttk.Treeview(
            body, columns=("week", "weight", "label"), show="headings", height=10, selectmode="extended"
        )
        self.week_tree.heading("week", text="Week")
        self.week_tree.heading("weight", text="Weight Multiplier")
        self.week_tree.heading("label", text="Type")
        self.week_tree.column("week", width=110, anchor=tk.CENTER)
        self.week_tree.column("weight", width=140, anchor=tk.CENTER)
        self.week_tree.column("label", width=220, anchor=tk.W)

        sb = ttk.Scrollbar(body, orient=tk.VERTICAL, command=self.week_tree.yview)
        self.week_tree.configure(yscroll=sb.set)
        self.week_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        sb.pack(side=tk.LEFT, fill=tk.Y)

        controls = ttk.Frame(tab, padding=(0, 10, 0, 0))
        controls.pack(fill=tk.X)

        ttk.Button(controls, text="Normal (1.0x)", command=lambda: self._set_selected_week_weights(1.0)).pack(
            side=tk.LEFT, padx=(0, 6)
        )
        ttk.Button(controls, text="Holiday / Skip (0.0x)", command=lambda: self._set_selected_week_weights(0.0)).pack(
            side=tk.LEFT, padx=(0, 6)
        )
        ttk.Button(controls, text="Double (2.0x)", command=lambda: self._set_selected_week_weights(2.0)).pack(
            side=tk.LEFT, padx=(0, 12)
        )

        self.custom_wk_weight_var = tk.StringVar(value="1.5")
        ttk.Entry(controls, textvariable=self.custom_wk_weight_var, width=7).pack(side=tk.LEFT, padx=(0, 4))
        ttk.Button(controls, text="Set Custom", command=self._set_custom_week_weight).pack(side=tk.LEFT, padx=(0, 12))
        ttk.Button(controls, text="Reset All 1.0x", command=self._reset_week_weights).pack(side=tk.RIGHT)

    def _load_values_into_ui(self):
        cfg = self.working_config
        self.weeks_var.set(str(cfg.total_weeks))
        self.scale_var.set(f"{cfg.target_scale:g}")
        has_custom_max = cfg.custom_max_per_week is not None
        self.custom_max_enabled_var.set(has_custom_max)
        self.custom_max_var.set(f"{cfg.custom_max_per_week:g}" if has_custom_max else f"{cfg.max_points_per_week:g}")
        self._toggle_custom_max_entry()
        self.calc_mode_var.set(cfg.calculation_mode)
        self.decimals_var.set(str(cfg.decimal_places))
        self.cap_var.set(cfg.cap_at_scale)
        self.export_format_var.set(cfg.export_week_format)
        self.absence_warn_enabled_var.set(cfg.absence_warning_limit is not None)
        self.absence_warn_var.set(str(cfg.absence_warning_limit) if cfg.absence_warning_limit is not None else "3")
        self.min_pct_enabled_var.set(cfg.min_passing_percent is not None)
        self.min_pct_var.set(f"{cfg.min_passing_percent:g}" if cfg.min_passing_percent is not None else "80")
        self._toggle_warning_entries()
        self._refresh_status_tree()
        self._refresh_week_tree()
        self._refresh_preview()

    def _toggle_custom_max_entry(self):
        state = tk.NORMAL if self.custom_max_enabled_var.get() else tk.DISABLED
        self.custom_max_entry.configure(state=state)
        self._refresh_preview()

    def _toggle_warning_entries(self):
        self.absence_warn_entry.configure(state=tk.NORMAL if self.absence_warn_enabled_var.get() else tk.DISABLED)
        self.min_pct_entry.configure(state=tk.NORMAL if self.min_pct_enabled_var.get() else tk.DISABLED)

    def _mark_status_editor_dirty(self, *_args):
        if not self._loading_status_editor:
            self._status_editor_dirty = True

    def _refresh_status_tree(self):
        for item in self.status_tree.get_children():
            self.status_tree.delete(item)
        for idx, rule in enumerate(self.working_config.statuses):
            self.status_tree.insert("", tk.END, iid=str(idx), values=(rule.name, f"{rule.weight:g}", rule.color))

    def _refresh_week_tree(self):
        for item in self.week_tree.get_children():
            self.week_tree.delete(item)
        try:
            total_wks = max(MIN_WEEKS, min(MAX_WEEKS, int(self.weeks_var.get())))
        except ValueError:
            total_wks = self.working_config.total_weeks
        for wk in range(1, total_wks + 1):
            wt = self.working_config.week_weight(wk)
            if math.isclose(wt, 0.0, abs_tol=1e-9):
                kind = "Holiday / Excluded"
            elif math.isclose(wt, 1.0, abs_tol=1e-9):
                kind = "Normal"
            else:
                kind = "Weighted Session"
            self.week_tree.insert("", tk.END, iid=str(wk), values=(f"Week {wk}", f"{wt:g}x", kind))

    def _on_status_select(self, _event=None):
        sel = self.status_tree.selection()
        if not sel:
            return
        idx = int(sel[0])
        rule = self.working_config.statuses[idx]
        self._loading_status_editor = True
        try:
            self.status_name_var.set(rule.name)
            self.status_weight_var.set(f"{rule.weight:g}")
            self.status_color_var.set(rule.color)
            self.color_preview.configure(bg=rule.color)
            self._status_editor_dirty = False
        finally:
            self._loading_status_editor = False

    def _pick_color(self):
        chosen = colorchooser.askcolor(color=self.status_color_var.get(), parent=self)
        if chosen and chosen[1]:
            hex_color = chosen[1].upper()
            self.status_color_var.set(hex_color)
            self.color_preview.configure(bg=hex_color)

    def _read_status_inputs(self, exclude_idx: Optional[int] = None) -> Optional[StatusRule]:
        name = self.status_name_var.get().strip()
        if not name:
            messagebox.showwarning("Invalid Status", "Status name cannot be empty.", parent=self)
            return None
        if name.lower() == "unmarked":
            messagebox.showwarning("Reserved Name", "'Unmarked' is reserved for blank cells.", parent=self)
            return None
        for idx, rule in enumerate(self.working_config.statuses):
            if idx != exclude_idx and rule.name.lower() == name.lower():
                messagebox.showwarning("Duplicate Status", f"Status '{name}' already exists.", parent=self)
                return None
        weight = safe_finite_float(self.status_weight_var.get().strip())
        if weight is None:
            messagebox.showwarning("Invalid Weight", "Score points must be a finite number.", parent=self)
            return None
        color = self.status_color_var.get().strip()
        if not is_valid_hex_color(color):
            color = "#607D8B"
        return StatusRule(name=name, weight=weight, color=color)

    def _update_selected_status(self) -> bool:
        sel = self.status_tree.selection()
        if not sel:
            messagebox.showinfo("Select Status", "Select a status row first to update it.", parent=self)
            return False
        idx = int(sel[0])
        rule = self._read_status_inputs(exclude_idx=idx)
        if rule is None:
            return False
        self.working_config.statuses[idx] = rule
        self._status_editor_dirty = False
        self._refresh_status_tree()
        self.status_tree.selection_set(str(idx))
        self._refresh_preview()
        return True

    def _add_new_status(self):
        rule = self._read_status_inputs()
        if rule is None:
            return
        self.working_config.statuses.append(rule)
        self.status_origins.append(None)
        self._status_editor_dirty = False
        self._refresh_status_tree()
        last_id = str(len(self.working_config.statuses) - 1)
        self.status_tree.selection_set(last_id)
        self._refresh_preview()

    def _remove_status(self):
        sel = self.status_tree.selection()
        if not sel:
            return
        if len(self.working_config.statuses) <= 2:
            messagebox.showwarning("Cannot Remove", "At least 2 attendance statuses are required.", parent=self)
            return
        idx = int(sel[0])
        origin = self.status_origins[idx]
        if origin and origin.lower() in self.used_statuses:
            clear_records = messagebox.askyesno(
                "Status In Use",
                f"'{origin}' is currently used by existing student records.\n"
                "Removing it will clear those cells back to Unmarked.\n\nRemove anyway?",
                parent=self,
            )
            if not clear_records:
                return
            self.removed_origins[origin] = None
        elif origin:
            self.removed_origins[origin] = None

        del self.working_config.statuses[idx]
        del self.status_origins[idx]
        self._refresh_status_tree()
        self._refresh_preview()

    def _move_status(self, offset: int):
        sel = self.status_tree.selection()
        if not sel:
            return
        idx = int(sel[0])
        new_idx = idx + offset
        if not (0 <= new_idx < len(self.working_config.statuses)):
            return
        statuses = self.working_config.statuses
        statuses[idx], statuses[new_idx] = statuses[new_idx], statuses[idx]
        self.status_origins[idx], self.status_origins[new_idx] = (
            self.status_origins[new_idx],
            self.status_origins[idx],
        )
        self._refresh_status_tree()
        self.status_tree.selection_set(str(new_idx))

    def _set_selected_week_weights(self, weight: float):
        sel = self.week_tree.selection()
        if not sel:
            messagebox.showinfo("Select Weeks", "Select one or more weeks first.", parent=self)
            return
        for item in sel:
            wk = int(item)
            if math.isclose(weight, 1.0, abs_tol=1e-9):
                self.working_config.week_weights.pop(wk, None)
            else:
                self.working_config.week_weights[wk] = weight
        self._refresh_week_tree()
        self._refresh_preview()

    def _set_custom_week_weight(self):
        weight = safe_finite_float(self.custom_wk_weight_var.get().strip())
        if weight is None or weight < 0:
            messagebox.showwarning("Invalid Weight", "Week weight must be 0 or a finite positive number.", parent=self)
            return
        self._set_selected_week_weights(weight)

    def _reset_week_weights(self):
        self.working_config.week_weights.clear()
        self._refresh_week_tree()
        self._refresh_preview()

    def _apply_preset(self):
        preset_data = get_scoring_presets().get(self.preset_var.get())
        if not preset_data:
            return
        old_origins = dict(zip([r.name.lower() for r in self.working_config.statuses], self.status_origins))
        merged = self.working_config.to_dict()
        merged.update(preset_data)
        self.working_config = ScoringConfig.from_dict(merged)
        self.status_origins = [old_origins.get(r.name.lower()) for r in self.working_config.statuses]
        self._load_values_into_ui()

    def _reset_defaults(self):
        self.working_config = ScoringConfig.default()
        self.status_origins = [None] * len(self.working_config.statuses)
        self._load_values_into_ui()

    def _build_candidate_config(self, strict: bool = False) -> Optional[ScoringConfig]:
        try:
            weeks = int(self.weeks_var.get().strip())
            if not (MIN_WEEKS <= weeks <= MAX_WEEKS):
                raise ValueError
        except ValueError:
            if strict:
                messagebox.showwarning("Invalid Weeks", f"Total weeks must be between {MIN_WEEKS} and {MAX_WEEKS}.", parent=self)
            return None

        scale = safe_finite_float(self.scale_var.get().strip())
        if scale is None or scale <= 0:
            if strict:
                messagebox.showwarning("Invalid Scale", "Target score scale must be a finite number greater than 0.", parent=self)
            return None

        custom_max = None
        if self.custom_max_enabled_var.get():
            custom_max = safe_finite_float(self.custom_max_var.get().strip())
            if custom_max is None or custom_max <= 0:
                if strict:
                    messagebox.showwarning("Invalid Max Points", "Custom max points per week must be a finite number greater than 0.", parent=self)
                return None

        try:
            decimals = int(self.decimals_var.get().strip())
        except ValueError:
            decimals = 2

        absence_limit = None
        if self.absence_warn_enabled_var.get():
            try:
                absence_limit = int(self.absence_warn_var.get().strip())
                if absence_limit < 1:
                    raise ValueError
            except ValueError:
                if strict:
                    messagebox.showwarning("Invalid Absence Limit", "Absence warning limit must be at least 1.", parent=self)
                return None

        min_pct = None
        if self.min_pct_enabled_var.get():
            min_pct = safe_finite_float(self.min_pct_var.get().strip())
            if min_pct is None or not (0 < min_pct <= 100):
                if strict:
                    messagebox.showwarning("Invalid Percentage", "Minimum attendance % must be between 0 and 100.", parent=self)
                return None

        return ScoringConfig(
            statuses=copy.deepcopy(self.working_config.statuses),
            total_weeks=weeks,
            target_scale=scale,
            custom_max_per_week=custom_max,
            calculation_mode=self.calc_mode_var.get(),
            decimal_places=decimals,
            cap_at_scale=self.cap_var.get(),
            week_weights=dict(self.working_config.week_weights),
            export_week_format=self.export_format_var.get(),
            absence_warning_limit=absence_limit,
            min_passing_percent=min_pct,
        )

    def _refresh_preview(self):
        candidate = self._build_candidate_config(strict=False)
        if candidate is None:
            self.preview_var.set("Enter valid numbers to preview score calculation.")
            return
        if len(self.week_tree.get_children()) != candidate.total_weeks:
            self._refresh_week_tree()

        sample_rule = max(candidate.statuses, key=lambda r: r.weight)
        second_rule = candidate.statuses[1] if len(candidate.statuses) > 1 else sample_rule
        sample = Student("demo", "Demo", "Student", "Female", "Class", {}, config=candidate)
        sample_weeks = min(
            candidate.total_weeks,
            max(2, self.current_week if candidate.calculation_mode == "up_to_week" else candidate.total_weeks),
        )
        for wk in range(1, sample_weeks + 1):
            sample.set_status(second_rule.name if wk == sample_weeks else sample_rule.name, week_num=wk)
        sample.set_active_week(min(self.current_week, candidate.total_weeks))

        dec = candidate.decimal_places
        modified_weeks = [wk for wk in candidate.week_weights if 1 <= wk <= candidate.total_weeks]
        wk_note = f" | Custom week weights: {len(modified_weeks)}" if modified_weeks else ""
        self.preview_var.set(
            f"Mode: {CALCULATION_MODES[candidate.calculation_mode]} | "
            f"Max/Week: {candidate.max_points_per_week:g}{wk_note} | "
            f"Example ({sample_weeks - 1} {sample_rule.name} + 1 {second_rule.name}): "
            f"{format_number(sample.total_score, dec)} / {sample.max_possible_score:g} "
            f"-> {format_number(sample.scaled_score, dec)} / {candidate.target_scale:g}"
        )

    def _on_apply(self):
        if self._status_editor_dirty and self.status_tree.selection():
            if not self._update_selected_status():
                return
        candidate = self._build_candidate_config(strict=True)
        if candidate is None:
            return
        if self.max_marked_week > candidate.total_weeks:
            proceed = messagebox.askyesno(
                "Recorded Weeks Excluded",
                f"Attendance data exists up to Week {self.max_marked_week}.\n"
                f"Lowering Total Weeks to {candidate.total_weeks} will exclude Weeks "
                f"{candidate.total_weeks + 1}–{self.max_marked_week} from scores and omit them when saving.\n\n"
                "Continue?",
                parent=self,
            )
            if not proceed:
                return

        renames: dict[str, str] = {}
        active_names_lower = {rule.name.lower() for rule in candidate.statuses}
        for origin, rule in zip(self.status_origins, candidate.statuses):
            if origin and origin != rule.name:
                renames[origin] = rule.name
        removed = {
            origin: repl
            for origin, repl in self.removed_origins.items()
            if origin.lower() not in active_names_lower and origin not in renames
        }
        self.status_renames = renames
        self.status_removed = removed
        self.result = candidate
        self.destroy()
