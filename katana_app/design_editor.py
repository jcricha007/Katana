"""Transactional planform editor: draft changes become one undoable operation."""
from .theme import palette_for
from dataclasses import replace
import tkinter as tk
from tkinter import ttk, filedialog

from .planform import edge_positions, effective_stations, tip_radial_offset, with_edges


class PlanformEditor(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app.root)
        self.configure(background=palette_for(self)["panel"])
        self.app = app
        self.project = app.document.project
        self.original = self.project
        self.factor = 25.4 if self.project.display_units == "in" else 1.
        self.selected = 0
        self.title("Katana | Planform and tip")
        self.geometry("1080x820")
        self.minsize(950, 780)
        self.transient(app.root)
        self.grab_set()
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self.canvas = tk.Canvas(self, background=palette_for(self)["canvas"], highlightthickness=0)
        self.canvas.grid(row=0, column=0, sticky="nsew", padx=10, pady=10)
        panel = ttk.Frame(self, padding=12)
        panel.grid(row=0, column=1, sticky="nsew")
        unit = self.project.display_units
        ttk.Label(panel, text=f"Untwisted planform ({unit})", style="Section.TLabel").pack(anchor="w")
        ttk.Label(panel, text="Span runs left to right. LE/TE use +X chordwise.\nTwist and airfoil thickness appear in the 3D view.",
                  wraplength=330).pack(anchor="w", pady=10)
        self.table = ttk.Treeview(panel, columns=("r", "le", "te"), show="headings", height=6, selectmode="browse")
        for key, label in (("r", "r/R"), ("le", f"LE ({unit})"), ("te", f"TE ({unit})")):
            self.table.heading(key, text=label)
            self.table.column(key, width=95)
        self.table.pack(fill="x")
        self.table.bind("<<TreeviewSelect>>", self.select)
        self.values = {}
        for key, label in (("radius", "Station position (r/R)"), ("leading", "Leading edge"),
                           ("trailing", "Trailing edge"), ("rake", "Tip rake (degrees)")):
            row = ttk.Frame(panel)
            row.pack(fill="x", pady=2)
            ttk.Label(row, text=label).pack(side="left")
            self.values[key] = tk.StringVar()
            entry = ttk.Entry(row, textvariable=self.values[key], width=15)
            entry.pack(side="right")
            entry.bind("<Return>", lambda _: self.update_draft())
            if key == "radius":
                self.radius_entry = entry
        self.values["rake"].set(str(self.project.tip_rake_deg))
        self.interpolation = tk.StringVar(value=self.project.planform_interpolation)
        ttk.Label(panel, text="Spanwise transitions").pack(anchor="w", pady=(8, 3))
        ttk.Combobox(panel, textvariable=self.interpolation, values=("linear", "smooth"), state="readonly").pack(fill="x")
        self.loft = tk.StringVar(value=self.project.loft_mode)
        loft_row = ttk.Frame(panel)
        loft_row.pack(fill="x", pady=3)
        ttk.Label(loft_row, text="CAD loft continuity").pack(side="left")
        ttk.Combobox(loft_row, width=10, textvariable=self.loft,
                     values=("ruled", "C1", "C2"), state="readonly").pack(side="right")
        self.subdivisions = tk.StringVar(value=str(self.project.curve_subdivisions))
        self.tangent = tk.StringVar(value=str(self.project.tangent_scale))
        self.root_tangent = tk.StringVar(value=str(self.project.root_tangent))
        self.tip_tangent = tk.StringVar(value=str(self.project.tip_tangent))
        row = ttk.Frame(panel)
        row.pack(fill="x", pady=2)
        ttk.Label(row, text="C1/C2 tangent scale (0-1)").pack(side="left")
        ttk.Entry(row, textvariable=self.tangent, width=9).pack(side="right")
        for label, var in (("Root tangent multiplier",self.root_tangent),("Tip tangent multiplier",self.tip_tangent)):
            local = ttk.Frame(row.master)
            local.pack(fill="x")
            ttk.Label(local,text=label+" (0-1)").pack(side="left")
            ttk.Entry(local,textvariable=var,width=9).pack(side="right")
        row = ttk.Frame(panel)
        row.pack(fill="x", pady=5)
        ttk.Label(row, text="Samples per interval (2–8)").pack(side="left")
        self.samples_entry = ttk.Entry(row, textvariable=self.subdivisions, width=9)
        self.samples_entry.pack(side="right")
        self.samples_entry.bind("<Return>", lambda _: self.update_draft())
        ttk.Button(panel, text="Update draft preview", command=self.update_draft).pack(fill="x", pady=10)
        ttk.Button(panel, text="Calibrated image reference...", command=self.open_reference).pack(fill="x", pady=4)
        self.tip_mode = tk.StringVar(value=self.project.tip_shape.mode if self.project.tip_shape else "flat")
        self.tip_length = tk.StringVar(value=str((self.project.tip_shape.length_mm if self.project.tip_shape else min(10, (1-self.project.stations[-2].radius_fraction)*self.project.span_mm*.4))/self.factor))
        self.tip_end = tk.StringVar(value=str(self.project.tip_shape.end_scale if self.project.tip_shape else max(.02,min(.5,.11/self.project.stations[-1].chord_mm))))
        self.custom_tip_points = self.project.tip_shape.custom_points if self.project.tip_shape else ()
        ttk.Label(panel, text="Tip termination (rake must be zero)").pack(anchor="w", pady=(8,3))
        ttk.Combobox(panel, textvariable=self.tip_mode, values=("flat", "rounded", "smooth", "custom"), state="readonly").pack(fill="x")
        for label, var in ((f"Tip length ({unit})", self.tip_length), ("Closing chord scale", self.tip_end)):
            row = ttk.Frame(panel); row.pack(fill="x", pady=3)
            ttk.Label(row, text=label).pack(side="left")
            ttk.Entry(row, textvariable=var, width=14).pack(side="right")
        ttk.Button(panel, text="Import custom tip CSV...", command=self.import_tip).pack(fill="x", pady=4)
        self.error = tk.StringVar()
        ttk.Label(panel, textvariable=self.error, style="Warning.TLabel", wraplength=330).pack(fill="x")
        actions = ttk.Frame(self, padding=10)
        actions.grid(row=1, column=0, columnspan=2, sticky="ew")
        ttk.Label(actions, text="Type station values and press Enter to preview. Esc cancels a drag.").pack(side="left")
        ttk.Button(actions, text="Cancel", command=self.destroy).pack(side="right", padx=6)
        ttk.Button(actions, text="Apply to project", command=self.apply).pack(side="right")
        self.drag = None
        self.canvas.bind("<ButtonPress-1>", self.begin_drag)
        self.canvas.bind("<B1-Motion>", self.drag_to)
        self.canvas.bind("<ButtonRelease-1>", self.end_drag)
        self.bind("<Escape>", self.cancel_drag)
        self.canvas.bind("<Configure>", lambda event: self.draw())
        self.refresh()

    def import_tip(self, path=None):
        from .tips import import_tip
        path = path or filedialog.askopenfilename(parent=self, filetypes=[("Tip CSV", "*.csv")])
        if not path:
            return False
        try:
            self.custom_tip_points = import_tip(path)
            self.tip_mode.set("custom")
            self.error.set("")
            return True
        except (ValueError, OSError, TypeError, KeyError) as exc:
            self.error.set(str(exc))
            return False

    def open_reference(self):
        from .reference_editor import ReferenceEditor
        return ReferenceEditor(self)

    def refresh(self):
        self.table.delete(*self.table.get_children())
        for i, station in enumerate(self.project.stations):
            le, te = edge_positions(station)
            self.table.insert("", "end", iid=str(i), values=(f"{station.radius_fraction:.5g}", f"{le/self.factor:.7g}", f"{te/self.factor:.7g}"))
        self.table.selection_set(str(self.selected))
        self.load_selected()
        self.draw()

    def select(self, _event=None):
        selection = self.table.selection()
        if selection:
            self.selected = int(selection[0])
            self.load_selected()

    def load_selected(self):
        station = self.project.stations[self.selected]
        self.values["radius"].set(repr(station.radius_fraction))
        interior = 0 < self.selected < len(self.project.stations)-1
        self.radius_entry.configure(state="normal" if interior else "readonly")
        le, te = edge_positions(station)
        self.values["leading"].set(repr(le/self.factor))
        self.values["trailing"].set(repr(te/self.factor))

    def update_draft(self):
        try:
            try:
                samples = int(self.subdivisions.get())
            except ValueError as exc:
                raise ValueError("Enter a whole number from 2 to 8 for samples per interval.") from exc
            stations = list(self.project.stations)
            station = stations[self.selected]
            if 0 < self.selected < len(stations)-1:
                try:
                    radius = float(self.values["radius"].get())
                except ValueError as exc:
                    raise ValueError("Enter a numeric station position (r/R).") from exc
                if not stations[self.selected-1].radius_fraction < radius < stations[self.selected+1].radius_fraction:
                    raise ValueError("Station position must lie between the adjacent stations.")
                station = replace(station, radius_fraction=radius)
            le, te = edge_positions(station)
            # Typing a position or sample count must preserve untouched dimensions exactly.
            if (self.values["leading"].get() != repr(le/self.factor)
                    or self.values["trailing"].get() != repr(te/self.factor)):
                station = with_edges(station, float(self.values["leading"].get())*self.factor,
                                     float(self.values["trailing"].get())*self.factor)
            stations[self.selected] = station
            from .tips import TipShape
            tip = None if self.tip_mode.get()=="flat" else TipShape(mode=self.tip_mode.get(), length_mm=float(self.tip_length.get())*self.factor,
                end_scale=float(self.tip_end.get()), custom_points=self.custom_tip_points if self.tip_mode.get()=="custom" else ())
            candidate = replace(self.project, stations=tuple(stations), tip_shape=tip, loft_mode=self.loft.get(),
                tangent_scale=float(self.tangent.get()), root_tangent=float(self.root_tangent.get()),
                tip_tangent=float(self.tip_tangent.get()),
                planform_interpolation=self.interpolation.get(), curve_subdivisions=samples,
                tip_rake_deg=float(self.values["rake"].get()))
            from .geometry import preview_geometry
            preview_geometry(candidate, self.app.document.operating_point)
            self.project = candidate
            self.error.set("")
            self.refresh()
            return True
        except (ValueError, TypeError, RuntimeError) as exc:
            self.error.set(str(exc))
            return False

    def apply(self):
        if self.app.document.project != self.original:
            self.error.set("The project changed while this editor was open. Reopen it to use the current design.")
            return False
        if self.update_draft():
            self.app._change_project(self.project)
            self.destroy()
            return True
        return False

    def begin_drag(self, event):
        hit = next((self.handles[item] for item in reversed(self.canvas.find_overlapping(
            event.x-2, event.y-2, event.x+2, event.y+2)) if item in self.handles), None)
        if not hit:
            return
        self.selected, role = hit
        self.table.selection_set(str(self.selected))
        self.table.see(str(self.selected))
        self.load_selected()
        self.drag = self.project, role, event.x, event.y, self.transform
        self.canvas.focus_set()

    def drag_to(self, event):
        if not self.drag:
            return
        source, role, x, y, transform = self.drag
        scale = transform[0]
        stations = list(source.stations)
        old = stations[self.selected]
        delta = (event.y-y)/scale
        try:
            if role == "center":
                r = old.radius_fraction
                if 0 < self.selected < len(stations)-1:
                    r += (event.x-x)/(scale*source.span_mm)
                station = replace(old, radius_fraction=r, sweep_mm=old.sweep_mm+delta)
            else:
                edges = list(edge_positions(old))
                edges[role] += delta
                station = with_edges(old, *edges)
            stations[self.selected] = station
            candidate = replace(source, stations=tuple(stations))
            effective_stations(candidate)
        except (ValueError, RuntimeError) as exc:
            self.error.set(str(exc))
            return
        self.project = candidate
        self.error.set("")
        self.load_selected()
        le, te = edge_positions(station)
        self.table.item(str(self.selected), values=(f"{station.radius_fraction:.5g}",
                        f"{le/self.factor:.7g}", f"{te/self.factor:.7g}"))
        self.draw()

    def cancel_drag(self, event=None):
        if self.drag:
            self.project = self.drag[0]
            self.end_drag()

    def end_drag(self, event=None):
        if self.drag:
            self.drag = None
            self.refresh()

    def draw(self):
        self.canvas.delete("all")
        project = self.project
        edges = [[], []]
        for station in effective_stations(project):
            for index, x in enumerate(edge_positions(station)):
                y = station.radius_fraction*project.span_mm + tip_radial_offset(project, station.radius_fraction, index)
                edges[index].append((y, x))
        points = edges[0] + list(reversed(edges[1]))
        xmin, xmax = min(p[0] for p in points), max(p[0] for p in points)
        ymin, ymax = min(p[1] for p in points), max(p[1] for p in points)
        width, height = max(100, self.canvas.winfo_width()), max(100, self.canvas.winfo_height())
        scale = min((width-60)/max(1., xmax-xmin), (height-90)/max(1., ymax-ymin))
        self.transform = self.drag[-1] if self.drag else (scale, width, height, xmin, xmax, ymin, ymax)
        scale, width, height, xmin, xmax, ymin, ymax = self.transform
        def screen(p):
            return (width/2+(p[0]-(xmin+xmax)/2)*scale, height/2+(p[1]-(ymin+ymax)/2)*scale)
        reference = project.reference_image
        if reference and reference.visible:
            from PIL import ImageTk
            from .reference import overlay_bitmap
            try:
                self._reference_photo = ImageTk.PhotoImage(overlay_bitmap(reference, scale), master=self)
                self.canvas.create_image(*screen((reference.radial_center_mm, reference.chord_center_mm)), image=self._reference_photo)
            except ValueError as exc:
                self.error.set(str(exc))
        self.canvas.create_polygon(*[v for p in points for v in screen(p)], fill="" if reference and reference.visible else palette_for(self)["profile"], outline=palette_for(self)["accent"], width=2)
        from .tips import apply_tip
        control_stations=apply_tip(project,project.stations)[:len(project.stations)]
        self.handles = {}
        for index, station in enumerate(control_stations):
            endpoints = [(station.radius_fraction*project.span_mm+tip_radial_offset(project, station.radius_fraction, i), x)
                         for i, x in enumerate(edge_positions(station))]
            self.canvas.create_line(*[v for p in endpoints for v in screen(p)], fill=palette_for(self)["line"], dash=(3, 4))
            a, b = map(screen, endpoints)
            color = palette_for(self)["accent"]
            for role, (x, y) in enumerate((a, b)):
                item = self.canvas.create_oval(x-4, y-4, x+4, y+4, fill=color, outline="")
                self.handles[item] = index, role
            x, y = ((u+v)/2 for u, v in zip(a, b))
            item = self.canvas.create_rectangle(x-4, y-4, x+4, y+4, fill=palette_for(self)["foreground"], outline="")
            self.handles[item] = index, "center"
        self.canvas.create_text(20, 20, anchor="nw", text="ROOT  ->  TIP  |  UNTWISTED PLANFORM", fill=palette_for(self)["muted"])
        self.canvas.create_text(20, height-25, anchor="w", text=f"Span {project.span_mm/self.factor:.5g} {project.display_units}  |  {len(effective_stations(project))} loft sections", fill=palette_for(self)["muted"])
