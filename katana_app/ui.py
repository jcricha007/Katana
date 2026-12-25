"""Katana desktop workbench.

Tk owns all widgets. Model snapshots and worker messages cross the UI boundary;
neither CAD workers nor analysis workers manipulate Tk objects.
"""
from __future__ import annotations

from dataclasses import replace
from .pose import cad_pose_hash
from .availability import reason
from .model import PROJECT_PRESETS
from .design_exports import BLADE_PACKAGES, BUNDLE_EXPORTS, TOOL_PACKAGES
import math
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk


from .theme import palette_for, configure_style, apply_theme, load_theme, save_theme
from .branding import BrandLabel
from .viewport import ModelViewport
from .tail_rotor import is_tail


class ManufacturingOptionsDialog(simpledialog.Dialog):
    """Per-export dimensions displayed in the project's chosen length unit."""

    FIELDS = (("stock_margin_mm", "Stock margin per face", .1, 500),
              ("template_spacing_mm", "Template spacing", 5, 100),
              ("template_width_mm", "Nominal sheet width", 50, 5000))

    def __init__(self, parent, units, options=None):
        from .manufacturing import ManufacturingOptions
        self.units = units
        self.factor = 25.4 if units == "in" else 1.0
        self.options = ManufacturingOptions() if options is None else options
        super().__init__(parent, getattr(self, "caption", "Manufacturing package options"))

    def body(self, master):
        self.variables = {}
        self.original_text = {}
        ttk.Label(master, text=getattr(self, "caption", "Finished blade, rectangular stock and full-scale construction profiles."),
                  wraplength=430).grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 12))
        first = None
        for row, (key, label, low, high) in enumerate(self.FIELDS, 1):
            text = f"{getattr(self.options, key)/self.factor:.12g}"
            self.original_text[key] = text
            variable = tk.StringVar(self, value=text)
            self.variables[key] = variable
            ttk.Label(master, text=f"{label} ({self.units})").grid(row=row, column=0, sticky="w", padx=(0, 8), pady=4)
            entry = ttk.Entry(master, textvariable=variable, width=15)
            entry.grid(row=row, column=1, pady=4)
            ttk.Label(master, text=f"{low/self.factor:.4g} to {high/self.factor:.4g}",
                      style="Muted.TLabel").grid(row=row, column=2, padx=(8, 0), sticky="w")
            first = first or entry
        ttk.Label(master, text=getattr(self, "note", "Stock margin leaves extra material around the part bounds. It is not a surface allowance. "
                  "Sheets expand when needed to keep profiles at 1:1 scale."), wraplength=430,
                  style="Muted.TLabel").grid(row=len(self.FIELDS)+1, column=0, columnspan=3, sticky="w", pady=(12, 0))
        return first

    def validate(self):
        from .manufacturing import ManufacturingOptions
        try:
            values = {key: (getattr(self.options, key) if variable.get() == self.original_text[key]
                            else float(variable.get())*self.factor)
                      for key, variable in self.variables.items()}
            self.result = type(self.options)(**values)
        except ValueError as exc:
            messagebox.showerror("Check manufacturing dimensions", str(exc), parent=self)
            return False
        return True


class ToolDialog(ManufacturingOptionsDialog):
    def __init__(self, parent, units, kind, options=None):
        from .tooling import DIMENSIONS, ToolOptions
        self.caption, keys = TOOL_PACKAGES[kind]
        self.FIELDS = [(k, *DIMENSIONS[k]) for k in keys]
        self.note = "Single blade in the current pose. Review generated solids before manufacturing."
        if kind == "toroidal":
            self.note = "Concept only. Uses propeller hub, span, hand, count and pitch. Replaces the original blades with elliptical-section loops."
        if kind == "layer-insert":
            self.note = ("Encapsulate a light core in the trailing band between 12% and 82% span. "
                         "The last film supplies the surrounding resin.")
        if kind == "layer-edge":
            self.note = ("Closeout width is the minimum at the root. Plies end before thin edges. "
                         "The final adhesive fills both bands through the full blade depth.")
        if kind == "layer-bonded":
            self.note = ("Assign a core and a full-span adhesive last on both skins. "
                         "The same adhesive fills both edge bands.")
        if kind in ("layer-solids", "layer-normal"):
            self.note = "Use matched C1 or C2 skins for detailed normals or ply drops. Check thinner edges and compare measured and nominal mass."
        if kind == "mold-exact":
            self.note = "Cavity allowance changes the cutting master. Minimum axial separation checks the resulting fit. Zero allowance uses the finished blade."
        if kind in ("mold-study", "mold-fit", "mold-sweep"):
            self.note = "Study only. STEP halves may have undercuts. Check READ-ME-FIRST.txt and the pull report."
        super().__init__(parent, units, options or ToolOptions())


class KatanaWindow(ttk.Frame):
    """Native desktop editor with an explicit accepted-model/draft boundary."""

    LENGTH_FIELDS = ("span_mm", "hub_radius_mm", "hub_thickness_mm", "bore_diameter_mm",
                     "root_bore_offset_mm", "root_offset_mm", "root_fillet_mm", "shoulder_radius_mm",
                     "boss_radius_mm", "boss_height_mm", "bolt_pcd_mm", "bolt_diameter_mm")
    STATION_LENGTHS = ("chord_mm", "sweep_mm", "dihedral_mm")
    STATION_FIELDS = ("radius_fraction", "chord_mm", "thickness_ratio", "twist_deg", "sweep_mm", "dihedral_mm")
    PRESETS = PROJECT_PRESETS
    PRESET_PROMPT = "Choose a preset..."

    def __init__(self, master, document=None, *, preferences_path=None):
        from .session import Document
        from .jobs import BackgroundJobs
        self.document = document or Document()
        self.jobs = BackgroundJobs()
        self.root = master
        self.preferences_path = preferences_path
        self.theme_var = tk.StringVar(master, value=load_theme(preferences_path).title())
        configure_style(master, self.theme_var.get().lower())
        super().__init__(master, padding=0)
        self.pack(fill="both", expand=True)
        self.root.title("KATANA | Rotor Design")
        self.root.geometry("1380x880")
        self.root.minsize(1080, 700)
        self._updating = False
        self._draft_dirty = False
        self._draft_error = ""
        self._edit_timer = None
        self._poll_timer = None
        self._autosave_timer = None
        self._selected_station = 0
        self._closed = False
        self._job_sources = {}
        self._inspection = self._inspection_id = None
        self._last_study = None
        self._results_signature = None
        self.vars = {}
        self.station_vars = {}
        self.operating_vars = {}
        self.action_buttons = {}
        self._inputs = {}
        self._conventional = []
        self.status = tk.StringVar(value="Ready")
        self.warning = tk.StringVar()
        self.project_summary = tk.StringVar()
        self.unit_var = tk.StringVar(value=self.document.project.display_units)
        self.preset_var = tk.StringVar(value=self.PRESET_PROMPT)
        self.assembly_editor = None
        self._active_page = None
        self._build_menu()
        self._build_layout()
        apply_theme(master, self.theme_var.get().lower())
        self._bind_shortcuts()
        self._sync_fields()
        self.refresh_preview(fit=True)
        self._update_state()
        self._select_project_workspace()
        self.root.protocol("WM_DELETE_WINDOW", self.request_close)
        self._poll_timer = self.after(100, self._poll_jobs)
        self._autosave_timer = self.after(30000, self._autosave)

    def change_theme(self):
        mode = self.theme_var.get().lower()
        apply_theme(self.root, mode)
        self.brand_label.update_brand(mode)
        self._draw_loading()
        try:
            save_theme(mode, self.preferences_path)
        except OSError as exc:
            self.status.set(f"{mode.title()} mode applied for this session; preference could not be saved: {exc}")
        else:
            self.status.set(f"{mode.title()} mode")

    def _build_menu(self):
        menu = tk.Menu(self.root)
        self.menu = menu
        self.root.configure(menu=menu)
        project = self.project_menu = tk.Menu(menu, tearoff=False)
        project.add_command(label="New project", accelerator="Ctrl+N", command=self.new_project)
        project.add_command(label="Open…", accelerator="Ctrl+O", command=self.open_project)
        project.add_command(label="Save", accelerator="Ctrl+S", command=self.save_project)
        project.add_command(label="Save As…", accelerator="Ctrl+Shift+S", command=lambda: self.save_project(save_as=True))
        project.add_separator()
        project.add_command(label="Exit", command=self.request_close)
        menu.add_cascade(label="Project", menu=project)
        edit = self.design_menu = tk.Menu(menu, tearoff=False)
        edit.add_command(label="Undo", accelerator="Ctrl+Z", command=self.undo)
        edit.add_command(label="Redo", accelerator="Ctrl+Y", command=self.redo)
        edit.add_separator()
        edit.add_command(label="Apply inputs", accelerator="Enter", command=self.apply_inputs)
        edit.add_command(label="Discard pending inputs", command=self.discard_draft)
        edit.add_command(label="Import airfoil coordinates…", command=self.import_airfoil)
        edit.add_command(label="Materials and layers...", command=self.open_layup_editor)
        edit.add_command(label="Shape and pitch controls...", command=self.open_shape_editor)
        menu.add_cascade(label="Design", menu=edit)
        view = tk.Menu(menu, tearoff=False)
        view.add_command(label="Fit model", command=lambda: self.active_view().fit())
        for name in ModelViewport.VIEWS:
            view.add_command(label=name, command=lambda value=name: self.active_view().set_view(value))
        view.add_separator()
        for mode in ("Dark", "Light"):
            view.add_radiobutton(label=mode + " mode", variable=self.theme_var, value=mode, command=self.change_theme)
        view.add_separator()
        view.add_command(label="Inspect components and sections...",command=self.inspect_components)
        view.add_command(label="Linkage motion...",command=self.linkage_motion)
        view.add_command(label="Review latest mold or layer study...",command=self.review_latest)
        view.add_command(label="Open study folder...",command=self.open_study)
        view.add_command(label="Check returned mold...",command=self.check_returned_mold)
        menu.add_cascade(label="View", menu=view)
        export = self.export_menu = tk.Menu(menu, tearoff=False)
        self.export_indices = {}
        export.add_command(label="STEP solid…", command=self.export_step)
        export.add_command(label="CFD handoff…", command=self.export_cfd)
        export.add_command(label="Station CSV…", command=self.export_stations)
        menu.add_cascade(label="Export", menu=export)
        export.add_separator()
        for kind, spec in BUNDLE_EXPORTS.items():
            export.add_command(label=spec["label"] + "...", command=lambda value=kind: self.export_design_package(value))
            self.export_indices[kind] = export.index("end")
        export.add_separator()
        export.add_command(label="Inspect reference geometry...", command=self.inspect_reference)

        from . import __version__
        from .session import SCHEMA_VERSION
        menu.add_command(label="About", command=lambda: messagebox.showinfo(
            "About KATANA", f"KATANA {__version__}   /   Project schema {SCHEMA_VERSION}\n"
            "Parametric rotor and propeller CAD\nEngineering studies require independent review.", parent=self.root))

    def _button(self, parent, text, command, key=None, **pack):
        button = ttk.Button(parent, text=text, command=command)
        button.pack(**({"side": "left", "padx": 3} | pack))
        if key:
            self.action_buttons[key] = button
        return button

    def _build_layout(self):
        header = ttk.Frame(self, padding=(12, 6))
        header.pack(fill="x")
        self.brand_label = BrandLabel(header)
        self.brand_label.pack(side="left", padx=(0, 18))
        actions = self.design_actions = ttk.Frame(header)
        actions.pack(side="left")
        self.assembly_actions = ttk.Frame(header)
        self._button(self.assembly_actions, "Discard draft", lambda: self.assembly_editor.cancel())
        ttk.Label(self.assembly_actions, text="Assembly draft   /   Apply to update the blade project",
                  style="Muted.TLabel").pack(side="left", padx=12)
        self._button(actions, "New", self.new_project)
        self._button(actions, "Open", self.open_project)
        self._button(actions, "Save", self.save_project, "save")
        self._button(actions, "Undo", self.undo, "undo")
        self._button(actions, "Redo", self.redo, "redo")
        self._button(actions, "Export STEP", self.export_step, "step", side="right")
        theme = ttk.Combobox(header, textvariable=self.theme_var, values=("Dark", "Light"), state="readonly", width=6)
        theme.pack(side="right", padx=8)
        theme.bind("<<ComboboxSelected>>", lambda _event: self.change_theme())
        ttk.Label(header, text="Theme", style="Muted.TLabel").pack(side="right")
        self.focus_button = ttk.Button(actions, text="Focus", command=self.toggle_focus)
        self.focus_button.pack(side="left", padx=4)
        self.workspace = ttk.Notebook(self)
        self.workspace.pack(fill="both", expand=True, padx=8)
        self.design_tab = ttk.Frame(self.workspace)
        self.plate_tab = ttk.Frame(self.workspace)
        self.rotor_tab = ttk.Frame(self.workspace)
        self.tail_tab = ttk.Frame(self.workspace)
        self.workspace.add(self.design_tab, text="Blade design")
        self.workspace.add(self.plate_tab, text="Swashplate")
        self.workspace.add(self.rotor_tab, text="Rotor assembly")
        self.workspace.add(self.tail_tab, text="Tail rotor")
        self.workspace.bind("<<NotebookTabChanged>>", self._workspace_changed)
        body = self.body = ttk.Panedwindow(self.design_tab, orient="horizontal")
        body.pack(fill="both", expand=True, padx=8)
        rail = ttk.Frame(body, padding=12, width=200)
        center = ttk.Frame(body, width=620)
        inspector = ttk.Frame(body, padding=(8, 4), width=380)
        self.rail, self.inspector = rail, inspector
        body.add(rail, weight=0)
        body.add(center, weight=1)
        body.add(inspector, weight=0)
        ttk.Label(rail, text="PROJECT", style="Section.TLabel").pack(anchor="w", pady=(0, 10))
        ttk.Label(rail, textvariable=self.project_summary, wraplength=174, style="Muted.TLabel").pack(fill="x", pady=(0, 20))
        ttk.Label(rail, text="STARTING GEOMETRY", style="Section.TLabel").pack(anchor="w", pady=(0, 8))
        preset = ttk.Combobox(rail, textvariable=self.preset_var, values=tuple(self.PRESETS), state="readonly", width=21)
        preset.pack(fill="x")
        preset.bind("<<ComboboxSelected>>", self._preset_changed)
        ttk.Label(rail, text="DESIGN TOOLS", style="Section.TLabel").pack(anchor="w", pady=(14, 6))
        for text, action in (("Shape and pitch", self.open_shape_editor),
                             ("Airfoil profiles", self.open_airfoil_editor),
                             ("Planform", self.open_planform_editor),
                             ("Materials and layers", self.open_layup_editor),
                             ("Hub and grips", self.open_hardware_editor),
                             ("CAD and tooling", lambda: self.show_page("exports"))):
            tool = ttk.Button(rail,text=text,command=action)
            tool.pack(fill="x",pady=2)
            if text in ("Airfoil profiles","Planform","Materials and layers"):
                self._conventional.append(tool)
        ttk.Label(rail, text="DISPLAY UNITS", style="Section.TLabel").pack(anchor="w", pady=(14, 6))
        self.unit_selector = ttk.Combobox(rail, textvariable=self.unit_var, values=("mm", "in"), state="readonly", width=10)
        self.unit_selector.pack(fill="x")
        self.unit_selector.bind("<<ComboboxSelected>>", self._units_changed)
        ttk.Label(rail, text="Geometry is stored in millimeters. Analysis uses SI units.",
                  wraplength=174, style="Muted.TLabel").pack(fill="x", pady=(12, 0))
        self.viewport = ModelViewport(center, width=360, height=320)
        viewbar = self.viewport.toolbar(center)
        self.view_var = self.viewport.orientation
        self._button(viewbar, "Solid preview", self.rebuild_solid_preview, "preview", side="right")
        self.viewport.pack(fill="both", expand=True)
        self.fit_summary = tk.StringVar(self)
        self.geometry_note = tk.StringVar(value="Section preview · mounting bores shown as outlines")
        ttk.Label(center, textvariable=self.geometry_note, style="Muted.TLabel", wraplength=490, padding=(8, 4)).pack(fill="x")
        ttk.Label(center, textvariable=self.warning, style="Warning.TLabel", padding=8, wraplength=600).pack(fill="x")
        self.results_frame = ttk.Frame(center, padding=8)
        self.result_summary = tk.StringVar(value="No analysis yet. Set an operating point, then run BEMT.")
        ttk.Label(self.results_frame, textvariable=self.result_summary, wraplength=600).pack(anchor="w")
        self.result_table = ttk.Treeview(self.results_frame, columns=("type", "state", "thrust", "torque"),
                                        show="headings", height=3, selectmode="browse")
        for key, label, width in (("type", "Analysis", 130), ("state", "State", 80), ("thrust", "Thrust (N)", 95), ("torque", "Torque (N m)", 95)):
            self.result_table.heading(key, text=label)
            self.result_table.column(key, width=width, stretch=True)
        self.result_table.bind("<<TreeviewSelect>>", self._result_selected)
        self.loading_plot = tk.Canvas(self.results_frame, background=palette_for(self)["canvas"],
                                      height=100, highlightthickness=0)
        self.loading_plot.bind("<Configure>", lambda _event: self._draw_loading())
        self._plot_result = None
        from .hardware_editor import HardwareEditor
        self.notebook = ttk.Notebook(inspector, style="Inspector.TNotebook")
        self.notebook.pack(fill="both", expand=True)
        self.pages = {}
        for name, label in (("blade", "Blade"), ("hardware", "Hardware"), ("stations", "Stations"),
                            ("operating", "Analysis"), ("exports", "Export")):
            outer = ttk.Frame(self.notebook)
            self.notebook.add(outer, text=label)
            canvas = tk.Canvas(outer, background=palette_for(self)["panel"], highlightthickness=0, width=365)
            canvas.theme_role = "panel"
            scrollbar = ttk.Scrollbar(outer, orient="vertical", command=canvas.yview)
            canvas.configure(yscrollcommand=scrollbar.set)
            scrollbar.pack(side="right", fill="y")
            canvas.pack(side="left", fill="both", expand=True)
            page = ttk.Frame(canvas, padding=10)
            item = canvas.create_window(0, 0, window=page, anchor="nw")
            page.bind("<Configure>", lambda _event, c=canvas: c.configure(scrollregion=c.bbox("all")))
            canvas.bind("<Configure>", lambda event, c=canvas, i=item: c.itemconfigure(i, width=event.width))
            self.pages[name] = page
        self._build_blade_page()
        self.hardware_editor = HardwareEditor(self)
        self.hardware_editor.pack(fill="x")
        self._build_stations_page()
        self._build_operating_page()
        self._build_export_page()
        from .tail_editor import TailEditor
        self.tail_editor = TailEditor(self)
        bottom = ttk.Frame(self, padding=(12, 7))
        bottom.pack(fill="x")
        self.progress = ttk.Progressbar(bottom, mode="indeterminate", length=140)
        self.progress.pack(side="right")
        ttk.Label(bottom, textvariable=self.status).pack(side="left", fill="x", expand=True)

    def _field(self, parent, name, label, mapping=None):
        mapping = self.vars if mapping is None else mapping
        row = ttk.Frame(parent)
        row.pack(fill="x", pady=4)
        ttk.Label(row, text=label).pack(side="left")
        variable = tk.StringVar()
        entry = ttk.Entry(row, textvariable=variable, width=15)
        entry.pack(side="right")
        entry.bind("<Return>", lambda _event: self.apply_inputs())
        variable.trace_add("write", self._draft_changed)
        mapping[name] = variable
        self._inputs[name] = entry
        return entry

    def _build_blade_page(self):
        page = self.pages["blade"]
        tool = ttk.Button(page, text="Materials and layers...", command=self.open_layup_editor)
        self._conventional.append(tool)
        tool.pack(fill="x", pady=3)
        ttk.Button(page, text="Shape and pitch controls...", command=self.open_shape_editor).pack(fill="x", pady=3)
        ttk.Label(page, text="Blade geometry", style="Section.TLabel").pack(anchor="w", pady=(0, 10))
        for key, label in (("name", "Project name"), ("span_mm", "Tip station radius / span"),
                           ("blade_count", "Blade count"), ("hub_radius_mm", "Hub radius"),
                           ("hub_thickness_mm", "Hub thickness"), ("bore_diameter_mm", "Bore diameter"),
                           ("root_bore_offset_mm", "Root bore offset"), ("root_offset_mm", "Assembly root offset"),
                           ("precone_deg", "Precone (degrees)"), ("azimuth_deg", "Rotor azimuth (degrees)"),
                           ("twist_axis_fraction", "Section twist axis / chord")):
            self._field(page, key, label)
        ttk.Button(page, text="Hub and grip hardware", command=self.open_hardware_editor).pack(fill="x", pady=6)
        self._field(page, "root_fillet_mm", "Root fillet radius")
        self._field(page, "shoulder_radius_mm", "Heli shoulder radius (plan view)")
        self.blend_note = tk.StringVar()
        ttk.Label(page, textvariable=self.blend_note, style="Muted.TLabel", wraplength=310).pack(fill="x")
        self.prop_panel = ttk.Frame(page)
        self.prop_panel.pack(fill="x")
        self.prop_fields = ttk.Frame(self.prop_panel)
        ttk.Label(self.prop_fields, text="Propeller hub", style="Section.TLabel").pack(anchor="w", pady=(8, 4))
        for key, label in (("boss_radius_mm", "Upper boss radius"), ("boss_height_mm", "Boss height"),
                           ("bolt_count", "Mount holes (0 or 2-12)"), ("bolt_pcd_mm", "Bolt circle diameter"),
                           ("bolt_diameter_mm", "Mount hole diameter"), ("bolt_phase_deg", "Pattern phase (deg)")):
            self._field(self.prop_fields, key, label)
        self.airfoil_label = tk.StringVar()
        ttk.Label(page, text="Airfoil section", style="Section.TLabel").pack(anchor="w", pady=(22, 6))
        ttk.Label(page, textvariable=self.airfoil_label, style="Muted.TLabel", wraplength=310).pack(fill="x")
        tool = ttk.Button(page, text="Import .dat / coordinate file…", command=self.import_airfoil)
        self._conventional.append(tool)
        tool.pack(fill="x", pady=10)
        ttk.Label(page, text="Helicopter blades are separate bodies. Add optional hardware on the Hardware tab. Root offset and precone apply only to helicopter blades. Lengths use the selected display unit. Twist is in degrees. "
                  "Station positions and thickness ratios are dimensionless.", wraplength=315, style="Muted.TLabel").pack(fill="x", pady=12)
        ttk.Button(page, text="Apply inputs", command=self.apply_inputs).pack(fill="x", pady=4)
        ttk.Button(page, text="Discard pending inputs", command=self.discard_draft).pack(fill="x", pady=4)

    def open_layup_editor(self):
        if self.document.project.loop_spacing_mm:
            self.status.set("Switch off closed loops to edit conventional blade layers.")
            return
        if self.apply_inputs():
            from .layup_editor import LayupEditor
            return LayupEditor(self)

    def open_shape_editor(self):
        if self.apply_inputs():
            from .shape_editor import ShapeEditor
            return ShapeEditor(self)

    def open_polar_editor(self):
        if reason(self.document.project,"airfoil"):
            self.status.set(reason(self.document.project,"airfoil"))
            return
        if self.apply_inputs():
            from .polar_editor import PolarEditor
            return PolarEditor(self)

    def open_hardware_editor(self):
        self.show_page("hardware")
        return self.hardware_editor

    def open_airfoil_editor(self):
        if reason(self.document.project,"airfoil"):
            self.status.set(reason(self.document.project,"airfoil"))
            return
        if self.apply_inputs():
            from .airfoil_editor import AirfoilEditor
            return AirfoilEditor(self)

    def open_planform_editor(self):
        if self.document.project.loop_spacing_mm:
            self.status.set("Use Shape and pitch controls to edit the active toroidal geometry.")
            return
        if self.apply_inputs():
            from .design_editor import PlanformEditor
            return PlanformEditor(self)

    def _build_stations_page(self):
        page = self.pages["stations"]
        ttk.Label(page, text="Spanwise blade definition", style="Section.TLabel").pack(anchor="w", pady=(0, 8))
        tool = ttk.Button(page, text="Edit planform and tip...", command=self.open_planform_editor)
        self._conventional.append(tool)
        tool.pack(fill="x", pady=(0, 8))
        self.station_table = ttk.Treeview(page, columns=self.STATION_FIELDS, show="headings", height=7, selectmode="browse")
        for key, label in zip(self.STATION_FIELDS, ("r/R", "Chord", "t/c", "Twist°", "Sweep", "Height")):
            self.station_table.heading(key, text=label)
            self.station_table.column(key, width=50, minwidth=35, stretch=True)
        self.station_table.pack(fill="x", pady=(0, 8))
        self.station_table.bind("<<TreeviewSelect>>", self._station_selected)
        for key, label in zip(self.STATION_FIELDS, ("Radius fraction r/R", "Chord", "Thickness / chord", "Twist (degrees)", "Sweep offset", "Height offset")):
            self._field(page, key, label, self.station_vars)
        row = ttk.Frame(page)
        row.pack(fill="x", pady=12)
        self._button(row, "Add station", self.add_station)
        self._button(row, "Remove", self.remove_station)
        ttk.Button(page, text="Apply station", command=self.apply_inputs).pack(fill="x")
        ttk.Label(page, text="Select a row to edit. Every station drives both the preview and the exported solid.",
                  wraplength=315, style="Muted.TLabel").pack(fill="x", pady=12)

    def _build_operating_page(self):
        page = self.pages["operating"]
        ttk.Label(page, text="Operating point", style="Section.TLabel").pack(anchor="w", pady=(0, 8))
        for key, label in (("rpm", "Rotor speed (RPM)"), ("collective_deg", "Collective pitch (degrees)"),
                           ("density_kg_m3", "Air density (kg/m³)"), ("axial_velocity_m_s", "Axial velocity (m/s)")):
            self._field(page, key, label, self.operating_vars)
        ttk.Label(page, text="Hover BEMT supports propeller assemblies with zero axial velocity. Helicopter assemblies, including optional hub/grip hardware, are CAD-only. Review assumptions with each result.",
                  wraplength=315, style="Muted.TLabel").pack(fill="x", pady=14)
        tool = ttk.Button(page, text="Aerodynamic polar data...", command=self.open_polar_editor)
        self._conventional.append(tool)
        tool.pack(fill="x", pady=4)
        self._button(page, "Run BEMT", self.run_bemt, "bemt", side="top", fill="x", pady=4)
        ttk.Button(page, text="Import CFD result…", command=self.import_cfd).pack(fill="x", pady=4)
        ttk.Button(page, text="Compare latest BEMT / CFD", command=self.compare_results).pack(fill="x", pady=4)
        self.analysis_note = tk.StringVar()
        ttk.Label(page, textvariable=self.analysis_note, wraplength=310, style="Muted.TLabel").pack(fill="x")
        self._button(page, "Cancel running job", self.cancel_job, "cancel", side="top", fill="x", pady=4)
        self.analysis_details = tk.Text(page, height=14, width=38, wrap="word", background=palette_for(self)["field"],
                                        foreground=palette_for(self)["foreground"], relief="flat", padx=8, pady=8)
        self.analysis_details.pack(fill="both", expand=True, pady=12)
        self.analysis_details.configure(state="disabled")

    def _build_export_page(self):
        page = self.pages["exports"]
        ttk.Label(page, text="CAD & manufacturing exports", style="Section.TLabel").pack(anchor="w", pady=(0, 12))
        ttk.Label(page, text="STEP solid", style="Section.TLabel").pack(anchor="w")
        ttk.Label(page, text="Build and reimport the solid before publishing the STEP file. Coordinates are in millimeters.",
                  wraplength=315, style="Muted.TLabel").pack(fill="x", pady=8)
        self._button(page, "Export project STEP...", self.export_step, "step_page", side="top", fill="x", pady=4)
        self._button(page, "Export one blade STEP...", lambda: self.export_step(blade_only=True),
                     "blade_step", side="top", fill="x", pady=4)
        ttk.Label(page, text="One blade keeps collective at the local root. It excludes hardware, "
                  "radial offset, azimuth and precone.", wraplength=315,
                  style="Muted.TLabel").pack(fill="x", pady=3)
        ttk.Separator(page).pack(fill="x", pady=16)
        ttk.Label(page, text="Design packages", style="Section.TLabel").pack(anchor="w")
        self.design_package_var = tk.StringVar(value=next(iter(BUNDLE_EXPORTS.values()))["label"])
        ttk.Combobox(page, textvariable=self.design_package_var, state="readonly",
                     values=tuple(spec["label"] for spec in BUNDLE_EXPORTS.values())).pack(fill="x", pady=6)
        self.design_package_var.trace_add("write", lambda *_: self._update_package_scope())
        self.package_scope = tk.StringVar(self)
        ttk.Label(page, textvariable=self.package_scope, style="Muted.TLabel", wraplength=315).pack(fill="x")
        self._button(page, "Create selected package...", self.export_selected_design_package,
                     "design_package", side="top", fill="x", pady=4)
        self._button(page, "Inspect reference geometry...", self.inspect_reference,
                     "reference", side="top", fill="x", pady=4)
        ttk.Separator(page).pack(fill="x", pady=12)
        ttk.Label(page, text="CFD handoff", style="Section.TLabel").pack(anchor="w")
        ttk.Label(page, text="Capture the geometry, operating point and revision for an external CFD workflow. A handoff is not a completed CFD solve.",
                  wraplength=315, style="Muted.TLabel").pack(fill="x", pady=8)
        self._button(page, "Create CFD handoff…", self.export_cfd, "cfd", side="top", fill="x", pady=4)
        ttk.Separator(page).pack(fill="x", pady=16)
        self._button(page, "Export station CSV…", self.export_stations, "csv", side="top", fill="x", pady=4)
        self.export_details = tk.StringVar(value="No export in this session.")
        ttk.Label(page, textvariable=self.export_details, wraplength=315, style="Muted.TLabel").pack(fill="x", pady=16)

    def _bind_shortcuts(self):
        for key, callback in (("<Control-n>", self.new_project), ("<Control-o>", self.open_project),
                              ("<Control-s>", self.save_project), ("<Control-z>", self.undo),
                              ("<Control-y>", self.redo), ("<Control-Shift-S>", lambda: self.save_project(save_as=True))):
            self.root.bind(key, lambda _event, action=callback: self._shortcut(action))
        self.root.bind("<F11>", lambda _: self.toggle_focus())

    def _shortcut(self, action):
        if self.workspace.select() == str(self.tail_tab) and not is_tail(self.document.project):
            if action == self.open_project:
                action()
            else:
                self.status.set("Start or open a tail rotor project to edit this preview.")
        elif self.workspace.select() in (str(self.design_tab), str(self.tail_tab)):
            action()
        elif action == self.save_project and self.workspace.select() == str(self.plate_tab):
            self.assembly_editor.save_plate()
        else:
            self.status.set("Apply the assembly or switch to Blade design for project actions.")
        return "break"

    def _display(self, value, length=False):
        value = value / 25.4 if length and self.document.project.display_units == "in" else value
        return f"{value:.12g}"

    def _number(self, raw, length=False):
        value = float(raw)
        if not math.isfinite(value):
            raise ValueError("Enter finite numeric values.")
        return value * 25.4 if length and self.document.project.display_units == "in" else value

    def _parse_or_original(self, raw, original, length=False):
        # Unedited display text must not round canonical model coordinates.
        return original if raw == self._display(original, length) else self._number(raw, length)

    def _sync_fields(self):
        self._updating = True
        try:
            project = self.document.project
            for key, variable in self.vars.items():
                value = getattr(project, key)
                variable.set(value if key == "name" else self._display(value, key in self.LENGTH_FIELDS))
            for key, variable in self.operating_vars.items():
                variable.set(self._display(getattr(self.document.operating_point, key)))
            closed = bool(project.loop_spacing_mm)
            for key,entry in self._inputs.items():
                dormant = key in {"chord_mm","sweep_mm","dihedral_mm","twist_axis_fraction",
                                   "root_bore_offset_mm","root_offset_mm","precone_deg","root_fillet_mm",
                                   "shoulder_radius_mm","boss_height_mm","boss_radius_mm","bolt_count",
                                   "bolt_pcd_mm","bolt_diameter_mm","bolt_phase_deg"}
                dormant |= key=="thickness_ratio" and bool(project.outbound_ratio and project.return_ratio)
                entry.configure(state="disabled" if closed and dormant else "normal")
            for button in self._conventional:
                button.configure(state="disabled" if closed else "normal")
            for label in ("Materials and layers...","Import airfoil coordinates…"):
                self.design_menu.entryconfigure(label,state="disabled" if closed else "normal")
            self.hardware_editor.sync(project)
            self.tail_editor.sync(project)
            self.unit_var.set(project.display_units)
            if project.family == "fpv-tri-blade":
                self.prop_fields.pack(fill="x")
                self.blend_note.set("Closed loops active. Edit in Shape and pitch controls." if project.loop_spacing_mm else
                                    "Blends the blade into the hub. Start with a ruled loft. Check Solid preview and STEP.")
            else:
                self.prop_fields.pack_forget()
                self.blend_note.set("Rounds both root bore rims. Try C1 or C2 for smoother blends. Check STEP.")
            # This is a new-project action, not a persistent geometry-family field.
            self.preset_var.set(self.PRESET_PROMPT)
            self.airfoil_label.set(f"{len(project.airfoil_sections)} spanwise airfoil keyframes" if project.airfoil_sections else f"{project.airfoil.name} - {len(project.airfoil.coordinates)} coordinates")
            if closed:
                self.airfoil_label.set(f"Closed loops use {project.loop_profile} sections. Conventional settings are retained.")
            self._selected_station = min(self._selected_station, len(project.stations) - 1)
            self._refresh_station_table()
            self._sync_station_fields()
        finally:
            self._updating = False
        self._draft_dirty = False
        self._draft_error = ""
        self.warning.set("")

    def _refresh_station_table(self):
        p = self.document.project
        display = self.STATION_FIELDS
        if p.loop_spacing_mm:
            display = ("radius_fraction","twist_deg") if p.outbound_ratio and p.return_ratio else (
                "radius_fraction","thickness_ratio","twist_deg")
        self.station_table.configure(displaycolumns=display)
        self.station_table.delete(*self.station_table.get_children())
        for index, station in enumerate(self.document.project.stations):
            self.station_table.insert("", "end", iid=str(index), values=[
                self._display(getattr(station, key), key in self.STATION_LENGTHS) for key in self.STATION_FIELDS])
        if self.document.project.stations:
            self.station_table.selection_set(str(self._selected_station))

    def _sync_station_fields(self):
        station = self.document.project.stations[self._selected_station]
        for key, variable in self.station_vars.items():
            variable.set(self._display(getattr(station, key), key in self.STATION_LENGTHS))

    def _draft_changed(self, *_):
        if self._updating or self._closed:
            return
        self._draft_dirty = True
        self._clear_fit()
        self._draft_error = ""
        self.warning.set("Pending edits — showing the last accepted geometry.")
        if self._edit_timer:
            self.after_cancel(self._edit_timer)
        self._edit_timer = self.after(500, self.apply_inputs)
        self._update_state()

    def apply_inputs(self):
        from .model import Station, OperatingPoint
        if self._edit_timer:
            self.after_cancel(self._edit_timer)
            self._edit_timer = None
        if not self._draft_dirty:
            return True
        try:
            values = {key: self._parse_or_original(variable.get(), getattr(self.document.project, key), key in self.LENGTH_FIELDS)
                      for key, variable in self.vars.items() if key not in ("name", "blade_count")}
            try:
                count = self._number(self.vars["blade_count"].get())
            except ValueError as exc:
                raise ValueError("Enter a whole number for blade count.") from exc
            if not count.is_integer():
                raise ValueError("Blade count must be a whole number.")
            values["blade_count"] = int(count)
            if not float(values["bolt_count"]).is_integer():
                raise ValueError("Mount hole count must be a whole number.")
            values["bolt_count"] = int(values["bolt_count"])
            values["name"] = self.vars["name"].get()
            stations = list(self.document.project.stations)
            previous_station = stations[self._selected_station]
            stations[self._selected_station] = Station(**{key: self._parse_or_original(variable.get(), getattr(previous_station, key), key in self.STATION_LENGTHS)
                                                           for key, variable in self.station_vars.items()})
            values["hardware"] = self.hardware_editor.candidate(self.document.project)
            count_changed = is_tail(self.document.project) and values["blade_count"] != self.document.project.blade_count
            if is_tail(self.document.project):
                values["swashplate"] = self.tail_editor.candidate(self.document.project, values["blade_count"])
            candidate = replace(self.document.project, **values, stations=tuple(stations))
            operating = OperatingPoint(**{key: self._parse_or_original(variable.get(), getattr(self.document.operating_point, key))
                                           for key, variable in self.operating_vars.items()})
            # Build the preview before publishing a new accepted state.
            from .geometry import preview_geometry
            preview_geometry(candidate,operating)
            self.document.apply(project=candidate, operating_point=operating)
        except (ValueError, TypeError, OverflowError, RuntimeError) as exc:
            self._draft_error = str(exc)
            self.warning.set(f"{exc} Showing the last accepted geometry; save and export are paused.")
            self.status.set("Correct the pending inputs or discard pending edits.")
            self._update_state()
            return False
        self._draft_dirty = False
        self._draft_error = ""
        self.warning.set("")
        self._updating = True
        try:
            self._refresh_station_table()
            if count_changed:
                self.tail_editor.values["pitch_phase_deg"].set(self._display(candidate.swashplate.plate.pitch_phase_deg))
        finally:
            self._updating = False
        self.refresh_preview(fit=count_changed)
        self.status.set("Design updated")
        self._update_state()
        return True

    def discard_draft(self):
        if self._edit_timer:
            self.after_cancel(self._edit_timer)
            self._edit_timer = None
        self._sync_fields()
        self._update_state()

    def _clear_fit(self):
        self.hardware_editor.show_fit()
        self.fit_summary.set("Use Solid preview to check bores and clearances.")

    def _show_fit(self, stats):
        fit = stats.get("root_fit")
        if not fit or self._draft_dirty or stats.get("cad_pose_hash") != cad_pose_hash(
                self.document.project, self.document.operating_point):
            return
        self.fit_summary.set(self.hardware_editor.show_fit(fit))

    def inspect_components(self):
        if not self.apply_inputs():
            return
        from .inspection import inspect
        if self._inspection and self._inspection["stats"].get("cad_pose_hash") == cad_pose_hash(
                self.document.project,self.document.operating_point):
            return inspect(self,self._inspection)
        if self.jobs.busy:
            self.status.set("Wait for the active job before requesting component inspection.")
        elif self.rebuild_solid_preview():
            self._inspection_id = next(reversed(self._job_sources))

    def linkage_motion(self):
        if self.apply_inputs():
            from .study_view import motion_view
            return motion_view(self)

    def check_returned_mold(self):
        if self.jobs.busy:
            self.status.set("Wait for the running job or cancel it before checking a mold.")
            return
        source = filedialog.askdirectory(parent=self.root,title="Original finished-surface mold study",mustexist=True)
        if not source:
            return
        returned = filedialog.askdirectory(parent=self.root,title="Returned study-lower, study-upper and study-core STEP files",mustexist=True)
        if not returned:
            return
        variation = simpledialog.askfloat("Machining variation","Maximum deviation per mating face (mm)",
                                          minvalue=0.,maxvalue=1.,parent=self.root)
        if variation is None:
            return
        drift = simpledialog.askfloat("STEP comparison","Maximum dimensional drift (mm)",
                                      initialvalue=.001,minvalue=.00001,maxvalue=.1,parent=self.root)
        if drift is not None:
            options = dict(source=source,returned=returned,surface_mm=variation,exchange_mm=drift)
            if self._submit("verify-mold",options=options):
                self.status.set("Checking returned mold parts, guides and withdrawal...")

    def open_study(self):
        from .study_view import open_study
        return open_study(self)

    def review_latest(self):
        from .study_view import open_study
        return open_study(self,self._last_study)

    def refresh_preview(self, fit=False):
        self._inspection = None
        self._clear_fit()
        from .geometry import preview_geometry
        geometry = preview_geometry(self.document.project,self.document.operating_point)
        self.viewport.units = self.document.project.display_units
        self.viewport.set_geometry(geometry.vertices, geometry.edges, geometry.faces, fit=fit)
        if self.workspace.select() == str(self.tail_tab):
            self.tail_editor.refresh(geometry, fit)
        elif fit:
            self.tail_editor.fitted_count = None
        self._geometry_summary("Section preview", geometry.vertices)
        self.geometry_note.set(self.geometry_note.get()+"    /    Use Solid preview for cuts")

    def _geometry_summary(self, source, vertices):
        units = self.document.project.display_units
        dims = [max(axis)-min(axis) for axis in zip(*vertices)]
        lengths = "   ".join(f"{axis} {value/(25.4 if units == 'in' else 1):.3f}"
                             for axis,value in zip("XYZ", dims))
        self.geometry_note.set(f"{source}    /    {lengths} {units}")

    def _quality_summary(self, stats):
        units = self.document.project.display_units
        lines = []
        tip = stats.get("tip_comparison")
        if tip:
            peak = tip["worst"]["peak_per_mm"]
            curvature = (peak["peak_per_mm"]*(25.4 if units=="in" else 1)) if peak else None
            lines.append(f"Tip transfer {tip['status']}    {tip['matched']} matched    {tip['unresolved']} unresolved"
                         + (f"    Peak curvature {curvature:.4g}/{units}" if peak else ""))
            if tip["flags"]:
                lines.append("Inspect tip    "+", ".join(tip["flags"]))
        if stats.get("loop_openings"):
            value = stats["loop_openings"]["minimum_arm_opening_mm"]
            lines.append(f"Smallest sampled arm opening {self._display(value, True)} {units} at mid-plane")
            if "verified_passage_mm" in stats["loop_openings"]:
                gap = stats["loop_openings"]["verified_passage_mm"]
                lines.append(f"Verified full-depth straight passage {self._display(gap,True)} {units}")
            bend = stats["loop_openings"].get("smallest_sampled_bend")
            if bend:
                gap = stats["loop_openings"]["verified_bend_passage_mm"]
                lines.append(f"Loop {bend['loop']} narrowest sampled bend {self._display(bend['opening_mm'],True)} "
                             f"{units} at radius {self._display(bend['radius_mm'],True)} {units}")
                lines.append(f"Verified passage through 99% of bend {self._display(gap,True)} {units}")
        root = stats.get("root_surface", {})
        for key, label in (("root_strip","Root strip"), ("bore_rim","Bore rim")):
            joint = root.get(key)
            if not joint:
                continue
            if joint["samples"]:
                angle = joint["worst_angle"]["tangent_break_deg"]
                jump = joint["worst_curvature"]["curvature_jump_per_mm"]
                if units == "in":
                    jump *= 25.4
                lines.append(f"{label} · sampled tangent change {angle:.4f}° · curvature change {jump:.4g}/{units}")
            else:
                lines.append(label+" · no usable seam samples")
        for phase,report in (("Source",root),("STEP",stats.get("step_surface",{}))):
            details = []
            for seam in ("shoulder_trim","root_cap","tip_cap","span_edges"):
                worst = report.get(seam,{}).get("worst_angle")
                if worst:
                    details.append(f"{seam.replace('_',' ')} {worst['tangent_break_deg']:.2f}°")
            if details:
                lines.append(phase+" edge angles   "+", ".join(details))
            if phase=="STEP" and report.get("unresolved_samples"):
                lines.append(f"STEP unresolved samples {report['unresolved_samples']}")
        if root.get("unresolved_samples"):
            lines.append(f"{root['unresolved_samples']} unresolved samples")
        return "\n".join(lines)

    def _update_state(self):
        valid = not self._draft_dirty and not self._draft_error
        available = valid and not self.jobs.busy
        for key in ("step", "step_page", "bemt", "cfd", "csv", "preview", "design_package", "reference"):
            self.action_buttons[key].configure(state="normal" if available else "disabled")
        self.action_buttons["fit_check"].configure(
            state="normal" if available and self.document.project.hardware else "disabled")
        self.action_buttons["blade_step"].configure(
            state="normal" if available and self.document.project.family == "rc-heli-blade" else "disabled")
        self._update_package_scope()
        project = self.document.project
        self.analysis_note.set(reason(project, "bemt"))
        if self.analysis_note.get():
            self.action_buttons["bemt"].configure(state="disabled")
        for kind, index in self.export_indices.items():
            self.export_menu.entryconfigure(index,state="disabled" if reason(project, kind) else "normal")
        self.action_buttons["csv"].configure(text="Export loop sections CSV..." if project.loop_spacing_mm else "Export station CSV.")
        self.export_menu.entryconfigure(2,label="Loop sections CSV..." if project.loop_spacing_mm else "Station CSV.")
        self.action_buttons["save"].configure(state="normal" if valid else "disabled")
        self.action_buttons["undo"].configure(state="normal" if self.document.can_undo or self._draft_dirty else "disabled")
        self.action_buttons["redo"].configure(state="normal" if self.document.can_redo and not self._draft_dirty else "disabled")
        self.action_buttons["cancel"].configure(state="normal" if self.jobs.busy else "disabled")
        self.unit_selector.configure(state="readonly" if valid else "disabled")
        self.tail_editor.update_state(valid, available)
        project = self.document.project
        self.project_summary.set(f"{project.name}\n{len(project.stations)} stations · {project.blade_count} blade(s)\n"
                                 f"{self._display(project.span_mm, True)} {project.display_units} span / radius"
                                 + (f"\nSwashplate  {project.swashplate.plate.name[:24]}" if project.swashplate else ""))
        dirty = self.document.dirty or self._draft_dirty
        self.root.title(f"{'* ' if dirty else ''}{project.name} — KATANA")
        self._refresh_results()

    def _station_selected(self, _event=None):
        if self._updating:
            return
        selection = self.station_table.selection()
        if not selection:
            return
        selected = int(selection[0])
        if selected == self._selected_station:
            return
        if self._draft_dirty and not self.apply_inputs():
            self.station_table.selection_set(str(self._selected_station))
            return
        self._selected_station = selected
        self._updating = True
        try:
            self.station_table.selection_set(str(selected))
            self._sync_station_fields()
        finally:
            self._updating = False

    def add_station(self):
        if not self.apply_inputs():
            return
        from .model import Station
        stations = list(self.document.project.stations)
        index = min(self._selected_station, len(stations) - 2)
        a, b = stations[index:index + 2]
        station = Station(**{key: (getattr(a, key) + getattr(b, key)) / 2 for key in self.STATION_FIELDS})
        stations.insert(index + 1, station)
        try:
            self._change_project(replace(self.document.project, stations=tuple(stations)), station_index=index + 1)
        except (ValueError, RuntimeError) as exc:
            self.status.set(str(exc))

    def remove_station(self):
        if not self.apply_inputs():
            return
        if len(self.document.project.stations) <= 2:
            self.status.set("At least two blade stations are required.")
            return
        stations = list(self.document.project.stations)
        del stations[self._selected_station]
        try:
            self._change_project(replace(self.document.project, stations=tuple(stations)))
        except ValueError as exc:
            self.status.set(str(exc))

    def _change_project(self, project, station_index=None):
        from .geometry import preview_geometry
        preview_geometry(project, self.document.operating_point)
        self.document.apply(project=project)
        if station_index is not None:
            self._selected_station = station_index
        self._sync_fields()
        self.refresh_preview()
        self._update_state()

    def _units_changed(self, _event=None):
        if self._updating:
            return
        if self._draft_dirty:
            self.unit_var.set(self.document.project.display_units)
            return
        self._change_project(replace(self.document.project, display_units=self.unit_var.get()))

    def _preset_changed(self, _event=None):
        if self._updating:
            return
        self.new_project(self.PRESETS[self.preset_var.get()])

    def active_view(self):
        if self.workspace.select() == str(self.tail_tab):
            return self.tail_editor.viewport
        if self.assembly_editor and self.workspace.select() != str(self.design_tab):
            return self.assembly_editor.viewport
        return self.viewport

    def toggle_focus(self):
        if self.workspace.select() != str(self.design_tab):
            return
        if len(self.body.panes()) == 1:
            self.body.insert(0, self.rail, weight=0)
            self.body.add(self.inspector, weight=0)
            if self.document.results:
                self.results_frame.pack(fill="x")
            self.focus_button.configure(text="Focus")
        else:
            self.results_frame.pack_forget()
            self.body.forget(self.inspector)
            self.body.forget(self.rail)
            self.focus_button.configure(text="Show panels")

    def _select_project_workspace(self):
        tail = is_tail(self.document.project)
        for page in (self.plate_tab, self.rotor_tab):
            self.workspace.tab(page, state="disabled" if tail else "normal")
        self._active_page = None
        self.workspace.select(self.tail_tab if tail else self.design_tab)
        self._workspace_changed()

    def _workspace_changed(self, _event=None):
        if self._closed:
            return
        selected = self.workspace.select()
        if selected == self._active_page:
            return
        assembly = selected in (str(self.plate_tab), str(self.rotor_tab))
        tail = selected == str(self.tail_tab)
        starter = tail and not is_tail(self.document.project)
        if tail:
            # Keep invalid slider fields reachable after a trip to Blade design.
            if starter and not self.apply_inputs():
                self.workspace.select(self.design_tab)
                return
            self.tail_editor.refresh()
        if assembly:
            if not self.apply_inputs():
                self.workspace.select(self.design_tab)
                return
            editor = self.assembly_editor
            if editor and editor.original != self.document.project:
                if not editor.discard(True):
                    self.workspace.select(self.design_tab)
                    return
                editor.destroy(restore=False)
            if self.assembly_editor is None:
                from .swashplate_editor import SwashplateEditor
                self.assembly_editor = SwashplateEditor(self)
            else:
                self.assembly_editor.refresh()
        self._active_page = selected
        self.design_actions.pack_forget()
        self.assembly_actions.pack_forget()
        if not starter:
            (self.assembly_actions if assembly else self.design_actions).pack(side="left")
        self.focus_button.configure(state="disabled" if tail else "normal")
        state = "disabled" if assembly or starter else "normal"
        for label in ("Design", "Export"):
            self.menu.entryconfigure(label, state=state)
        for index in range(4):
            self.project_menu.entryconfigure(index, state=state)
        if starter:
            self.project_menu.entryconfigure(1, state="normal")

    def show_page(self, name):
        if name == "tail":
            self.workspace.select(self.tail_tab)
            self._workspace_changed()
            return self.tail_editor if self.workspace.select() == str(self.tail_tab) else None
        if name in ("swashplate", "rotor"):
            if is_tail(self.document.project):
                editor = self.show_page("tail")
                if editor:
                    editor.tabs.select(editor.control)
                return editor
            self.workspace.select(self.plate_tab if name == "swashplate" else self.rotor_tab)
            self._workspace_changed()
            return self.assembly_editor if self.workspace.select() != str(self.design_tab) else None
        self.workspace.select(self.design_tab)
        self._workspace_changed()
        if len(self.body.panes()) == 1:
            self.toggle_focus()
        page = "operating" if name == "results" else name
        self.notebook.select(list(self.pages).index(page))

    def undo(self):
        if self._draft_dirty:
            self.discard_draft()
            return
        if self.document.undo():
            self._sync_fields()
            self.refresh_preview()
            self._update_state()

    def redo(self):
        if self._draft_dirty:
            return
        if self.document.redo():
            self._sync_fields()
            self.refresh_preview()
            self._update_state()

    def _confirm_discard(self):
        if self.assembly_editor and not self.assembly_editor.discard(True):
            return False
        if not (self.document.dirty or self._draft_dirty):
            return True
        answer = messagebox.askyesnocancel("Unsaved design", "Save your changes before continuing?", parent=self.root)
        if answer is None:
            return False
        if answer:
            return self.save_project()
        self.document.remove_recovery()
        return True

    def new_project(self, preset="rc-heli-blade"):
        from .model import Project
        from .session import Document
        if self.jobs.busy:
            self.status.set("Wait for the current job or cancel it before opening a different project.")
            self.preset_var.set(self.PRESET_PROMPT)
            return False
        if not self._confirm_discard():
            self.preset_var.set(self.PRESET_PROMPT)
            return False
        if self.assembly_editor:
            self.assembly_editor.destroy()
        self.document = Document(Project.default(preset))
        self._selected_station = 0
        self.discard_draft()
        self.refresh_preview(fit=True)
        self._select_project_workspace()
        self.status.set("New project")
        return True

    def open_project(self, path=None):
        from .session import Document
        if self.jobs.busy:
            self.status.set("Wait for the current job or cancel it before opening a different project.")
            return False
        if not self._confirm_discard():
            return False
        path = path or filedialog.askopenfilename(parent=self.root, title="Open Katana project", filetypes=[("Katana project", "*.katana *.katana.json"), ("JSON", "*.json"), ("All files", "*.*")])
        if not path:
            return False
        try:
            document = Document.open(path)
            from .geometry import preview_geometry
            preview_geometry(document.project, document.operating_point)
        except (OSError, ValueError, TypeError, RuntimeError) as exc:
            messagebox.showerror("Could not open project", str(exc), parent=self.root)
            return False
        if self.assembly_editor:
            self.assembly_editor.destroy()
        self.document = document
        self._selected_station = 0
        self.discard_draft()
        self.refresh_preview(fit=True)
        self._select_project_workspace()
        self.status.set(f"Opened {Path(path).name}")
        return True

    def save_project(self, path=None, save_as=False):
        if not self.apply_inputs():
            return False
        from .session import SCHEMA_VERSION
        doc = self.document
        upgrading = doc.source_schema < SCHEMA_VERSION
        if upgrading and doc.path and not save_as and (path is None or Path(path).resolve() == doc.path):
            if not messagebox.askokcancel("Save an upgraded copy",
                    f"This is a schema {doc.source_schema} project. This build saves schema {SCHEMA_VERSION}. "
                    "Choose a new filename to keep the original readable by older builds.", parent=self.root):
                return False
            path,save_as = None,True
        if path is None and (save_as or self.document.path is None):
            path = filedialog.asksaveasfilename(parent=self.root, title="Save Katana project", defaultextension=".katana",
                                              initialfile=f"{self._safe_name()}.katana", filetypes=[("Katana project", "*.katana")])
            if not path:
                return False
        if upgrading and doc.path and Path(path).resolve() == doc.path:
            self.status.set("Choose a different filename for an upgraded copy.")
            return False
        try:
            self.document.save(path)
        except (OSError, ValueError) as exc:
            messagebox.showerror("Could not save project", str(exc), parent=self.root)
            return False
        self.status.set(f"Saved {Path(self.document.path).name}")
        self._update_state()
        return True

    def import_airfoil(self, path=None):
        if reason(self.document.project,"airfoil"):
            self.status.set(reason(self.document.project,"airfoil"))
            return
        from .model import import_airfoil
        if not self.apply_inputs():
            return False
        path = path or filedialog.askopenfilename(parent=self.root, title="Import airfoil coordinates", filetypes=[("Airfoil coordinates", "*.dat *.txt *.csv"), ("All files", "*.*")])
        if not path:
            return False
        try:
            airfoil = import_airfoil(path)
            if self.document.project.airfoil_sections and not messagebox.askyesno(
                    "Replace spanwise airfoils?",
                    "Use this imported airfoil across the whole blade? This replaces the spanwise airfoil definitions and can be undone.\n\n"
                    "To change one section, use Spanwise airfoils and camber.", parent=self.root):
                return False
            self._change_project(replace(self.document.project, airfoil=airfoil, airfoil_sections=()))
        except (OSError, ValueError, RuntimeError) as exc:
            messagebox.showerror("Could not import airfoil", str(exc), parent=self.root)
            return False
        self.status.set(f"Imported {Path(path).name}")
        return True

    def _safe_name(self):
        name = "".join(character if character.isalnum() or character in "-_" else "_" for character in self.document.project.name)
        name = name.strip("_")[:80] or "katana"
        reserved = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}
        return f"katana_{name}" if name.upper() in reserved else name

    def _submit(self, kind, output=None, overwrite=False, options=None, source=None, units=None, project=None):
        if self.jobs.busy or (kind!="verify-mold" and not self.apply_inputs()):
            return False
        if project is None:
            project = self.document.project
        try:
            identifier = self.jobs.submit(kind, project, operating_point=self.document.operating_point,
                                          output=output, overwrite=overwrite, options=options,
                                          source=source, units=units)
            if kind in ("preview", "reference"):
                revision = cad_pose_hash(project, self.document.operating_point)
            else:
                revision = (options if kind == "plate-step" else project).geometry_hash()
            self._job_sources[identifier] = revision
        except (ValueError, OSError, RuntimeError) as exc:
            messagebox.showerror("Job could not start", str(exc), parent=self.root)
            return False
        self.status.set({"plate-step": "Building and checking swashplate STEP.",
                         "step": "Building and checking STEP…", "bemt": "Running BEMT…",
                         "cfd": "Preparing CFD handoff…", "preview": "Building solid preview…"}.get(kind, "Preparing design package..."))
        self.progress.start(12)
        if kind == "reference":
            self.status.set("Inspecting reference geometry...")
        self._update_state()
        return True

    def run_bemt(self):
        self.show_page("operating")
        if reason(self.document.project,"bemt"):
            self.status.set(reason(self.document.project,"bemt"))
            return False
        return self._submit("bemt")

    def rebuild_solid_preview(self):
        return self._submit("preview")

    def export_step(self, path=None, *, blade_only=False):
        if not self.apply_inputs() or self.jobs.busy:
            return False
        project = self.document.project
        if blade_only:
            if project.family != "rc-heli-blade":
                return False
            project = project.local_blade()
        filename = self._safe_name() + ("_blade.step" if blade_only else ".step")
        path = path or filedialog.asksaveasfilename(parent=self.root, title="Export STEP solid", initialfile=filename,
                                                  defaultextension=".step", filetypes=[("STEP solid", "*.step *.stp")])
        if not path:
            return False
        # Tk's save dialog already asks before replacement; workers write atomically.
        return self._submit("step", output=str(path), overwrite=Path(path).exists(), project=project)

    def export_cfd(self, directory=None):
        from datetime import datetime
        if not self.apply_inputs() or self.jobs.busy:
            return False
        if directory is None:
            parent = filedialog.askdirectory(parent=self.root, title="Choose CFD handoff destination")
            if not parent:
                return False
            directory = Path(parent) / f"{self._safe_name()}_cfd_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        return self._submit("cfd", output=str(directory))

    def export_stations(self, path=None):
        import csv
        import io
        from .session import atomic_write
        if not self.apply_inputs():
            return False
        path = path or filedialog.asksaveasfilename(parent=self.root, title="Export blade stations", defaultextension=".csv",
                                                   initialfile=f"{self._safe_name()}_stations.csv", filetypes=[("CSV", "*.csv")])
        if not path:
            return False
        try:
            stream = io.StringIO(newline="")
            writer = csv.writer(stream)
            if self.document.project.loop_spacing_mm:
                from .toroidal import write_loop_csv
                write_loop_csv(writer, self.document.project, self.document.operating_point.collective_deg)
                atomic_write(path, stream.getvalue().encode("utf-8"))
                self.export_details.set(f"Loop sections saved to {path}\nLocal arm and bend geometry, mm. Collective included.")
                self.status.set("Loop sections exported")
                return True
            writer.writerow(("radius_fraction", "radius_mm", "chord_mm", "thickness_ratio", "twist_deg", "sweep_mm", "dihedral_mm"))
            from .planform import effective_stations
            for station in effective_stations(self.document.project):
                writer.writerow((station.radius_fraction, station.radius_fraction * self.document.project.span_mm,
                                 station.chord_mm, station.thickness_ratio, station.twist_deg, station.sweep_mm, station.dihedral_mm))
            atomic_write(path, stream.getvalue().encode("utf-8"))
        except OSError as exc:
            messagebox.showerror("Could not export stations", str(exc), parent=self.root)
            return False
        self.export_details.set(f"Station data saved to {path}\nLengths: mm; angles: degrees. Generated construction stations; collective/assembly pose is in STEP.")
        self.status.set("Station CSV exported")
        return True

    def cancel_job(self):
        self.jobs.cancel()
        self.status.set("Cancellation requested")

    def _package_kind(self):
        return next(name for name, spec in BUNDLE_EXPORTS.items() if spec["label"] == self.design_package_var.get())

    def _uses_local_blade(self, kind):
        project = self.document.project
        return kind in BLADE_PACKAGES and project.family == "rc-heli-blade" and project.blade_count > 1

    def _update_package_scope(self):
        kind = self._package_kind()
        local = self._uses_local_blade(kind)
        why = reason(self.document.project,kind)
        self.package_scope.set(why or ("One blade at the local root, including its materials and collective." if local else ""))
        enabled = not (why or self.jobs.busy or self._draft_dirty or self._draft_error)
        self.action_buttons["design_package"].configure(state="normal" if enabled else "disabled")
        self.action_buttons["design_package"].configure(
            text="Create one-blade package..." if local else "Create selected package...")

    def export_selected_design_package(self):
        return self.export_design_package(self._package_kind())

    def export_design_package(self, kind, directory=None, options=None):
        from datetime import datetime
        if not self.apply_inputs() or self.jobs.busy:
            return False
        why = reason(self.document.project, kind)
        if why:
            self.status.set(why)
            return False
        option_slot = "_tool_"+kind
        if kind == "mold-sweep" and is_tail(self.document.project):
            option_slot += "_tail"
        if kind in TOOL_PACKAGES and options is None:
            from .tooling import initial_options
            if kind == "toroidal" and self.document.project.loop_spacing_mm:
                from .tooling import ToolOptions
                p = self.document.project
                options = ToolOptions(loop_spacing_mm=p.loop_spacing_mm,loop_chord_mm=p.loop_chord_mm)
            defaults = options or getattr(self, option_slot, None) or initial_options(kind,self.document.project)
            options = ToolDialog(self.root, self.document.project.display_units, kind, defaults).result
            if options is None:
                return False
        if kind == "manufacturing" and options is None:
            options = ManufacturingOptionsDialog(self.root, self.document.project.display_units,
                                                 getattr(self, "_manufacturing_options", None)).result
            if options is None:
                return False
        if directory is None:
            parent = filedialog.askdirectory(parent=self.root, title="Choose " + BUNDLE_EXPORTS[kind]["label"] + " destination")
            if not parent:
                return False
            directory = Path(parent) / f"{self._safe_name()}_{kind}_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}"
        project = self.document.project.local_blade() if self._uses_local_blade(kind) else self.document.project
        submitted = self._submit(kind, output=str(directory), options=options, project=project)
        if submitted and kind in TOOL_PACKAGES:
            setattr(self, option_slot, options)
        if submitted and kind == "manufacturing":
            self._manufacturing_options = options
        return submitted

    def inspect_reference(self, source=None, units=None):
        if not self.apply_inputs() or self.jobs.busy:
            return False
        if source is None:
            from .reference_inspector import choose_reference_request
            request = choose_reference_request(self.root, self.document.project)
            if request is None:
                return False
            source, units = request["source"], request["units"]
        return self._submit("reference", source=source, units=units)

    def _poll_jobs(self):
        if self._closed:
            return
        try:
            for event in self.jobs.poll():
                status = event.get("status")
                if status == "completed":
                    result = event.get("result", {})
                    if event.get("kind") == "preview":
                        source = self._job_sources.get(event.get("id"))
                        if source == cad_pose_hash(self.document.project,self.document.operating_point) and not self._draft_dirty:
                            self.viewport.set_geometry(result["vertices"], result["edges"], result.get("faces", ()))
                            if is_tail(self.document.project) and self.workspace.select() == str(self.tail_tab):
                                self.tail_editor.viewport.set_geometry(result["vertices"], result["edges"], result.get("faces", ()))
                            self._geometry_summary("Solid boundary preview", result["vertices"])
                            stats = result.get("stats", {})
                            quality = self._quality_summary(stats)
                            if quality:
                                self.geometry_note.set(self.geometry_note.get()+"\n"+quality)
                            self._show_fit(stats)
                            self._inspection = result
                            if self._inspection_id and self._inspection_id == event.get("id"):
                                self.after_idle(self.inspect_components)
                            self.status.set(self.fit_summary.get() if stats.get("root_fit") else "Solid preview ready")
                        else:
                            self.status.set("Solid preview finished for an earlier design; rebuild to view the current design.")
                    elif event.get("kind") == "reference":
                        source = self._job_sources.get(event.get("id"))
                        if source == cad_pose_hash(self.document.project,self.document.operating_point) and not self._draft_dirty:
                            from .reference_inspector import show_reference_report
                            show_reference_report(self.root, result)
                            self.status.set("Reference inspection complete - source geometry unchanged")
                        else:
                            self.status.set("Reference inspection finished for an earlier design; inspect again to compare the current design.")
                    elif event.get("kind") == "verify-mold":
                        from .mold_return_view import show
                        show(self.root,result)
                        self.status.set("Returned mold study - "+result["status"])
                    elif event.get("kind") == "bemt":
                        self.document.add_result(result)
                        self._show_result_detail(result)
                        self.status.set("BEMT complete — review convergence and results below")
                    else:
                        destination = result.get("output") or result.get("path") or result.get("directory") or "Selected destination"
                        self.export_details.set(f"Export complete\n{destination}\nGeometry revision: {self._job_sources.get(event.get('id'), '')[:12]}")
                        kind = event.get("kind")
                        if kind == "step":
                            self._show_fit(result)
                        if kind in ("step","toroidal"):
                            quality = self._quality_summary(result)
                            if quality:
                                self.export_details.set(self.export_details.get()+"\n"+quality)
                        if result.get("study_summary") or result.get("stack_summary"):
                            self._last_study = destination
                            self.export_details.set(self.export_details.get()+"\nView > Review latest mold or layer study")
                        if result.get("study_summary"):
                            self.export_details.set(self.export_details.get()+"\n"+result["study_summary"])
                        if result.get("stack_summary"):
                            self.export_details.set(self.export_details.get()+"\n"+result["stack_summary"])
                        self.status.set(result["status"] if kind in ("mold-exact", "mold-study", "mold-fit", "mold-sweep",
                                                                 "layer-solids", "layer-normal", "layer-bonded", "layer-edge", "layer-insert") else
                                        "Swashplate STEP verified and saved" if kind == "plate-step" else
                                        "STEP export complete" if kind == "step" else
                                        BUNDLE_EXPORTS[kind]["label"] + " created - review the package manifest" if kind in BUNDLE_EXPORTS else
                                        "CFD handoff created")
                    if self._inspection_id == event.get("id"):
                        self._inspection_id = None
                    self._job_sources.pop(event.get("id"), None)
                elif status in ("failed", "cancelled"):
                    error = event.get("error") or "Job cancelled"
                    self.status.set(f"{event.get('kind', 'Job')}: {error}")
                    if self._inspection_id == event.get("id"):
                        self._inspection_id = None
                    self._job_sources.pop(event.get("id"), None)
                elif event.get("message"):
                    self.status.set(event["message"])
            if not self.jobs.busy:
                self.progress.stop()
            self._update_state()
        except (ValueError, OSError, RuntimeError) as exc:
            self.status.set(f"Worker status: {exc}")
        self._poll_timer = self.after(100, self._poll_jobs)

    def _result_value(self, result, key):
        value = result.get(key)
        if value is None:
            value = result.get("quantities", {}).get(key)
        if isinstance(value, dict):
            value = value.get("value")
        return f"{value:.5g}" if isinstance(value, (int, float)) else "—"

    def _refresh_results(self):
        signature = (id(self.document), len(self.document.results), self.document.project.geometry_hash(),
                     repr(self.document.operating_point))
        if signature == self._results_signature:
            return
        self._results_signature = signature
        selected = self.result_table.selection()
        self.result_table.delete(*self.result_table.get_children())
        for index, result in enumerate(self.document.results):
            kind = "CFD" if result.get("result_type") == "katana.cfd-result" else result.get("solver_name", "BEMT")
            state = self.document.result_status(result)
            self.result_table.insert("", "end", iid=str(index), values=(kind, state, self._result_value(result, "thrust_n"), self._result_value(result, "torque_nm")))
        if selected and self.result_table.exists(selected[0]):
            self.result_table.selection_set(selected[0])
        if self.document.results:
            if len(self.body.panes()) > 1:
                self.results_frame.pack(fill="x")
            self.result_table.pack(fill="x", pady=(6, 0))
            self.loading_plot.pack(fill="x", pady=(6, 0))
            result = self.document.results[-1]
            self.result_summary.set(f"Latest result: {self.document.result_status(result)} · Thrust {self._result_value(result, 'thrust_n')} N · Torque {self._result_value(result, 'torque_nm')} N m")
            displayed = self.document.results[int(selected[0])] if selected and self.result_table.exists(selected[0]) else result
            self._show_result_detail(displayed)
        else:
            self.results_frame.pack_forget()
            self.result_table.pack_forget()
            self.loading_plot.pack_forget()
            self.result_summary.set("No analysis yet. Set an operating point, then run BEMT.")
            self._plot_result = None
            self.analysis_details.configure(state="normal")
            self.analysis_details.delete("1.0", "end")
            self.analysis_details.configure(state="disabled")
            self._draw_loading()

    def _show_result_detail(self, result):
        self._plot_result = result
        lines = [str(result.get("solver_name", "BEMT / CFD comparison")), ""]
        if result.get("result_type") == "katana.analysis-comparison":
            lines.extend(("Difference = CFD − BEMT", ""))
            for key, metric in result.get("quantities", {}).items():
                label = key.rsplit("_", 1)[0].replace("_", " ").capitalize()
                unit = metric.get("units", "")
                percent = metric.get("percent_delta")
                lines.extend((label, f"  BEMT: {metric['bemt']:.5g} {unit}",
                              f"  CFD: {metric['cfd']:.5g} {unit}",
                              f"  Difference: {metric['delta']:+.5g} {unit}",
                              f"  Relative: {percent:+.3g}%" if percent is not None else "  Relative: undefined at zero baseline", ""))
        for key, label, unit in (("thrust_n", "Thrust", "N"), ("torque_nm", "Torque", "N m"),
                                 ("power_w", "Power", "W"), ("ct", "Thrust coefficient", ""),
                                 ("cp", "Power coefficient", ""), ("figure_of_merit", "Figure of merit", "")):
            if key in result:
                lines.append(f"{label}: {self._result_value(result, key)} {unit}".rstrip())
        if "converged" in result:
            lines.extend(("", f"Converged: {'Yes' if result['converged'] else 'No'}",
                          f"Freshness: {self.document.result_status(result)}"))
        for key in ("thrust_percent_difference", "torque_percent_difference", "power_percent_difference"):
            if key in result:
                lines.append(f"{key.replace('_', ' ').capitalize()}: {result[key]:.3g}%")
        if result.get("settings",{}).get("polar_source"):
            lines.extend(("", "Polar source: "+result["settings"]["polar_source"], "Polar data: "+result["settings"]["polar_data_hash"][:12]))
        if result.get("warnings"):
            lines.extend(("", "Assumptions and warnings:"))
            lines.extend(f"• {warning}" for warning in result["warnings"])
        if result.get("geometry_hash"):
            lines.extend(("", f"Geometry: {result['geometry_hash'][:12]}"))
        if len(lines) == 2:
            # Comparison schemas can supply named scalar metrics without exposing raw records.
            for key, value in result.items():
                if isinstance(value, (int, float)):
                    lines.append(f"{key.replace('_', ' ').capitalize()}: {value:.5g}")
        self.analysis_details.configure(state="normal")
        self.analysis_details.delete("1.0", "end")
        self.analysis_details.insert("1.0", "\n".join(lines))
        self.analysis_details.configure(state="disabled")
        self._draw_loading()

    def _draw_loading(self):
        canvas = self.loading_plot
        canvas.delete("all")
        result = getattr(self, "_plot_result", None)
        stations = result.get("stations", ()) if result else ()
        points = [(row.get("radius_fraction"), row.get("dthrust_n")) for row in stations]
        points = [(x, y) for x, y in points if isinstance(x, (float, int)) and isinstance(y, (float, int))]
        if len(points) < 2:
            canvas.create_text(12, 20, anchor="w", fill=palette_for(self)["muted"], text="Spanwise thrust loading appears after a BEMT run.")
            return
        width, height = max(canvas.winfo_width(), 100), max(canvas.winfo_height(), 80)
        ymin, ymax = min(0, min(y for _, y in points)), max(y for _, y in points)
        scale = max(ymax - ymin, 1e-9)
        canvas.create_line(40, 15, 40, height - 22, width - 12, height - 22, fill=palette_for(self)["line"])
        coordinates = [(40 + x * (width - 52), height - 22 - (y - ymin) / scale * (height - 42)) for x, y in points]
        canvas.create_line(*[value for point in coordinates for value in point], fill=palette_for(self)["accent"], width=2)
        canvas.create_text(46, 8, anchor="nw", fill=palette_for(self)["muted"], text="Annular thrust (N)")
        canvas.create_text(width - 12, height - 8, anchor="e", fill=palette_for(self)["muted"], text="r/R   1.0")

    def _result_selected(self, _event=None):
        selection = self.result_table.selection()
        if selection:
            self._show_result_detail(self.document.results[int(selection[0])])

    def import_cfd(self, path=None):
        if not self.apply_inputs():
            return False
        path = path or filedialog.askopenfilename(parent=self.root, title="Import CFD result", filetypes=[("CFD result JSON", "*.json")])
        if not path:
            return False
        try:
            from .cfd import import_cfd_result
            result = import_cfd_result(path, self.document.project, self.document.operating_point)
            self.document.add_result(result)
        except (OSError, ValueError, RuntimeError) as exc:
            messagebox.showerror("CFD result rejected", str(exc), parent=self.root)
            return False
        self._show_result_detail(result)
        self._update_state()
        self.status.set("CFD result imported")
        return True

    def compare_results(self):
        from .cfd import compare_results
        if not self.apply_inputs():
            return False
        try:
            bemt = next(result for result in reversed(self.document.results)
                        if "bemt" in str(result.get("solver_name", "")).lower())
            cfd = next(result for result in reversed(self.document.results)
                       if result.get("result_type") == "katana.cfd-result")
            comparison = compare_results(bemt, cfd)
        except StopIteration:
            self.status.set("Run BEMT and import a matching CFD result before comparing.")
            return False
        except (ValueError, TypeError) as exc:
            self.status.set(str(exc))
            return False
        self._show_result_detail(comparison)
        state = self.document.result_status(bemt)
        self.status.set("BEMT / CFD comparison ready" if state == "current" else "Comparing saved results from an earlier design / operating point")
        return True

    def _autosave(self):
        if self._closed:
            return
        if self.document.dirty and not self._draft_dirty:
            try:
                self.document.autosave()
            except (OSError, ValueError) as exc:
                self.status.set(f"Recovery copy could not be saved: {exc}")
        self._autosave_timer = self.after(30000, self._autosave)

    def request_close(self):
        if self.jobs.busy:
            answer = messagebox.askyesno("Job in progress", "Cancel the running job and close Katana?", parent=self.root)
            if not answer:
                return False
        if not self._confirm_discard():
            return False
        self.close()
        self.root.destroy()
        return True

    def close(self):
        """Release owned workers and Tk callbacks; useful for embedded use and tests."""
        if self._closed:
            return
        self._closed = True
        if self.assembly_editor:
            self.assembly_editor.destroy(restore=False)
        for timer in (self._edit_timer, self._poll_timer, self._autosave_timer):
            if timer:
                self.after_cancel(timer)
        self.progress.stop()
        self.jobs.close()


def launch(project_path=None, *, preset=None):
    from .model import Project
    from .session import Document
    root = tk.Tk()
    document = Document.open(project_path) if project_path else Document(Project.default(preset) if preset else None)
    if not project_path and not preset and Document.recovery_path().exists():
        recover = messagebox.askyesno("Recover Katana project", "A recovery copy from a previous session is available. Open it?", parent=root)
        if recover:
            try:
                document = Document.recover()
            except (ValueError, OSError) as exc:
                messagebox.showerror("Recovery could not be opened", str(exc), parent=root)
    window = KatanaWindow(root, document)
    root.mainloop()
    return window
