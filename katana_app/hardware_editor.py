"""Hub and grip inputs share the Blade design inspector and its edit history."""
import tkinter as tk
from tkinter import ttk

from .hardware import RotorHardware


class HardwareEditor(ttk.Frame):
    FIELDS = (("shaft_bore_mm", "Shaft bore"),
              ("grip_width_mm", "Grip width"),
              ("grip_gap_mm", "Gap between plates"),
              ("plate_thickness_mm", "Plate thickness"),
              ("pin_end_margin_mm", "Pin end margin"),
              ("pin_clearance_mm", "Pin diametral clearance"))

    def __init__(self, app):
        super().__init__(app.pages["hardware"])
        self.app = app
        self.enabled = tk.BooleanVar(self)
        self.enabled.trace_add("write", app._draft_changed)
        self.units = tk.StringVar(self)
        self.values = {}
        ttk.Label(self, text="Hub and grip hardware", style="Section.TLabel").pack(anchor="w")
        ttk.Label(self, text="Use 2 to 8 helicopter blades. Set the assembly root offset more than "
                  "1 mm beyond the hub radius on the Blade tab.", style="Muted.TLabel",
                  wraplength=305).pack(fill="x", pady=8)
        ttk.Checkbutton(self, text="Include hub, grips and pins", variable=self.enabled).pack(anchor="w")
        ttk.Label(self, textvariable=self.units, style="Section.TLabel").pack(anchor="w", pady=(14, 4))
        for key, label in self.FIELDS:
            app._field(self, key, label, self.values)
        ttk.Label(self, text="Use Solid preview to check for interference. Dimensions are for "
                  "geometry only and do not establish load ratings.", style="Muted.TLabel",
                  wraplength=305).pack(fill="x", pady=10)
        ttk.Button(self, text="Apply inputs", command=app.apply_inputs).pack(fill="x", pady=4)
        ttk.Button(self, text="Discard pending inputs", command=app.discard_draft).pack(fill="x", pady=4)

    def sync(self, project):
        self.enabled.set(project.hardware is not None)
        self.units.set(f"Dimensions ({project.display_units})")
        hardware = project.hardware or RotorHardware()
        for key, var in self.values.items():
            var.set(self.app._display(getattr(hardware, key), length=True))

    def candidate(self, project):
        if not self.enabled.get():
            return None
        hardware = project.hardware or RotorHardware()
        return RotorHardware(**{
            key: self.app._parse_or_original(var.get(), getattr(hardware, key), length=True)
            for key, var in self.values.items()
        })
