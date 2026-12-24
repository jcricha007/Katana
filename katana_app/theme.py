"""Application appearance preferences, independent of project and CAD state."""
import json
import os
from pathlib import Path
import tkinter as tk
from tkinter import ttk

PALETTES = {
    "dark": {
        "background": "#171b21", "panel": "#20262e", "raised": "#2a323d",
        "wire": "#ffffff", "grid": "#222d37", "canvas": "#10161d", "field": "#151c24", "foreground": "#e9edf1",
        "muted": "#aeb4bf", "accent": "#f36b7e", "line": "#526976",
        "warning": "#f4bc73", "active": "#3c4d5c", "disabled": "#252b33",
        "disabled_text": "#91a0af", "selection": "#8c2337", "selected_text": "#ffffff",
        "profile": "#302029", "solid": "#536a76", "solid_outline": "#344651",
        "solid_edge": "#93b5bd", "chart_secondary": "#eab777",
    },
    "light": {
        "background": "#e3e9ed", "panel": "#f3f6f8", "raised": "#dce5eb",
        "wire": "#000000", "grid": "#e9edf1", "canvas": "#ffffff", "field": "#ffffff", "foreground": "#192d3a",
        "muted": "#4f6573", "accent": "#b41632", "line": "#7a909f",
        "warning": "#964100", "active": "#c5d7e2", "disabled": "#e6ebef",
        "disabled_text": "#667985", "selection": "#a5142d", "selected_text": "#ffffff",
        "profile": "#fae8ec", "solid": "#b4c8d2", "solid_outline": "#617d8b",
        "solid_edge": "#335a69", "chart_secondary": "#905400",
    },
}


def preferences_path():
    base = os.environ.get("LOCALAPPDATA") if os.name == "nt" else os.environ.get("XDG_CONFIG_HOME")
    return (Path(base) if base else Path.home()/".config")/"Katana"/"appearance.json"


def load_theme(path=None):
    try:
        with Path(path or preferences_path()).open("rb") as stream:
            raw = stream.read(4097)
        if len(raw) > 4096:
            return "dark"
        record = json.loads(raw)
        mode = record.get("theme") if isinstance(record, dict) else None
        return mode if isinstance(mode, str) and mode in PALETTES else "dark"
    except (OSError, ValueError, UnicodeError):
        return "dark"


def save_theme(mode, path=None):
    if mode not in PALETTES:
        raise ValueError("Choose light or dark mode.")
    from .session import atomic_write
    target = Path(path or preferences_path())
    target.parent.mkdir(parents=True, exist_ok=True)
    atomic_write(target, (json.dumps({"theme": mode}) + "\n").encode("utf-8"))


def palette_for(widget):
    return PALETTES[getattr(widget._root(), "katana_theme", "dark")]


def configure_style(root, mode="dark"):
    if mode not in PALETTES:
        raise ValueError("Choose light or dark mode.")
    root.katana_theme = mode
    p = PALETTES[mode]
    style = ttk.Style(root)
    if style.theme_use() != "clam" and "clam" in style.theme_names():
        style.theme_use("clam")
    root.configure(background=p["background"])
    style.configure(".", font=("Segoe UI", 10), background=p["panel"], foreground=p["foreground"],
                    bordercolor=p["raised"], lightcolor=p["raised"], darkcolor=p["line"],
                    troughcolor=p["background"], selectbackground=p["selection"], selectforeground=p["selected_text"])
    style.map(".", foreground=[("disabled", p["disabled_text"])])
    style.configure("TFrame", background=p["panel"])
    style.configure("TLabel", background=p["panel"], foreground=p["foreground"])
    style.configure("Muted.TLabel", foreground=p["muted"])
    style.configure("Warning.TLabel", foreground=p["warning"])
    style.configure("Title.TLabel", font=("Segoe UI", 18, "bold"))
    style.configure("Section.TLabel", font=("Segoe UI", 11, "bold"))
    style.configure("TButton", padding=(8, 5), width=-4, background=p["raised"])
    style.map("TButton", background=[("disabled", p["disabled"]), ("active", p["active"])])
    for name in ("TEntry", "TCombobox"):
        style.configure(name, fieldbackground=p["field"], foreground=p["foreground"],
                        insertcolor=p["foreground"], arrowcolor=p["foreground"], padding=5)
        style.map(name, fieldbackground=[("disabled", p["disabled"]), ("readonly", p["field"])],
                  foreground=[("disabled", p["disabled_text"]), ("readonly", p["foreground"])],
                  selectbackground=[("!disabled", p["selection"])], selectforeground=[("!disabled", p["selected_text"])])
    for name in ("TCheckbutton", "TRadiobutton"):
        style.configure(name, background=p["panel"], foreground=p["foreground"])
        style.map(name, background=[("active", p["active"])],
                  indicatorbackground=[("selected", p["accent"]), ("!selected", p["field"])])
    style.configure("Treeview", background=p["field"], fieldbackground=p["field"], foreground=p["foreground"], rowheight=25, borderwidth=0)
    style.configure("Treeview.Heading", background=p["raised"], foreground=p["foreground"], padding=5)
    style.map("Treeview.Heading", background=[("active", p["active"])])
    style.map("Treeview", background=[("selected", p["selection"])], foreground=[("selected", p["selected_text"])])
    style.configure("TLabelframe", background=p["panel"])
    style.configure("TLabelframe.Label", background=p["panel"], foreground=p["foreground"])
    style.configure("TNotebook", background=p["panel"], borderwidth=0)
    style.configure("TNotebook.Tab", background=p["raised"], foreground=p["muted"], padding=(10, 7))
    style.configure("Inspector.TNotebook.Tab", padding=(5, 7))
    style.map("TNotebook.Tab", background=[("selected", p["selection"]), ("active", p["active"])],
              foreground=[("selected", p["selected_text"]), ("active", p["foreground"])])
    style.configure("TProgressbar", background=p["accent"])
    # Native combobox popup listboxes are not ttk widgets.
    for option, value in (("background", p["field"]), ("foreground", p["foreground"]),
                          ("selectBackground", p["selection"]), ("selectForeground", p["selected_text"])):
        root.option_add("*TCombobox*Listbox." + option, value)
    return style


def apply_theme(root, mode):
    configure_style(root, mode)
    p = PALETTES[mode]
    def visit(widget):
        if isinstance(widget, tk.Toplevel):
            widget.configure(background=p["panel"])
        elif isinstance(widget, tk.Canvas):
            widget.configure(background=p[getattr(widget, "theme_role", "canvas")])
        elif isinstance(widget, (tk.Text, tk.Listbox)):
            widget.configure(background=p["field"], foreground=p["foreground"],
                             selectbackground=p["selection"], selectforeground=p["selected_text"])
            if isinstance(widget, tk.Text):
                widget.configure(insertbackground=p["foreground"])
        elif isinstance(widget, tk.Menu):
            widget.configure(background=p["panel"], foreground=p["foreground"],
                             activebackground=p["selection"], activeforeground=p["selected_text"],
                             disabledforeground=p["disabled_text"], selectcolor=p["accent"])
        for child in widget.winfo_children():
            visit(child)
        if isinstance(widget, (tk.Canvas, tk.Toplevel)) and callable(getattr(widget, "draw", None)):
            widget.draw()
    visit(root)

