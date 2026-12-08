from .theme import palette_for
from dataclasses import replace
import tkinter as tk
from tkinter import ttk, filedialog
from .polars import import_polars


class PolarEditor(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app.root)
        self.configure(background=palette_for(self)["panel"])
        self.app=app;self.original=app.document.project;self.table=self.original.polar_data
        self.title("Katana | Aerodynamic polar data")
        self.geometry("760x620");self.minsize(700,580)
        self.transient(app.root);self.grab_set()
        body=ttk.Frame(self,padding=16);body.pack(fill="both",expand=True)
        ttk.Label(body,text="Static spanwise lift / drag data",style="Section.TLabel").pack(anchor="w")
        ttk.Label(body,text="CSV: radius_fraction,reynolds,mach,alpha_deg,cl,cd\nUse a complete rectangular grid. A single radial keyframe applies across the blade.\nAssignments bind to the current geometry; airfoil coefficients are not inferred from its shape.",wraplength=710).pack(fill="x",pady=8)
        ttk.Button(body,text="Import polar CSV...",command=self.load).pack(fill="x")
        self.summary=tk.StringVar();ttk.Label(body,textvariable=self.summary,wraplength=710).pack(fill="x",pady=10)
        self.nu=tk.StringVar(value=str(self.table.kinematic_viscosity_m2_s if self.table else 1.48e-5))
        self.sound=tk.StringVar(value=str(self.table.speed_of_sound_m_s if self.table else 343))
        for label,var in (("Kinematic viscosity (m²/s)",self.nu),("Speed of sound (m/s)",self.sound)):
            row=ttk.Frame(body);row.pack(fill="x",pady=4)
            ttk.Label(row,text=label).pack(side="left");ttk.Entry(row,textvariable=var,width=20).pack(side="right")
        self.clamp=tk.BooleanVar(value=self.table.allow_re_mach_clamp if self.table else False)
        ttk.Checkbutton(body,text="Allow Reynolds/Mach boundary clamping with a result warning (angle extrapolation stays disabled)",variable=self.clamp).pack(anchor="w",pady=8)
        self.canvas=tk.Canvas(body,height=190,background=palette_for(self)["canvas"],highlightthickness=0);self.canvas.pack(fill="both",expand=True)
        self.canvas.bind("<Configure>",lambda event:self.draw())
        self.error=tk.StringVar();ttk.Label(body,textvariable=self.error,style="Warning.TLabel",wraplength=710).pack(fill="x",pady=6)
        ttk.Button(body,text="Apply polar data",command=self.apply).pack(fill="x",pady=3)
        ttk.Button(body,text="Remove data and use assumed linear lift",command=self.remove).pack(fill="x",pady=3)
        self.refresh()

    def refresh(self):
        if self.table:
            axes=self.table.interpolator.axes
            state="matches geometry" if self.table.geometry_hash==self.original.geometry_hash() else "STALE: review data and reimport for this geometry"
            self.summary.set(f"{self.table.source}: {len(self.table.rows)} rows; {state}\n"+
                " | ".join(f"{name}: {axis[0]:g} to {axis[-1]:g}" for name,axis in zip(("r/R","Re","Mach","alpha°"),axes)))
        else:self.summary.set("No data assigned. BEMT uses the assumed linear lift/drag model.")
        self.draw()

    def load(self,path=None):
        path=path or filedialog.askopenfilename(parent=self,filetypes=[("Polar CSV","*.csv")])
        if not path:return False
        try:
            self.table=import_polars(path,self.original,kinematic_viscosity_m2_s=float(self.nu.get()),speed_of_sound_m_s=float(self.sound.get()),allow_re_mach_clamp=self.clamp.get())
            self.error.set("");self.refresh();return True
        except (ValueError, OSError) as exc:self.error.set(str(exc));return False

    def apply(self):
        try:
            if self.app.document.project!=self.original:raise ValueError("Project changed; reopen this editor.")
            if not self.table:raise ValueError("Import polar data first.")
            table=replace(self.table,kinematic_viscosity_m2_s=float(self.nu.get()),speed_of_sound_m_s=float(self.sound.get()),allow_re_mach_clamp=self.clamp.get())
            if table.geometry_hash!=self.original.geometry_hash():raise ValueError("Review and reimport the polar CSV for the current geometry.")
            self.app._change_project(replace(self.original,polar_data=table));self.destroy();return True
        except (ValueError, TypeError) as exc:self.error.set(str(exc));return False

    def remove(self):
        if self.app.document.project!=self.original:
            self.error.set("Project changed; reopen this editor.");return False
        self.app._change_project(replace(self.original,polar_data=None));self.destroy();return True

    def draw(self):
        self.canvas.delete("all")
        if not self.table:return
        axes=self.table.interpolator.axes
        rows=[row for row in self.table.rows if row[:3]==tuple(axis[0] for axis in axes[:3])]
        width=max(300,self.canvas.winfo_width());height=max(140,self.canvas.winfo_height())
        for index,label,color in ((4,"CL",palette_for(self)["accent"]),(5,"CD",palette_for(self)["chart_secondary"])):
            left=(index-4)*width/2+35;right=left+width/2-60
            low=min(0,min(row[index] for row in rows));high=max(row[index] for row in rows)
            span=max(.001,high-low)
            points=[(left+(row[3]-axes[3][0])/(axes[3][-1]-axes[3][0])*(right-left),height-25-(row[index]-low)/span*(height-65)) for row in rows]
            self.canvas.create_line(*[v for point in points for v in point],fill=color,width=2)
            self.canvas.create_text(left,15,text=f"{label}: {low:g}…{high:g}",fill=color,anchor="w")
        self.canvas.create_text(width/2,height-8,text=f"alpha {axes[3][0]:g}…{axes[3][-1]:g}° | first r/Re/Mach grid slice",fill=palette_for(self)["muted"])
