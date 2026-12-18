"""Noncumulative station edits with a draft assembly preview."""
from dataclasses import replace
import math
import tkinter as tk
from tkinter import ttk

from .geometry import preview_geometry
from .ui import ModelViewport


def reshape(project, *, chord=1., taper=1., thickness=1., sweep=0., rise=0.,
            twist=0., washout=0., pitch=None):
    from .model import finite
    for value in (chord, taper, thickness):
        finite(value, "Shape multiplier", .05, 10)
    if pitch is not None:
        finite(pitch, "Geometric pitch", -5000, 5000)
        if project.family != "fpv-tri-blade":
            raise ValueError("Constant pitch requires a propeller.")
    start = project.stations[0].radius_fraction
    stations = []
    for s in project.stations:
        t = (s.radius_fraction-start)/(1-start)
        angle = s.twist_deg
        if pitch is not None:
            radius = max(project.hub_radius_mm, s.radius_fraction*project.span_mm)
            angle = math.degrees(math.atan2(pitch, math.tau*radius))
        stations.append(replace(s, chord_mm=s.chord_mm*chord*(1+(taper-1)*t),
                                thickness_ratio=s.thickness_ratio*thickness,
                                sweep_mm=s.sweep_mm+sweep*t, dihedral_mm=s.dihedral_mm+rise*t,
                                twist_deg=angle+twist-washout*t))
    return replace(project, stations=tuple(stations))


class ShapeEditor(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app.root)
        self.app = app
        self.original = app.document.project
        self.title("KATANA | Shape and pitch")
        self.transient(app.root)
        self.grab_set()
        panel = ttk.Frame(self, padding=12)
        panel.pack(side="left", fill="y")
        self.view = ModelViewport(self, width=480, height=400)
        self.view.pack(side="right", fill="both", expand=True, padx=8, pady=8)
        self.values = {}
        unit = self.original.display_units
        ttk.Label(panel, text="Spanwise controls", style="Section.TLabel").pack(anchor="w")
        ttk.Label(panel, text="Each preview starts from the saved station values in this edit. "
                  "Tip adjustments ramp from zero at the first station.", wraplength=306).pack(anchor="w", pady=8)
        controls = [("chord", "Chord multiplier", "1"), ("taper", "Tip chord multiplier", "1"),
                    ("thickness", "Thickness ratio multiplier", "1"), ("sweep", f"Added tip sweep ({unit})", "0"),
                    ("rise", f"Added tip rise ({unit})", "0"), ("twist", "Twist offset (deg)", "0"),
                    ("washout", "Tip washout (deg)", "0")]
        if self.original.family == "fpv-tri-blade":
            controls.append(("pitch", f"Pitch per revolution ({unit})", ""))
        for key, label, default in controls:
            row = ttk.Frame(panel)
            row.pack(fill="x", pady=3)
            ttk.Label(row, text=label).pack(side="left")
            self.values[key] = tk.StringVar(self, default)
            ttk.Entry(row, textvariable=self.values[key], width=11).pack(side="right")
        if "pitch" in self.values:
            ttk.Label(panel, text="Leave pitch blank to retain local twist. A value replaces station angles "
                      "before offset and washout. The hub radius limits the inboard pitch angle.",
                      wraplength=310, style="Muted.TLabel").pack(anchor="w", pady=6)
        self.error = tk.StringVar(self)
        ttk.Label(panel, textvariable=self.error, wraplength=310, style="Warning.TLabel").pack(anchor="w")
        ttk.Button(panel, text="Preview shape", command=self.refresh).pack(fill="x", pady=4)
        ttk.Button(panel, text="Apply to stations", command=self.apply).pack(fill="x", pady=4)
        ttk.Button(panel, text="Cancel", command=self.destroy).pack(fill="x")
        self.refresh()

    def refresh(self):
        try:
            values = {k: self.app._number(v.get(), k in ("sweep", "rise", "pitch"))
                      for k, v in self.values.items() if k != "pitch" or v.get().strip()}
            project = reshape(self.original, **values)
            mesh = preview_geometry(project, self.app.document.operating_point)
            self.view.set_geometry(mesh.vertices, mesh.edges, mesh.faces, fit=True)
            self.error.set("")
            return project
        except (ValueError, ArithmeticError, RuntimeError) as exc:
            self.error.set(str(exc))
            return None

    def apply(self):
        if self.original != self.app.document.project:
            self.error.set("Project changed. Reopen shape controls.")
            return
        project = self.refresh()
        if project is not None:
            self.app._change_project(project)
            self.destroy()
