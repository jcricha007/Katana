from .theme import palette_for
from dataclasses import replace
import tkinter as tk
from tkinter import ttk
from .hardware import RotorHardware


class HardwareEditor(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app.root)
        self.configure(background=palette_for(self)["panel"])
        self.app=app
        self.original=app.document.project
        self.factor=25.4 if self.original.display_units=="in" else 1
        self.title("Katana | Hub and grip hardware")
        self.transient(app.root); self.grab_set()
        body=ttk.Frame(self,padding=16); body.pack(fill="both",expand=True)
        ttk.Label(body,text="Concept hub frame, fork grips and retention pins",style="Section.TLabel").pack(anchor="w")
        ttk.Label(body,text="Use a helicopter assembly with 2–8 blades and root offset beyond the hub.\nHub radius/thickness and blade mounting bores are set in the Blade tab.\nThe solid preview/export checks component interference. Dimensions are not load ratings.",wraplength=520).pack(pady=10)
        self.enabled=tk.BooleanVar(value=self.original.hardware is not None)
        ttk.Checkbutton(body,text="Include hub/grip hardware",variable=self.enabled).pack(anchor="w")
        self.values={}
        hardware=self.original.hardware or RotorHardware()
        for key,label in (("shaft_bore_mm","Shaft bore"),("grip_width_mm","Grip width"),("grip_gap_mm","Gap between plates"),
                          ("plate_thickness_mm","Plate thickness"),("pin_end_margin_mm","Material beyond pin center"),("pin_clearance_mm","Pin diametral clearance")):
            row=ttk.Frame(body);row.pack(fill="x",pady=4)
            ttk.Label(row,text=f"{label} ({self.original.display_units})").pack(side="left")
            self.values[key]=tk.StringVar(value=repr(getattr(hardware,key)/self.factor))
            ttk.Entry(row,textvariable=self.values[key],width=15).pack(side="right")
        self.error=tk.StringVar()
        ttk.Label(body,textvariable=self.error,style="Warning.TLabel",wraplength=520).pack(fill="x",pady=8)
        ttk.Button(body,text="Apply hardware",command=self.apply).pack(fill="x")
        ttk.Button(body,text="Cancel",command=self.destroy).pack(fill="x",pady=5)

    def apply(self):
        try:
            if self.app.document.project != self.original:
                raise ValueError("The project changed. Reopen this editor.")
            hardware=RotorHardware(**{key:float(var.get())*self.factor for key,var in self.values.items()}) if self.enabled.get() else None
            candidate=replace(self.original,hardware=hardware)
            self.app._change_project(candidate)
            self.destroy()
            return True
        except (ValueError, TypeError) as exc:
            self.error.set(str(exc)); return False
