import tkinter as tk
from tkinter import ttk


def center_dialog(dialog: tk.Toplevel, parent: tk.Misc, width: int, height: int):
    """Center a dialog window over its parent widget."""
    dialog.update_idletasks()
    px = parent.winfo_rootx() + max(0, (parent.winfo_width() - width) // 2)
    py = parent.winfo_rooty() + max(0, (parent.winfo_height() - height) // 2)
    dialog.geometry(f"{width}x{height}+{px}+{py}")


def apply_app_styles(root: tk.Misc):
    """Apply consistent ttk styling and readable table row height."""
    style = ttk.Style(root)
    if "clam" in style.theme_names():
        style.theme_use("clam")
    style.configure("Treeview", rowheight=26, font=("Segoe UI", 10))
    style.configure("Treeview.Heading", font=("Segoe UI", 10, "bold"))
