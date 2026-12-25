"""Draft a ply schedule against the current blade, then commit one undo step."""
from dataclasses import replace
import tkinter as tk
from tkinter import ttk, filedialog
import csv

from .layup import Ply, PROPERTIES, schedule
from .theme import palette_for


class LayupEditor(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app.root)
        self.app = app
        self.original = app.document.project
        self.project = self.original
        self.title("KATANA | Blade materials and layers")
        self.transient(app.root)
        self.grab_set()
        body = ttk.Frame(self, padding=14)
        body.pack(fill="both", expand=True)
        bulk = ttk.Frame(body)
        bulk.pack(fill="x", pady=(0,10))
        self.fill = tk.StringVar(self, self.project.fill_material)
        density = self.project.fill_density_kg_m3
        self.density = tk.StringVar(self, str(density) if density else "")
        ttk.Label(bulk, text="Solid or core material").pack(side="left")
        ttk.Entry(bulk, textvariable=self.fill, width=22).pack(side="left", padx=6)
        ttk.Label(bulk, text="Density (kg/m³)").pack(side="left")
        ttk.Entry(bulk, textvariable=self.density, width=10).pack(side="left", padx=6)
        ttk.Button(bulk, text="Update estimate", command=self.update_fill).pack(side="left")
        ttk.Label(bulk, text="Leave both blank for skins only.").pack(side="right")
        ttk.Label(body, text="Skin stack   /   outside to inside", style="Section.TLabel").pack(anchor="w")
        ttk.Label(body, text="Enter cured material data. Fiber angle is measured from the span direction. "
                  "Start and end use fractions of the reference radius.").pack(anchor="w", pady=5)
        drop = ttk.Frame(body)
        drop.pack(fill="x",pady=2)
        ttk.Label(drop,text="Like-end spacing (mm)").pack(side="left")
        self.spacing = tk.StringVar(self,"6")
        ttk.Entry(drop,width=8,textvariable=self.spacing).pack(side="left",padx=5)
        ttk.Button(drop,text="Stagger partial skins",command=self.stagger).pack(side="left")
        ttk.Label(drop,text="   Spaces starts and ends separately on each skin. Apply stack to commit.").pack(side="left")
        self.canvas = tk.Canvas(body, height=118, width=800, highlightthickness=0,
                                background=palette_for(app)["canvas"])
        self.canvas.pack(fill="x", pady=6)
        self.canvas.bind("<Configure>", lambda _: self.draw())
        fields = (("material", "Material / grade", 22), ("density_kg_m3", "kg/m³", 10),
                  ("thickness_mm", "Ply ("+self.original.display_units+")", 10),
                  ("angle_deg", "Angle (°)", 9), ("start", "Start r/R", 10),
                  ("end", "End r/R", 10), ("side", "Skin", 9), ("kind", "Role", 10))
        self.table = ttk.Treeview(body, columns=(*(k for k,_,_ in fields), "mass"),
                                  show="headings", height=7, selectmode="browse")
        self.table.pack(fill="both", expand=True)
        self.table.bind("<<TreeviewSelect>>", self.select)
        controls = ttk.Frame(body)
        controls.pack(fill="x", pady=8)
        self.values = {}
        for i, (key, label, width) in enumerate(fields):
            self.table.heading(key, text=label)
            self.table.column(key, width=width*8, anchor="center")
            ttk.Label(controls, text=label).grid(row=0, column=i, sticky="w")
            self.values[key] = var = tk.StringVar(self)
            if key == "kind":
                widget = ttk.Combobox(controls, state="readonly", values=("skin", "adhesive"),
                                      textvariable=var, width=width)
            elif key == "side":
                widget = ttk.Combobox(controls, state="readonly", values=("both", "upper", "lower"),
                                      textvariable=var, width=width)
            else:
                widget = ttk.Entry(controls, textvariable=var, width=width)
            widget.grid(row=1, column=i, padx=(0,5), sticky="ew")
            controls.columnconfigure(i, weight=1)
        self.table.heading("mass", text="g / blade")
        self.table.column("mass", width=86, anchor="center")
        self.values["angle_deg"].set("0")
        self.values["start"].set(str(self.project.stations[0].radius_fraction))
        self.values["end"].set("1")
        self.values["side"].set("both")
        self.values["kind"].set("skin")
        properties = ttk.LabelFrame(body,text="Optional cured lamina data",padding=6)
        properties.pack(fill="x",pady=4)
        self.props = {}
        for i,(key,label) in enumerate(zip(PROPERTIES,("Source", "Revision", "E1 (GPa)", "E2 (GPa)", "G12 (GPa)", "ν12"))):
            self.props[key] = tk.StringVar(self)
            ttk.Label(properties,text=label).grid(row=0,column=i,sticky="w")
            ttk.Entry(properties,textvariable=self.props[key],width=26 if i==0 else 12).grid(
                row=1,column=i,sticky="ew",padx=3)
            properties.columnconfigure(i, weight=1)
        actions = ttk.Frame(body)
        actions.pack(fill="x")
        for label, action in (("Add ply", "add"), ("Update selected", "edit"), ("Move up", "up"),
                              ("Move down", "down"), ("Remove", "remove")):
            ttk.Button(actions, text=label, command=lambda a=action: self.modify(a)).pack(side="left", padx=2)
        ttk.Button(actions, text="Export CSV...", command=self.export).pack(side="right")
        ttk.Button(actions, text="View ply in 3D", command=self.view_ply).pack(side="right", padx=4)
        self.summary = tk.StringVar(self)
        self.error = tk.StringVar(self)
        ttk.Label(body, textvariable=self.summary, style="Section.TLabel").pack(anchor="w", pady=(12,2))
        ttk.Label(body, text="Gross skin estimate. Section check uses maximum thickness only. "
                  "Review edge closure, trimming, core and adhesives separately.", wraplength=780).pack(anchor="w")
        ttk.Label(body, textvariable=self.error, style="Warning.TLabel", wraplength=790).pack(anchor="w")
        ttk.Button(body, text="Apply stack", command=self.apply).pack(side="right", pady=4)
        ttk.Button(body, text="Cancel", command=self.destroy).pack(side="right", padx=5)
        self.refresh()

    def display(self, ply):
        return [getattr(ply, k) if k in ("material", "side", "kind") else
                self.app._display(getattr(ply, k), k == "thickness_mm") for k in self.values]

    def select(self, event=None):
        if self.table.selection():
            i = int(self.table.selection()[0])
            for var, value in zip(self.values.values(), self.display(self.project.layers[i])):
                var.set(value)
            for key,var in self.props.items():
                value = getattr(self.project.layers[i],key)
                var.set("" if value is None else str(value))
        self.draw()

    def stagger(self):
        from .drape import stagger
        try:
            updated = stagger(self.project,float(self.spacing.get()))
            schedule(updated)
            self.project = updated
            self.refresh()
        except (OverflowError,ValueError) as exc:
            self.error.set(str(exc))

    def update_fill(self):
        try:
            candidate = replace(self.project, fill_material=self.fill.get().strip(),
                                fill_density_kg_m3=float(self.density.get().strip() or "0"))
            schedule(candidate)
            self.project = candidate
            self.refresh()
            return True
        except (ValueError, OverflowError) as exc:
            self.error.set(str(exc))
            return False

    def modify(self, action):
        layers = list(self.project.layers)
        selected = self.table.selection()
        i = int(selected[0]) if selected else None
        try:
            if action != "add" and i is None:
                raise ValueError("Choose a ply to change.")
            if action in ("edit", "add"):
                values = {}
                for k, var in self.values.items():
                    raw = var.get().strip()
                    if k in ("material", "side", "kind"):
                        values[k] = raw
                    elif i is not None:
                        values[k] = self.app._parse_or_original(raw, getattr(layers[i], k), k == "thickness_mm")
                    else:
                        values[k] = self.app._number(raw, k == "thickness_mm")
                for key,var in self.props.items():
                    raw = var.get().strip()
                    values[key] = raw if key in ("source","revision") else (float(raw) if raw else None)
                if action == "add":
                    i = len(layers)
                layers[i:i+1] = [Ply(**values)]
            elif action == "remove":
                layers.pop(i)
            else:
                dest = max(0, min(len(layers)-1, i+(-1 if action == "up" else 1)))
                layers.insert(dest, layers.pop(i))
                i = dest
            candidate = replace(self.project, layers=tuple(layers))
            schedule(candidate)
            self.project = candidate
            self.refresh()
            if layers:
                key = str(min(i, len(layers)-1))
                self.table.selection_set(key)
                self.table.see(key)
            return True
        except (ValueError, OverflowError) as exc:
            self.error.set(str(exc))
            return False

    def refresh(self):
        self.error.set("")
        self.report = schedule(self.project)
        self.table.delete(*self.table.get_children())
        for i, (ply, row) in enumerate(zip(self.project.layers, self.report["layers"])):
            self.table.insert("", "end", iid=str(i), values=(*self.display(ply), f"{row['mass_g']:.3f}"))
        self.summary.set(f"Skins {self.report['mass_per_blade_g']:.3f} g   /   Fill {self.report['fill_mass_g']:.3f} g"
                         f"   /   Per blade {self.report['blade_mass_g']:.3f} g"
                         f"   /   All blades {self.report['all_blades_g']:.3f} g")
        self.draw()

    def draw(self):
        c = self.canvas
        c.delete("all")
        colors = palette_for(self.app)
        width = c.winfo_width()-32
        for i in range(5):
            x = 16+width*i/4
            c.create_line(x, 22, x, 132, fill=colors["line"])
            c.create_text(x, 10, text=f"{i/4:g}", fill=colors["muted"])
        for skin, direction in (("upper", 1), ("lower", -1)):
            y = 26 if direction == 1 else 128
            total = sum(p.thickness_mm for p in self.project.layers if p.side in (skin, "both"))
            for i, p in enumerate(self.project.layers):
                if p.side not in (skin, "both"):
                    continue
                end = y+direction*47*p.thickness_mm/total
                color = "accent" if str(i) in self.table.selection() else ("chart_secondary" if i%2 else "solid_edge")
                c.create_rectangle(16+width*p.start, y, 16+width*p.end, end, fill=colors[color], outline=colors["canvas"])
                y = end

    def view_ply(self):
        from .viewport import ModelViewport
        if not self.table.selection():
            self.error.set("Select a ply to inspect its coverage.")
            return
        index = int(self.table.selection()[0])
        ply = self.project.layers[index]
        window = tk.Toplevel(self)
        window.title(f"KATANA | Ply {index+1} | {ply.material}")
        window.transient(self)
        window.grab_set()
        def close():
            window.destroy()
            self.grab_set()
        window.protocol("WM_DELETE_WINDOW", close)
        window.bind("<Escape>", lambda _: close())
        viewport = ModelViewport(window, width=730, height=370)
        viewport.units = self.project.display_units
        bar = viewport.toolbar(window)
        viewport.pack(fill="both", expand=True)
        viewport.set_geometry(*schedule(self.project, preview_index=index), fit=True)
        ttk.Button(bar, text="Close", command=close).pack(side="right")
        ttk.Label(window, padding=8, text=f"{ply.side.title()} skin   /   {ply.start:g} to {ply.end:g} R   /   "
                  f"{ply.angle_deg:g}°   /   Coverage on the outer surface, before offsets and trimming.").pack(anchor="w")
        return window

    def export(self):
        if not self.update_fill():
            return
        if not self.project.layers and not self.project.fill_material:
            self.error.set("Add a material before exporting.")
            return
        path = filedialog.asksaveasfilename(parent=self, defaultextension=".csv", filetypes=[("Layer schedule", "*.csv")])
        if path:
            from .session import atomic_write
            import io
            rows = self.report["layers"]
            data = io.StringIO(newline="")
            writer = csv.DictWriter(data, fieldnames=["order", *Ply.__dataclass_fields__, "area_mm2", "mass_g"])
            writer.writeheader()
            writer.writerows(rows)
            if self.project.fill_material:
                writer.writerow(dict(order="fill", material=self.project.fill_material,
                                     density_kg_m3=self.project.fill_density_kg_m3,
                                     mass_g=self.report["fill_mass_g"]))
            try:
                atomic_write(path, data.getvalue().encode("utf8"))
            except OSError as exc:
                self.error.set(str(exc))

    def apply(self):
        if self.original != self.app.document.project:
            self.error.set("Project changed. Reopen the layer editor.")
            return
        if not self.update_fill():
            return
        self.app._change_project(self.project)
        self.destroy()
