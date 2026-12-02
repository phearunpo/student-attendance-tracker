import math
import tkinter as tk
from tkinter import messagebox, ttk
from typing import Optional

from ..models import Student
from .theme import center_dialog


class StudentDialog(tk.Toplevel):
    """Modal dialog for adding or editing a student record and score adjustment."""

    def __init__(
        self,
        parent: tk.Misc,
        title: str,
        existing_ids: set[str],
        student: Optional[Student] = None,
        default_class: str = "",
    ):
        super().__init__(parent)
        self.title(title)
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()

        self.existing_ids = existing_ids
        self.editing_student = student
        self.result: Optional[dict] = None

        frame = ttk.Frame(self, padding=16)
        frame.pack(fill=tk.BOTH, expand=True)

        self.id_var = tk.StringVar(value=student.student_id if student else "")
        self.first_var = tk.StringVar(value=student.first_name if student else "")
        self.last_var = tk.StringVar(value=student.last_name if student else "")
        self.gender_var = tk.StringVar(value=student.gender if student else "Female")
        self.class_var = tk.StringVar(value=student.your_class if student else default_class)
        self.bonus_var = tk.StringVar(value=f"{student.adjustment:g}" if student else "0")
        self.notes_var = tk.StringVar(value=student.notes if student else "")

        fields = [
            ("Student ID *:", self.id_var, False),
            ("First Name *:", self.first_var, False),
            ("Last Name:", self.last_var, False),
            ("Gender:", self.gender_var, True),
            ("Class *:", self.class_var, False),
            ("Bonus / Adjustment (+/-):", self.bonus_var, False),
            ("Notes:", self.notes_var, False),
        ]

        for row_idx, (label, var, is_gender) in enumerate(fields):
            ttk.Label(frame, text=label).grid(row=row_idx, column=0, sticky=tk.W, pady=5, padx=(0, 10))
            if is_gender:
                widget = ttk.Combobox(frame, textvariable=var, values=["Female", "Male", "Other"], width=27)
            else:
                widget = ttk.Entry(frame, textvariable=var, width=30)
            widget.grid(row=row_idx, column=1, sticky=tk.EW, pady=5)
            if row_idx == 0:
                widget.focus_set()

        btn_row = ttk.Frame(frame)
        btn_row.grid(row=len(fields), column=0, columnspan=2, sticky=tk.E, pady=(14, 0))
        ttk.Button(btn_row, text="Cancel", command=self.destroy).pack(side=tk.RIGHT, padx=(6, 0))
        ttk.Button(btn_row, text="Save", command=self._on_save).pack(side=tk.RIGHT)

        self.bind("<Return>", lambda _e: self._on_save())
        self.bind("<Escape>", lambda _e: self.destroy())
        center_dialog(self, parent, 410, 315)
        self.wait_window(self)

    def _on_save(self):
        sid = self.id_var.get().strip()
        first = self.first_var.get().strip()
        last = self.last_var.get().strip()
        gender = self.gender_var.get().strip()
        cls_name = self.class_var.get().strip() or "Default"

        if not sid or not first:
            messagebox.showwarning("Validation", "Student ID and First Name are required.", parent=self)
            return

        original_id = self.editing_student.student_id if self.editing_student else None
        if sid != original_id and sid in self.existing_ids:
            messagebox.showwarning("Validation", f"Student ID '{sid}' already exists.", parent=self)
            return

        try:
            bonus = float(self.bonus_var.get().strip() or "0")
            if not math.isfinite(bonus):
                raise ValueError
        except ValueError:
            messagebox.showwarning(
                "Validation",
                "Bonus / Adjustment must be a finite number (e.g., 0, 1.5, -0.5).",
                parent=self,
            )
            return

        self.result = {
            "student_id": sid,
            "first_name": first,
            "last_name": last,
            "gender": gender,
            "your_class": cls_name,
            "adjustment": bonus,
            "notes": self.notes_var.get().strip(),
        }
        self.destroy()
