from .theme import palette_for
from dataclasses import replace
import tkinter as tk
from tkinter import ttk, filedialog
from .reference import import_reference


class ReferenceEditor(tk.Toplevel):
    def __init__(self, owner):
        super().__init__(owner)
        self.configure(background=palette_for(self)["panel"])
        self.owner = owner
        self.reference = owner.project.reference_image
        self.factor = owner.factor
        self.title("Katana | Calibrated image reference")
        self.transient(owner)
        self.grab_set()
        body = ttk.Frame(self, padding=16)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text="Set image width to a known physical distance across the entire image.\nImage +X follows blade span; positive rotation is counterclockwise on screen.\nThe image is embedded in the project and never changes the CAD solid.", wraplength=510).pack(pady=8)
        ttk.Button(body, text="Load PNG / JPEG / WebP...", command=self.load).pack(fill="x", pady=6)
        self.values = {}
        for key, label in (("width_mm", "Full image width"), ("radial_center_mm", "Center along span"),
                           ("chord_center_mm", "Center chordwise"), ("rotation_deg", "Rotation (degrees)"), ("opacity", "Opacity (0–1)")):
            row = ttk.Frame(body)
            row.pack(fill="x", pady=4)
            ttk.Label(row, text=label+(f" ({owner.project.display_units})" if key.endswith("_mm") else "")).pack(side="left")
            self.values[key] = tk.StringVar()
            ttk.Entry(row, textvariable=self.values[key], width=18).pack(side="right")
        self.visible = tk.BooleanVar(value=True)
        ttk.Checkbutton(body, text="Show reference", variable=self.visible).pack(anchor="w", pady=6)
        self.error = tk.StringVar()
        ttk.Label(body, textvariable=self.error, style="Warning.TLabel", wraplength=500).pack(fill="x")
        ttk.Button(body, text="Apply reference to draft", command=self.apply).pack(fill="x", pady=6)
        ttk.Button(body, text="Remove reference from draft", command=self.remove).pack(fill="x", pady=4)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.sync()

    def sync(self):
        if self.reference:
            for key, variable in self.values.items():
                variable.set(repr(getattr(self.reference, key)/(self.factor if key.endswith("_mm") else 1)))
            self.visible.set(self.reference.visible)

    def load(self, path=None):
        path = path or filedialog.askopenfilename(parent=self, filetypes=[("Reference images", "*.png *.jpg *.jpeg *.webp")])
        if not path:
            return False
        try:
            self.reference = import_reference(path, self.owner.project.span_mm, self.owner.project.span_mm/2)
            self.sync()
            self.error.set("")
            return True
        except (ValueError, OSError) as exc:
            self.error.set(str(exc))
            return False

    def apply(self):
        try:
            if self.reference is None:
                raise ValueError("Load an image first.")
            values = {key: float(var.get())*(self.factor if key.endswith("_mm") else 1) for key,var in self.values.items()}
            reference = replace(self.reference, **values, visible=self.visible.get())
            self.owner.project = replace(self.owner.project, reference_image=reference)
            self.owner.draw()
            self.close()
            return True
        except (ValueError, OSError) as exc:
            self.error.set(str(exc))
            return False

    def remove(self):
        self.owner.project = replace(self.owner.project, reference_image=None)
        self.owner.draw()
        self.close()

    def close(self):
        self.destroy()
        self.owner.grab_set()
