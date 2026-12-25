"""Noncumulative station edits with a draft assembly preview."""
from dataclasses import replace
import math
import tkinter as tk
from tkinter import ttk

from .geometry import preview_geometry
from .viewport import ModelViewport


def reshape(project, *, chord=1., taper=1., thickness=1., sweep=0., rise=0.,
            twist=0., washout=0., pitch=None, pitches=None, hand=None):
    from .model import finite
    for value in (chord, taper, thickness):
        finite(value, "Shape multiplier", .05, 10)
    if pitch is not None or pitches is not None:
        if project.family != "fpv-tri-blade":
            raise ValueError("Pitch per revolution requires a propeller.")
        if pitch is not None and pitches is not None:
            raise ValueError("Use constant pitch or a station list.")
        if pitch is not None:
            pitches = [pitch]*len(project.stations)
        if len(pitches) != len(project.stations):
            raise ValueError(f"Enter one pitch per station ({len(project.stations)} values).")
        for value in pitches:
            finite(value, "Geometric pitch", -5000, 5000)
    start = project.stations[0].radius_fraction
    stations = []
    for i,s in enumerate(project.stations):
        t = (s.radius_fraction-start)/(1-start)
        angle = s.twist_deg
        if pitches is not None:
            radius = max(project.hub_radius_mm, s.radius_fraction*project.span_mm)
            angle = math.degrees(math.atan2(pitches[i], math.tau*radius))
        stations.append(replace(s, chord_mm=s.chord_mm*chord*(1+(taper-1)*t),
                                thickness_ratio=s.thickness_ratio*thickness,
                                sweep_mm=s.sweep_mm+sweep*t, dihedral_mm=s.dihedral_mm+rise*t,
                                twist_deg=angle+twist-washout*t))
    return replace(project, stations=tuple(stations), prop_hand=project.prop_hand if hand is None else hand)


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
        right = ttk.Frame(self, padding=8)
        right.pack(side="right",fill="both",expand=True)
        self.view = ModelViewport(right, width=480, height=380)
        self.view.units = self.original.display_units
        self.view.toolbar(right)
        self.view.pack(fill="both", expand=True)
        self.pending = None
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
        self.conventional = []
        for key, label, default in controls:
            row = ttk.Frame(panel)
            row.pack(fill="x", pady=3)
            ttk.Label(row, text=label).pack(side="left")
            self.values[key] = tk.StringVar(self, default)
            entry = ttk.Entry(row, textvariable=self.values[key], width=11)
            entry.pack(side="right")
            if key in ("chord","taper","sweep","rise"):
                self.conventional.append(entry)
        if "pitch" in self.values:
            loop = ttk.LabelFrame(right,text="Toroidal geometry",padding=8)
            loop.pack(fill="x",pady=6)
            self.loop = tk.BooleanVar(self,bool(self.original.loop_spacing_mm))
            ttk.Checkbutton(loop,text="Use closed loops",variable=self.loop).grid(row=0,column=0,sticky="w")
            self.dimensions = {}
            for i,(key,label,default) in enumerate((
                    ("loop_spacing_mm",f"Arm spacing ({unit})",7.),
                    ("loop_chord_mm",f"Out root ({unit})",3.),
                    ("return_chord_mm",f"Return root ({unit})",0.),
                    ("loop_flare_mm",f"Hub flare ({unit})",0.),
                    ("outbound_tip_mm",f"Out tip ({unit})",0.),
                    ("return_tip_mm",f"Return tip ({unit})",0.),
                    ("return_twist_deg","Return offset (deg)",0.),
                    ("outbound_ratio","Out thickness / chord",0.),
                    ("return_ratio","Return thickness / chord",0.),
                    ("loop_bend_mm",f"Bend reach ({unit})",0.),
                    ("loop_blend_mm",f"Hub fillet ({unit})",0.))):
                value = getattr(self.original,key) or default
                self.dimensions[key] = tk.StringVar(self,app._display(value,key.endswith("_mm")))
                row,col = 1+2*(i//3),i%3
                ttk.Label(loop,text=label).grid(row=row,column=col,sticky="w")
                ttk.Entry(loop,textvariable=self.dimensions[key],width=13).grid(
                    row=row+1,column=col,sticky="ew",padx=3)
                loop.columnconfigure(col,weight=1)
            self.profile = tk.StringVar(self,self.original.loop_profile)
            ttk.Label(loop,text="Arm section").grid(row=7,column=2,sticky="w")
            ttk.Combobox(loop,textvariable=self.profile,values=("ellipse","airfoil"),
                         state="readonly",width=12).grid(row=8,column=2,sticky="ew")
            ttk.Label(loop,text="Zero reach gives a circular bend. Zero tips and return root inherit chord. "
                      "Zero ratios follow stations. Flare widens both roots.",
                      wraplength=370,style="Muted.TLabel").grid(row=9,column=0,columnspan=3,sticky="w",pady=5)
            self.hand = tk.StringVar(self, self.original.prop_hand)
            ttk.Label(panel, text="Propeller hand").pack(anchor="w")
            ttk.Combobox(panel, textvariable=self.hand, state="readonly", values=("right","left")).pack(fill="x")
            self.distribution = tk.StringVar(self)
            ttk.Label(panel, text=f"Station pitch ({unit}), root to tip, comma separated").pack(anchor="w", pady=(6,0))
            ttk.Entry(panel, textvariable=self.distribution).pack(fill="x")
            ttk.Label(panel, text=f"Use one pitch above or {len(self.original.stations)} station values. "
                      "Blank retains twist. The hub radius limits inboard pitch angles.",
                      wraplength=310, style="Muted.TLabel").pack(anchor="w", pady=6)
        if self.original.family == "rc-heli-blade":
            self.shoulder = tk.StringVar(self, self.original.shoulder_style)
            ttk.Label(panel, text="Shoulder profile in plan view").pack(anchor="w")
            ttk.Combobox(panel, textvariable=self.shoulder, state="readonly",
                         values=("circular", "quintic", "septic")).pack(fill="x")
            ttk.Label(panel, text="Quintic and septic use the shoulder radius as setback. Septic eases curvature at both ends. "
                      "Inspect the trimmed corners in Solid preview.", wraplength=300).pack(anchor="w")
        self.error = tk.StringVar(self)
        ttk.Label(panel, textvariable=self.error, wraplength=310, style="Warning.TLabel").pack(anchor="w")
        ttk.Button(panel, text="Preview shape", command=self.refresh).pack(fill="x", pady=4)
        ttk.Button(panel, text="Apply to stations", command=self.apply).pack(fill="x", pady=4)
        ttk.Button(panel, text="Cancel", command=self.destroy).pack(fill="x")
        if "pitch" in self.values:
            for var in (*self.values.values(),self.hand,self.distribution,self.loop,self.profile,*self.dimensions.values()):
                var.trace_add("write",self.schedule_preview)
        self.refresh()

    def schedule_preview(self,*_):
        if self.pending is not None:
            self.after_cancel(self.pending)
        self.pending = self.after(160,self.refresh)

    def destroy(self):
        if getattr(self,"pending",None) is not None:
            self.after_cancel(self.pending)
        super().destroy()

    def refresh(self):
        if self.pending is not None:
            self.after_cancel(self.pending)
            self.pending = None
        try:
            closed = hasattr(self,"loop") and self.loop.get()
            for entry in self.conventional:
                entry.configure(state="disabled" if closed else "normal")
            values = {k: self.app._number(v.get(), k in ("sweep", "rise", "pitch"))
                      for k, v in self.values.items() if k != "pitch" or v.get().strip()}
            if "pitch" in self.values:
                values["hand"] = self.hand.get()
                if self.distribution.get().strip():
                    values["pitches"] = [self.app._number(v.strip(), True) for v in self.distribution.get().split(",")]
            if closed:
                for field in ("chord","taper","sweep","rise"):
                    values.pop(field,None)
            project = reshape(self.original, **values)
            if hasattr(self, "shoulder"):
                project = replace(project, shoulder_style=self.shoulder.get())
            if "pitch" in self.values:
                dims = {key:self.app._parse_or_original(var.get(),getattr(self.original,key),key.endswith("_mm"))
                        if self.loop.get() else 0 for key,var in self.dimensions.items()}
                if self.loop.get() and not dims["loop_spacing_mm"]:
                    raise ValueError("Enter a positive arm spacing.")
                project = replace(project,loop_profile=self.profile.get() if closed else "ellipse",**dims)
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
