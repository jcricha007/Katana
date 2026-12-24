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
        self.travel_fit = tk.BooleanVar(self)
        self.travel_fit.trace_add("write",app._draft_changed)
        self.units = tk.StringVar(self)
        self.values = {}
        ttk.Label(self, text="Hub and grip hardware", style="Section.TLabel").pack(anchor="w")
        ttk.Label(self, text="Use 2 to 8 helicopter blades. Set the assembly root offset more than "
                  "1 mm beyond the hub radius on the Blade tab.", style="Muted.TLabel",
                  wraplength=305).pack(fill="x", pady=8)
        ttk.Checkbutton(self, text="Include hub, grips and pins", variable=self.enabled).pack(anchor="w")
        self.travel = ttk.Checkbutton(self, text="Use articulated travel hardware",variable=self.travel_fit)
        self.travel.pack(anchor="w")
        self.stop = {}
        app._field(self,"stop_deg","Bushed grip stop (deg, 0 off)",self.stop)
        ttk.Label(self,text="Tail spindle grips or cyclic joint relief. Recheck the commanded range in View → Linkage motion.",
                  style="Muted.TLabel",wraplength=305).pack(fill="x",pady=3)
        ttk.Label(self, textvariable=self.units, style="Section.TLabel").pack(anchor="w", pady=(14, 4))
        for key, label in self.FIELDS:
            app._field(self, key, label, self.values)
        ttk.Separator(self).pack(fill="x", pady=10)
        ttk.Label(self, text="Mounted blade clearances", style="Section.TLabel").pack(anchor="w")
        self.fit_note = tk.StringVar(self)
        ttk.Label(self, textvariable=self.fit_note, style="Muted.TLabel",
                  wraplength=305).pack(fill="x", pady=5)
        self.distances = ttk.Treeview(self, columns=("blade", "grip", "pin"), show="headings",
                                      selectmode="none", height=2)
        for key, label, width in (("blade", "Blade", 62), ("grip", "To grip", 102), ("pin", "To pin", 102)):
            self.distances.heading(key, text=label)
            self.distances.column(key, width=width, anchor="center")
        self.fit_action = app._button(self, "Check fit in Solid preview", app.rebuild_solid_preview,
                                      "fit_check", side="top", fill="x", pady=4)
        ttk.Button(self, text="Apply inputs", command=app.apply_inputs).pack(fill="x", pady=4)
        ttk.Button(self, text="Discard pending inputs", command=app.discard_draft).pack(fill="x", pady=4)

    def show_fit(self, report=None):
        self.distances.delete(*self.distances.get_children())
        self.distances.pack_forget()
        if not report:
            self.fit_note.set("Check the accepted pose to measure the shortest gaps to the grip and pin.")
            return
        units = self.app.document.project.display_units
        scale = 25.4 if units == "in" else 1
        def distance(value):
            return f"{value / scale:.5f}" if units == "in" else f"{value:.4f}"
        rows = report["blades"]
        self.fit_note.set(f"Minimum gaps in {units} to the {report['grip_body']} and retention pin. "
                          "The pin gap is one-sided. Static pose only.")
        self.distances.configure(height=len(rows))
        for row in rows:
            self.distances.insert("", "end", values=(row["blade"], distance(row["grip_gap_mm"]),
                                                     distance(row["pin_gap_mm"])))
        self.distances.pack(fill="x", before=self.fit_action, pady=4)
        grip = distance(min(row["grip_gap_mm"] for row in rows))
        pin = distance(min(row["pin_gap_mm"] for row in rows))
        return (f"Minimum gaps to {report['grip_body']} {grip} {units} and pin {pin} {units}. "
                "See Hardware for each blade.")

    def sync(self, project):
        from .swashplate import CyclicHead, TailSlider
        supported = isinstance(getattr(project.swashplate,"plate",None),(CyclicHead,TailSlider))
        self.travel.state(["!disabled" if supported else "disabled"])
        self.travel_fit.set(bool(project.hardware and project.hardware.travel_fit))
        self.enabled.set(project.hardware is not None)
        self.units.set(f"Dimensions ({project.display_units})")
        hardware = project.hardware or RotorHardware()
        self.stop["stop_deg"].set(str(hardware.stop_deg))
        for key, var in self.values.items():
            var.set(self.app._display(getattr(hardware, key), length=True))

    def candidate(self, project):
        if not self.enabled.get():
            return None
        hardware = project.hardware or RotorHardware()
        stop = self.app._parse_or_original(self.stop["stop_deg"].get(),hardware.stop_deg,length=False)
        return RotorHardware(travel_fit=self.travel_fit.get(),stop_deg=stop if self.travel_fit.get() else 0,**{
            key: self.app._parse_or_original(var.get(), getattr(hardware, key), length=True)
            for key, var in self.values.items()
        })
