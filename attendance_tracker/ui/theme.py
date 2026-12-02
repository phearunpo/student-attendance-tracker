import tkinter as tk
from tkinter import ttk


def center_dialog(dialog: tk.Toplevel, parent: tk.Misc, width: int, height: int):
    """Center a dialog window over its parent widget."""
    dialog.update_idletasks()
    px = parent.winfo_rootx() + max(0, (parent.winfo_width() - width) // 2)
    py = parent.winfo_rooty() + max(0, (parent.winfo_height() - height) // 2)
    dialog.geometry(f"{width}x{height}+{px}+{py}")


def darken_hex(hex_color: str, factor: float = 0.82) -> str:
    """Darken a #RRGGBB color slightly for button active/hover states."""
    cleaned = str(hex_color or "").strip().lstrip("#")
    if len(cleaned) != 6:
        return "#455A64"
    try:
        r = max(0, min(255, int(int(cleaned[0:2], 16) * factor)))
        g = max(0, min(255, int(int(cleaned[2:4], 16) * factor)))
        b = max(0, min(255, int(int(cleaned[4:6], 16) * factor)))
    except ValueError:
        return "#455A64"
    return f"#{r:02X}{g:02X}{b:02X}"


def make_action_button(
    parent: tk.Misc,
    text: str,
    bg: str,
    command,
    padx: int = 12,
    pady: int = 5,
) -> tk.Button:
    """Create a crisp, consistently styled colored action button."""
    active_bg = darken_hex(bg, 0.85)
    return tk.Button(
        parent,
        text=text,
        bg=bg,
        fg="white",
        activebackground=active_bg,
        activeforeground="white",
        relief=tk.FLAT,
        bd=0,
        highlightthickness=0,
        cursor="hand2",
        font=("Segoe UI", 10, "bold"),
        padx=padx,
        pady=pady,
        command=command,
    )


def apply_app_styles(root: tk.Misc):
    """Apply consistent ttk styling and readable table row height."""
    style = ttk.Style(root)
    if "clam" in style.theme_names():
        style.theme_use("clam")
    style.configure("Treeview", rowheight=26, font=("Segoe UI", 10))
    style.configure("Treeview.Heading", font=("Segoe UI", 10, "bold"))
