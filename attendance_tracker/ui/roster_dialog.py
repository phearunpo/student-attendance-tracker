import csv
import io
import tkinter as tk
from tkinter import messagebox, ttk
from typing import Optional

from .theme import center_dialog


def _split_full_name(full_name: str) -> tuple[str, str]:
    parts = [p for p in str(full_name).strip().split() if p]
    if not parts:
        return "", ""
    if len(parts) == 1:
        return parts[0], ""
    return " ".join(parts[:-1]), parts[-1]


def _next_generated_id(used_ids: set[str], start: int = 1001) -> str:
    candidate = start
    while str(candidate) in used_ids:
        candidate += 1
    return str(candidate)


def parse_pasted_roster_lines(
    text: str,
    existing_ids: Optional[set[str]] = None,
    default_class: str = "Class A",
    default_gender: str = "",
) -> tuple[list[dict], list[str]]:
    """Parse pasted tab/comma/plain-name lines into student attribute dicts."""
    used_ids = set(existing_ids or set())
    parsed: list[dict] = []
    warnings: list[str] = []

    raw_lines = [line.strip() for line in str(text or "").splitlines() if line.strip()]
    for line_no, line in enumerate(raw_lines, start=1):
        delimiter = "\t" if "\t" in line else ("," if "," in line else None)
        if delimiter:
            cells = [c.strip() for c in next(csv.reader(io.StringIO(line), delimiter=delimiter))]
            cells = [c for c in cells if c != "" or len(cells) >= 2]
        else:
            cells = [line]

        if not cells:
            continue

        joined_low = " ".join(c.lower() for c in cells)
        if line_no == 1 and ("student id" in joined_low or "first name" in joined_low):
            continue

        if len(cells) == 1:
            first, last = _split_full_name(cells[0])
            sid = _next_generated_id(used_ids)
            gender = default_gender
            cls_name = default_class
        elif len(cells) == 2:
            sid = cells[0].strip() or _next_generated_id(used_ids)
            first, last = _split_full_name(cells[1])
            gender = default_gender
            cls_name = default_class
        elif len(cells) == 3:
            sid, first, last = cells[0].strip(), cells[1].strip(), cells[2].strip()
            gender = default_gender
            cls_name = default_class
        elif len(cells) == 4:
            sid, first, last, gender = cells[0].strip(), cells[1].strip(), cells[2].strip(), cells[3].strip()
            cls_name = default_class
        else:
            sid = cells[0].strip()
            first = cells[1].strip()
            last = cells[2].strip()
            gender = cells[3].strip()
            cls_name = cells[4].strip() or default_class

        if not sid:
            sid = _next_generated_id(used_ids)
        if not first:
            warnings.append(f"Line {line_no}: missing student name.")
            continue
        if sid in used_ids:
            warnings.append(f"Line {line_no}: duplicate Student ID '{sid}' skipped.")
            continue

        used_ids.add(sid)
        parsed.append({
            "student_id": sid,
            "first_name": first,
            "last_name": last,
            "gender": gender or default_gender,
            "your_class": cls_name or default_class,
        })

    return parsed, warnings


class PasteRosterDialog(tk.Toplevel):
    """Modal dialog for creating a new roster or quick-pasting student lines."""

    def __init__(
        self,
        parent: tk.Misc,
        mode: str = "append",
        existing_ids: Optional[set[str]] = None,
        default_class: str = "Class A",
    ):
        super().__init__(parent)
        self.mode = mode
        self.existing_ids = set() if mode == "new" else set(existing_ids or set())
        self.result: Optional[list[dict]] = None

        self.title("New Blank Roster / Quick Import" if mode == "new" else "Quick Paste / Import Students")
        self.resizable(True, True)
        self.minsize(540, 420)
        self.transient(parent)
        self.grab_set()

        outer = ttk.Frame(self, padding=14)
        outer.pack(fill=tk.BOTH, expand=True)

        ttk.Label(
            outer,
            text=(
                "Paste student lines from Excel, CSV, or text (optional).\n"
                "Supported formats per line: 'Full Name' | 'ID, Full Name' | 'ID, First, Last, Gender, Class'"
            ),
            foreground="#455A64",
        ).pack(anchor=tk.W, pady=(0, 8))

        defaults_row = ttk.Frame(outer)
        defaults_row.pack(fill=tk.X, pady=(0, 8))
        ttk.Label(defaults_row, text="Default Class:").pack(side=tk.LEFT, padx=(0, 6))
        self.class_var = tk.StringVar(value=default_class or "Class A")
        ttk.Entry(defaults_row, textvariable=self.class_var, width=18).pack(side=tk.LEFT, padx=(0, 14))

        ttk.Label(defaults_row, text="Default Gender:").pack(side=tk.LEFT, padx=(0, 6))
        self.gender_var = tk.StringVar(value="")
        ttk.Combobox(defaults_row, textvariable=self.gender_var, values=["", "Female", "Male", "Other"], width=12).pack(
            side=tk.LEFT
        )

        text_frame = ttk.Frame(outer)
        text_frame.pack(fill=tk.BOTH, expand=True)
        self.text_box = tk.Text(text_frame, height=12, font=("Consolas", 10), wrap=tk.NONE)
        sb = ttk.Scrollbar(text_frame, orient=tk.VERTICAL, command=self.text_box.yview)
        self.text_box.configure(yscrollcommand=sb.set)
        self.text_box.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        self.text_box.bind("<KeyRelease>", lambda _e: self._update_preview())

        self.preview_var = tk.StringVar(value="Ready to import: 0 student(s)")
        ttk.Label(outer, textvariable=self.preview_var, foreground="#2E7D32").pack(anchor=tk.W, pady=(6, 8))

        btn_row = ttk.Frame(outer)
        btn_row.pack(fill=tk.X)
        ttk.Button(btn_row, text="Cancel", command=self.destroy).pack(side=tk.RIGHT, padx=(6, 0))
        confirm_label = "Create Roster" if mode == "new" else "Import Students"
        ttk.Button(btn_row, text=confirm_label, command=self._on_confirm).pack(side=tk.RIGHT)

        self.bind("<Escape>", lambda _e: self.destroy())
        center_dialog(self, parent, 600, 470)
        self.text_box.focus_set()
        self.wait_window(self)

    def _parse_current(self) -> tuple[list[dict], list[str]]:
        return parse_pasted_roster_lines(
            self.text_box.get("1.0", tk.END),
            existing_ids=self.existing_ids,
            default_class=self.class_var.get().strip() or "Class A",
            default_gender=self.gender_var.get().strip(),
        )

    def _update_preview(self):
        parsed, warnings = self._parse_current()
        warn_note = f"  ({len(warnings)} skipped)" if warnings else ""
        self.preview_var.set(f"Ready to import: {len(parsed)} student(s){warn_note}")

    def _on_confirm(self):
        parsed, warnings = self._parse_current()
        if self.mode != "new" and not parsed:
            detail = "\n".join(warnings[:5]) if warnings else "Paste at least one student line first."
            messagebox.showwarning("Nothing to Import", detail, parent=self)
            return
        if warnings:
            proceed = messagebox.askyesno(
                "Some Lines Skipped",
                f"{len(warnings)} line(s) had warnings (first: {warnings[0]}).\nImport the {len(parsed)} valid student(s)?",
                parent=self,
            )
            if not proceed:
                return
        self.result = parsed
        self.destroy()
