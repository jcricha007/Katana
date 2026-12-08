"""Spanwise section assignment with embedded coordinates and draft acceptance."""
from .theme import palette_for
from dataclasses import replace
import tkinter as tk
from tkinter import ttk, filedialog

from .airfoils import parametric_airfoil, sampled_surfaces
from .model import AirfoilSection, import_airfoil


class AirfoilEditor(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app.root)
        self.configure(background=palette_for(self)["panel"])
        self.app = app
        self.original = self.project = app.document.project
        self.title("Katana | Spanwise airfoils")
        self.geometry("820x650")
        self.minsize(720, 600)
        self.transient(app.root)
        self.grab_set()
        body = ttk.Frame(self, padding=16)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text="Airfoil keyframes", style="Section.TLabel").pack(anchor="w")
        ttk.Label(body, text="Assign profiles at r/R positions. Shapes blend between keyframes and remain constant beyond the end keyframes.\nStation t/c scales thickness independently of camber. With no keyframes the project's global airfoil is used.", wraplength=760).pack(fill="x", pady=10)
        self.table = ttk.Treeview(body, columns=("r", "name"), show="headings", height=6, selectmode="browse")
        self.table.heading("r", text="r/R")
        self.table.heading("name", text="Embedded profile")
        self.table.column("r", width=80, stretch=False)
        self.table.column("name", width=550)
        self.table.pack(fill="x")
        self.table.bind("<<TreeviewSelect>>", self.select)
        self.values = {}
        grid = ttk.Frame(body)
        grid.pack(fill="x", pady=8)
        for i, (key, label, default) in enumerate((("radius", "Position r/R", "0"), ("camber", "Max camber / chord", ".02"),
                    ("position", "Camber location / chord", ".4"), ("trailing", "Reference TE thickness / chord", ".0025"))):
            ttk.Label(grid, text=label).grid(row=i//2, column=(i%2)*2, sticky="w", padx=5, pady=4)
            self.values[key] = tk.StringVar(value=default)
            ttk.Entry(grid, textvariable=self.values[key], width=13).grid(row=i//2, column=(i%2)*2+1, padx=5)
        row = ttk.Frame(body)
        row.pack(fill="x", pady=6)
        ttk.Button(row, text="Assign parametric profile", command=self.assign_parametric).pack(side="left", padx=4)
        ttk.Button(row, text="Import DAT at r/R...", command=self.import_profile).pack(side="left", padx=4)
        ttk.Button(row, text="Remove selected", command=self.remove).pack(side="left", padx=4)
        self.canvas = tk.Canvas(body, background=palette_for(self)["canvas"], height=170, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True, pady=10)
        self.canvas.bind("<Configure>", lambda event: self.draw())
        self.error = tk.StringVar()
        ttk.Label(body, textvariable=self.error, style="Warning.TLabel", wraplength=760).pack(fill="x")
        ttk.Label(body, text="Parametric profiles use a parabolic camber line with a vertical 12%-class reference thickness law.\nTE thickness is scaled by station t/c. These profiles do not include aerodynamic polar data.", wraplength=760).pack(fill="x", pady=6)
        row = ttk.Frame(body)
        row.pack(fill="x")
        ttk.Button(row, text="Cancel", command=self.destroy).pack(side="right", padx=5)
        ttk.Button(row, text="Apply to project", command=self.apply).pack(side="right")
        self.refresh()

    def refresh(self):
        self.table.delete(*self.table.get_children())
        for i, frame in enumerate(self.project.airfoil_sections):
            self.table.insert("", "end", iid=str(i), values=(f"{frame.radius_fraction:g}", frame.airfoil.name))
        if self.project.airfoil_sections:
            self.table.selection_set("0")
        self.draw()

    def select(self, _event=None):
        selected = self.table.selection()
        if selected:
            frame = self.project.airfoil_sections[int(selected[0])]
            self.values["radius"].set(repr(frame.radius_fraction))
        self.draw()

    def assign(self, profile):
        frame = AirfoilSection(float(self.values["radius"].get()), profile)
        frames = [f for f in self.project.airfoil_sections if f.radius_fraction != frame.radius_fraction]
        frames.append(frame)
        candidate = replace(self.project, airfoil_sections=tuple(sorted(frames, key=lambda f: f.radius_fraction)))
        from .geometry import preview_geometry
        preview_geometry(candidate)
        self.project = candidate
        self.error.set("")
        self.refresh()
        index = self.project.airfoil_sections.index(frame)
        self.table.selection_set(str(index))
        self.draw()
        return True

    def assign_parametric(self):
        try:
            return self.assign(parametric_airfoil(float(self.values["camber"].get()),
                float(self.values["position"].get()), float(self.values["trailing"].get())))
        except (ValueError, TypeError) as exc:
            self.error.set(str(exc))
            return False

    def import_profile(self, path=None):
        path = path or filedialog.askopenfilename(parent=self, title="Import a finite-TE airfoil", filetypes=[("Airfoil data", "*.dat *.txt *.csv")])
        if not path:
            return False
        try:
            return self.assign(import_airfoil(path))
        except (ValueError, TypeError, OSError) as exc:
            self.error.set(str(exc))
            return False

    def remove(self):
        selected = self.table.selection()
        if selected:
            frames = list(self.project.airfoil_sections)
            frames.pop(int(selected[0]))
            self.project = replace(self.project, airfoil_sections=tuple(frames))
            self.error.set("")
            self.refresh()

    def apply(self):
        if self.app.document.project != self.original:
            self.error.set("The project changed. Reopen the editor to use the current design.")
            return False
        if self.error.get():
            return False
        self.app._change_project(self.project)
        self.destroy()
        return True

    def draw(self):
        self.canvas.delete("all")
        selected = self.table.selection()
        profile = self.project.airfoil_sections[int(selected[0])].airfoil if selected else self.project.airfoil
        points = profile.coordinates
        width, height = max(200, self.canvas.winfo_width()), max(100, self.canvas.winfo_height())
        scale = min(width-70, (height-35)/max(.25, max(y for x,y in points)-min(y for x,y in points)))
        self.canvas.create_line(30, height/2, width-30, height/2, fill=palette_for(self)["line"], dash=(4, 4))
        self.canvas.create_polygon(*[v for x,y in points for v in (width/2+(x-.5)*scale, height/2-y*scale)],
            outline=palette_for(self)["accent"], fill=palette_for(self)["profile"], width=2)
        self.canvas.create_text(12, 12, text="Reference profile before station t/c scaling", fill=palette_for(self)["muted"], anchor="nw")
