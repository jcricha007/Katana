"""Tail rotor workspace. Both sections edit the same accepted blade project."""
from dataclasses import replace
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, ttk

from .geometry import preview_geometry
from .model import Project
from .swashplate import TailSlider, preview_plate
from .swashplate_editor import _controls
from .tail_rotor import is_tail
from .viewport import ModelViewport


class TailEditor(ttk.Frame):
    def __init__(self, app):
        super().__init__(app.tail_tab, padding=8)
        self.app = app
        self.pack(fill="both", expand=True)
        self.values = {}
        self.summary = tk.StringVar(self)
        self.link_note = tk.StringVar(self)
        self.station = tk.StringVar(self)
        self.starter = Project.default("tail-rotor")
        self.fitted_count = None

        self.start = ttk.Frame(self)
        ttk.Button(self.start, text="New tail rotor", command=lambda: app.new_project("tail-rotor")).pack(side="left")
        ttk.Button(self.start, text="Open project…", command=app.open_project).pack(side="left", padx=8)
        ttk.Label(self.start, text="Previewing a starter. Your current project stays open until you start or open a design.",
                  style="Muted.TLabel", wraplength=520).pack(side="left", padx=6)
        self.actions = ttk.Frame(self)
        ttk.Label(self.actions, text="Blades per shaft (2–8)", style="Section.TLabel").pack(side="left")
        self.blade_count = ttk.Entry(self.actions, textvariable=app.vars["blade_count"], width=5)
        self.blade_count.pack(side="left", padx=8)
        self.blade_count.bind("<Return>", lambda _: app.apply_inputs())
        ttk.Label(self.actions, textvariable=self.summary, style="Muted.TLabel").pack(side="left")
        self.solid = ttk.Button(self.actions, text="Solid preview", command=app.rebuild_solid_preview)
        self.solid.pack(side="right", padx=4)
        self.units = ttk.Combobox(self.actions, textvariable=app.unit_var, values=("mm", "in"),
                                  width=5, state="readonly")
        self.units.bind("<<ComboboxSelected>>", app._units_changed)
        self.units.pack(side="right", padx=8)
        ttk.Label(self.actions, text="Lengths").pack(side="right")

        self.body = ttk.Frame(self)
        self.body.pack(fill="both", expand=True)
        self.tabs = ttk.Notebook(self.body, style="Inspector.TNotebook")
        self.tabs.pack(side="right", fill="y")
        self.blades = ttk.Frame(self.tabs)
        self.control = ttk.Frame(self.tabs)
        self.tabs.add(self.blades, text="Tail rotor blades")
        self.tabs.add(self.control, text="Control & swashplate")
        self.tabs.bind("<<NotebookTabChanged>>", self._section_changed)
        self.forms = []
        for host, description in (
                (self.blades, "Start a tail rotor to edit blade span, mounting geometry, chord and twist at each station."),
                (self.control, "Start a tail rotor to size the slider, bearing and control eye and place one pitch link per blade.")):
            form = _controls(host)
            hint = ttk.Label(form, text=description, wraplength=305, style="Muted.TLabel")
            fields = ttk.Frame(form)
            self.forms.append((hint, fields))

        blade, control = (fields for _, fields in self.forms)
        self._heading(blade, "Blade geometry")
        for key, label in (("name", "Project name"),
                           ("span_mm", "Blade span"), ("root_offset_mm", "Root offset"),
                           ("root_bore_offset_mm", "Root bore offset"), ("bore_diameter_mm", "Root bore diameter"),
                           ("root_fillet_mm", "Bore rim fillet"), ("shoulder_radius_mm", "Shoulder radius")):
            self._field(blade, label, app.vars[key])
        self._heading(blade, "Spanwise section")
        self.selector = ttk.Combobox(blade, textvariable=self.station, state="readonly")
        self.selector.pack(fill="x", pady=5)
        self.selector.bind("<<ComboboxSelected>>", self._select_station)
        for key, label in zip(app.STATION_FIELDS, ("Radius fraction", "Chord", "Thickness / chord",
                                                   "Twist (deg)", "Sweep", "Height")):
            self._field(blade, label, app.station_vars[key])
        row = ttk.Frame(blade)
        row.pack(fill="x", pady=4)
        for label, command in (("Add station", app.add_station), ("Remove", app.remove_station),
                               ("Planform…", app.open_planform_editor)):
            ttk.Button(row, text=label, command=command).pack(side="left", padx=2)
        ttk.Button(blade, text="Airfoil profiles…", command=app.open_airfoil_editor).pack(fill="x", pady=4)

        self._heading(control, "Collective pitch slider")
        self._field(control, "Collective pitch (deg)", app.operating_vars["collective_deg"])
        self._field(control, "Rotor azimuth (deg)", app.vars["azimuth_deg"])
        for key, label in (("drop_mm", "Center drop"), ("shaft_mm", "Shaft diameter"),
                           ("bore_mm", "Slider bore"), ("sleeve_od_mm", "Sleeve OD"),
                           ("outer_mm", "Collar OD"), ("height_mm", "Collar height"),
                           ("pitch_pcd_mm", "Pitch circle diameter"), ("pitch_phase_deg", "Pitch phase (deg)"),
                           ("input_radius_mm", "Control eye radius"), ("input_phase_deg", "Control phase (deg)")):
            app._field(control, key, label, self.values)
        self._field(control, "Hub shaft bore", app.hardware_editor.values["shaft_bore_mm"])
        ttk.Label(control, textvariable=self.link_note, style="Section.TLabel").pack(anchor="w", pady=8)
        ttk.Label(control, text="Drop runs from the rotor plane to the collar center. The control eye stays fixed "
                  "as the pickups rotate. Collective poses the grips and blades. Link travel is not simulated.",
                  wraplength=315, style="Muted.TLabel").pack(fill="x", pady=4)
        ttk.Button(control, text="Hub and grip hardware…", command=app.open_hardware_editor).pack(fill="x", pady=4)
        self.exports = []
        for form, part in ((blade, "blade"), (control, "slider")):
            button = ttk.Button(form, text=f"Export {part} STEP…", command=lambda p=part: self.export_part(p))
            button.pack(fill="x", pady=3)
            self.exports.append(button)
        for form in (blade, control):
            row = ttk.Frame(form)
            row.pack(fill="x", pady=8)
            ttk.Button(row, text="Apply inputs", command=app.apply_inputs).pack(side="left")
            ttk.Button(row, text="Discard pending inputs", command=app.discard_draft).pack(side="right")

        center = ttk.Frame(self.body)
        center.pack(fill="both", expand=True)
        self.viewport = ModelViewport(center, width=360, height=300)
        self.viewport.VIEWS = {**self.viewport.VIEWS, "Under hub": (-1.18, -.48)}
        self.viewport.mode.set("Surface")
        bar = self.viewport.toolbar(center)
        ttk.Button(bar, text="Control detail", command=self.detail).pack(side="right", padx=4)
        self.viewport.pack(fill="both", expand=True)
        ttk.Label(center, textvariable=app.warning, style="Warning.TLabel", wraplength=550).pack(anchor="w", pady=3)
        self.fit_hint = ttk.Label(center, style="Muted.TLabel", wraplength=550)
        self.fit_hint.pack(anchor="w", pady=3)

    def update_state(self, valid, available):
        self.units.configure(state="readonly" if valid else "disabled")
        for button in (self.solid, *self.exports):
            button.configure(state="normal" if available else "disabled")

    def export_part(self, part):
        app = self.app
        if not app.apply_inputs() or app.jobs.busy:
            return False
        path = filedialog.asksaveasfilename(parent=app.root, title=f"Export tail {part}",
                                           initialfile=f"{app._safe_name()}_{part}.step",
                                           defaultextension=".step", filetypes=[("STEP", "*.step *.stp")])
        if not path:
            return False
        project = app.document.project
        if part == "slider":
            return app._submit("plate-step", output=path, overwrite=Path(path).exists(),
                               options=project.swashplate.plate)
        blade = project.local_blade()
        return app._submit("step", output=path, overwrite=Path(path).exists(), project=blade)

    def _heading(self, form, text):
        ttk.Label(form, text=text, style="Section.TLabel").pack(anchor="w", pady=(8, 4))

    def _field(self, form, label, var):
        row = ttk.Frame(form)
        row.pack(fill="x", pady=3)
        ttk.Label(row, text=label).pack(side="left")
        entry = ttk.Entry(row, textvariable=var, width=15)
        entry.pack(side="right")
        entry.bind("<Return>", lambda _: self.app.apply_inputs())

    def _select_station(self, _event):
        self.app.station_table.selection_set(str(self.selector.current()))
        self.app._station_selected()
        self.sync_station()

    def sync_station(self):
        stations = self.app.document.project.stations
        self.selector.configure(values=[f"Station {i+1}     ·     {s.radius_fraction:.1%} span"
                                        for i, s in enumerate(stations)])
        self.selector.current(self.app._selected_station)

    def sync(self, project):
        active = is_tail(project)
        self.start.pack_forget()
        self.actions.pack_forget()
        (self.actions if active else self.start).pack(before=self.body, fill="x", pady=(0, 8))
        for hint, fields in self.forms:
            hint.pack_forget()
            fields.pack_forget()
            (fields if active else hint).pack(fill="x")
        if active:
            mount = project.swashplate
            for key, var in self.values.items():
                value = mount.drop_mm if key == "drop_mm" else getattr(mount.plate, key)
                var.set(self.app._display(value, key.endswith("_mm")))

    def candidate(self, project, count):
        mount = project.swashplate
        values = {key: self.app._parse_or_original(var.get(), getattr(mount.plate, key), key.endswith("_mm"))
                  for key, var in self.values.items() if key != "drop_mm"}
        drop = self.app._parse_or_original(self.values["drop_mm"].get(), mount.drop_mm, True)
        # Follow the stock phase across counts, but preserve custom pickup angles.
        if count != project.blade_count and values["pitch_phase_deg"] == TailSlider.standard_phase(project.blade_count):
            values["pitch_phase_deg"] = TailSlider.standard_phase(count)
        return replace(mount, plate=replace(mount.plate, pitch_count=count, **values), drop_mm=drop)

    def _section_changed(self, _event=None):
        if self.viewport.vertices:
            view = self.viewport
            if view.orientation.get() in ("Isometric", "Under hub"):
                name = "Under hub" if self.tabs.select() == str(self.control) else "Isometric"
                view.orientation.set(name)
                view.yaw, view.pitch = view.VIEWS[name]
            if self.tabs.select() == str(self.control):
                self.detail()
            else:
                self.viewport.fit()

    def detail(self):
        project = self.app.document.project
        active = is_tail(project)
        if not active:
            project = self.starter
        mount = project.swashplate
        pitch = self.app.document.operating_point.collective_deg if active else 0
        points, _, _ = preview_plate(mount.plate, mount.drop_mm, project.azimuth_deg, project, pitch)
        self.viewport.fit(points)

    def refresh(self, mesh=None, fit=False):
        project = self.app.document.project
        if is_tail(project):
            self.fit_hint.configure(textvariable=self.app.fit_summary)
            mount = project.swashplate
            length = mount.plate.link_length(project, mount.drop_mm)
            units = project.display_units
            radius = self.app._display(project.span_mm + project.root_offset_mm, True)
            self.summary.set(f"{360/project.blade_count:.2f}° spacing    /    {radius} {units} nominal radius    /    {len(project.stations)} stations")
            self.link_note.set(f"{project.blade_count} links    /    {self.app._display(length, True)} {units} between eyes")
            self.sync_station()
            if mesh is None:
                mesh = preview_geometry(project, self.app.document.operating_point)
        else:
            self.fit_hint.configure(textvariable="", text="Fit shows the complete starter assembly.")
            units = "mm"
            project = self.starter
            mesh = preview_geometry(project)
        self.viewport.units = units
        self.viewport.set_geometry(mesh.vertices, mesh.edges, mesh.faces)
        if fit or self.fitted_count != project.blade_count:
            self._section_changed()
            self.fitted_count = project.blade_count
