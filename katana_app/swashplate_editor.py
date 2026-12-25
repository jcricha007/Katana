"""Swashplate design and assembly placement for the active blade project."""
from dataclasses import replace
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from .geometry import preview_geometry
from .linked_head import INSPECTIONS, inspect_parts, layout, preview
from .swashplate import (CYCLIC_HEAD, PRESETS, THREE_BLADE, CyclicHead, GuidedPlate,
                         LinkedPlate, Swashplate, SwashplateMount, TwoBladeHead, preview_plate)
from .viewport import ModelViewport


FILES = [("Katana swashplate", "*.swashplate")]
RINGS = (("bore_mm", "Shaft bore"), ("rotating_od_mm", "Rotating OD"),
         ("fixed_id_mm", "Stationary ID"), ("outer_mm", "Outside diameter"),
         ("height_mm", "Stack height"))
PATTERNS = (("count", "Count"), ("pcd_mm", "Circle diameter"),
            ("hole_mm", "Hole diameter"), ("phase_deg", "Phase (deg)"))


def _controls(parent):
    """Keep long forms accessible on a laptop without scrolling the preview."""
    from .theme import palette_for
    pane = ttk.Frame(parent)
    pane.pack(side="right", fill="y")
    canvas = tk.Canvas(pane, width=375, highlightthickness=0, background=palette_for(pane)["panel"])
    canvas.theme_role = "panel"
    scroll = ttk.Scrollbar(pane, orient="vertical", command=canvas.yview)
    canvas.configure(yscrollcommand=scroll.set)
    scroll.pack(side="right", fill="y")
    canvas.pack(side="left", fill="both", expand=True)
    form = ttk.Frame(canvas, padding=12)
    window = canvas.create_window(0,0, anchor="nw", window=form)
    form.bind("<Configure>", lambda _: canvas.configure(scrollregion=canvas.bbox("all")))
    canvas.bind("<Configure>", lambda event: canvas.itemconfigure(window, width=event.width))
    return form


class SwashplateEditor(ttk.Frame):
    """Two host tabs share one editable plate and one uncommitted mount."""

    def __init__(self, app):
        super().__init__(app.plate_tab, padding=8)
        self.pack(fill="both", expand=True)
        self.app = app
        self.original = project = app.document.project
        self.tabs = app.workspace
        self.design, self.rotor = app.plate_tab, app.rotor_tab
        self.rotor_panel = ttk.Frame(self.rotor, padding=8)
        self.rotor_panel.pack(fill="both", expand=True)
        self.values = {}
        self.labels = {}
        self.original_numbers = {}
        self.pending = None
        self.error = tk.StringVar(self)
        self.note = tk.StringVar(self)
        self.auto_count = project.blade_count == 1
        self.summary = tk.StringVar(self)
        self.preset = tk.StringVar(self, "Custom")
        bar = ttk.Frame(self)
        bar.pack(fill="x", pady=(0, 10))
        ttk.Label(bar, text="Swashplate", style="Section.TLabel").pack(side="left", padx=(0, 8))
        choices = ttk.Combobox(bar, state="readonly", width=26, textvariable=self.preset,
                               values=("Custom", *PRESETS))
        choices.pack(side="left", padx=(0, 10))
        choices.bind("<<ComboboxSelected>>", self.choose_preset)
        for label, command in (("New", self.new), ("Open", self.open_plate),
                               ("Save as", self.save_plate), ("Export plate STEP", self.export_plate)):
            ttk.Button(bar, text=label, command=command).pack(side="left", padx=2)
        plate_form = _controls(self)
        rotor_form = _controls(self.rotor_panel)
        units = project.display_units
        for tab in (plate_form, rotor_form):
            tab.columnconfigure(1, weight=1)
            tab.columnconfigure(2, weight=1)
        self.forms = {kind: ttk.Frame(plate_form) for kind in (Swashplate, LinkedPlate)}
        for form in self.forms.values():
            form.columnconfigure(1, weight=1)
            form.columnconfigure(2, weight=1)
        basic = self.forms[Swashplate]
        self.heading(basic, f"Ring dimensions ({units})", 0)
        for row, (key, label) in enumerate((("name", "Name"), *RINGS), 1):
            self.field(basic, key, label, row)
        self.heading(basic, "Pickup holes", 7)
        for col, text in enumerate(("Pitch", "Servo"), 1):
            ttk.Label(basic, text=text, style="Muted.TLabel").grid(row=8, column=col)
        for row, (suffix, label) in enumerate(PATTERNS, 9):
            self.field(basic, "pitch_" + suffix, label, row, 1)
            self.field(basic, "servo_" + suffix, label, row, 2)
        self.hint(basic, "The bearing fills the space between the two rings. "
                  "Phase starts on +Y and turns about +Z. Pitch holes follow the blades.", 13)
        head = self.forms[LinkedPlate]
        self.heading(head, f"Linked head ({units})", 0)
        for row, (key, label) in enumerate((
                ("name", "Name"), ("mast_mm", "Mast diameter"), ("mast_length_mm", "Mast length"),
                ("bore_mm", "Gimbal bore"), ("gimbal_mm", "Gimbal diameter"),
                ("outer_mm", "Plate body OD"), ("spacing_mm", "Pickup plane spacing"),
                ("ball_mm", "Pickup ball diameter")), 1):
            self.field(head, key, label, row)
        for column, text in enumerate(("Pitch", "Control"), 1):
            ttk.Label(head, text=text, style="Section.TLabel").grid(row=9, column=column, pady=5)
        for row, (label, pitch, control) in enumerate((
                ("Circle diameter", "pitch_pcd_mm", "servo_pcd_mm"),
                ("Link centers", "upper_link_mm", "lower_link_mm"),
                ("Phase (deg)", "pitch_phase_deg", "servo_phase_deg")), 10):
            self.field(head, pitch, label, row, 1)
            self.field(head, control, label, row, 2)
        self.head_hint = ttk.Label(head, wraplength=303, style="Muted.TLabel",
                                   text="Each plate has three pickups spaced 120 degrees apart. "
                                        "Only the pitch pattern and drive scissors follow rotor azimuth.")
        self.head_hint.grid(row=13, columnspan=3, sticky="w", pady=10)
        self.base_form = ttk.Frame(head)
        self.base_form.columnconfigure(1, weight=1)
        self.base_form.grid(row=13, columnspan=3, sticky="ew", pady=5)
        self.field(self.base_form, "base_thickness_mm", "Base thickness", 0)
        self.field(self.base_form, "guide_gap_mm", "Guide gap per side", 1)
        self.servo_form = ttk.Frame(head)
        self.servo_form.columnconfigure(1, weight=1)
        self.field(self.servo_form, "servo_height_mm", "Servo case height", 0)
        self.field(self.servo_form, "servo_arm_mm", "Servo arm length", 1)
        self.cyclic_form = ttk.Frame(head)
        self.cyclic_form.columnconfigure(1, weight=1)
        self.field(self.cyclic_form, "servo_width_mm", "Servo case width", 0)
        self.field(self.cyclic_form, "servo_depth_mm", "Servo case depth", 1)
        self.field(self.cyclic_form, "rod_diameter_mm", "Control rod diameter", 2)
        self.hint(self.cyclic_form, "Three servos at 120 degrees. Arm length runs from shaft "
                  "to ball center in the horn plane. Static neutral pose.", 3)
        ttk.Button(bar, text="Pair with blades", command=lambda: self.app.show_page("rotor")
                   ).pack(side="right", padx=2)
        self.heading(rotor_form, "Active blade design", 0)
        self.hardware_note = tk.StringVar(self)
        self.hint(rotor_form, f"{project.name}  /  {app._display(project.span_mm, True)} {units} span", 1)
        ttk.Label(rotor_form, textvariable=self.hardware_note, wraplength=300, style="Muted.TLabel"
                  ).grid(row=10, columnspan=3, sticky="w")
        ttk.Label(rotor_form, textvariable=self.summary, wraplength=295, style="Section.TLabel"
                  ).grid(row=2, columnspan=3, sticky="w", pady=8)
        self.field(rotor_form, "blade_count", "Blade count", 3)
        self.field(rotor_form, "root_offset_mm", f"Root offset ({units})", 4)
        self.field(rotor_form, "drop_mm", f"Center drop ({units})", 5)
        self.hint(rotor_form, "Drop is measured down from the rotor plane to the swashplate center. "
                  "Use one rotating pickup per blade. The stationary ring stays fixed as azimuth changes.", 6)
        ttk.Button(rotor_form, text="Apply rotor assembly", command=self.apply
                   ).grid(row=7, columnspan=3, sticky="ew", pady=4)
        ttk.Button(rotor_form, text="Detach swashplate", command=self.detach,
                   state="normal" if project.swashplate else "disabled"
                   ).grid(row=8, columnspan=3, sticky="ew")
        self.hint(rotor_form, "Apply the assembly, then save the blade project to keep both together.", 9)

        self.views = {}
        self._fitted = set()
        for page, host in ((self.design, self), (self.rotor, self.rotor_panel)):
            center = ttk.Frame(host)
            center.pack(fill="both", expand=True)
            view = ModelViewport(center, width=480, height=300)
            self.views[page] = view
            view.units = units
            if page == self.design or project.blade_count <= 2:
                view.VIEWS = {"Head": (-1.24, .28), **view.VIEWS}
                view.orientation.set("Head")
                view.yaw, view.pitch = view.VIEWS["Head"]
            toolbar = view.toolbar(center)
            if page == self.design:
                self.inspection = tk.StringVar(self, INSPECTIONS[0])
                self.selector = ttk.Combobox(toolbar, state="readonly", width=13,
                                             textvariable=self.inspection, values=INSPECTIONS)
                self.selector.pack(side="right", padx=4)
                self.selector.bind("<<ComboboxSelected>>", self._inspect)
            if page == self.rotor:
                self.focus_head = ttk.Button(toolbar, text="Head detail", command=self.head_detail)
                self.focus_head.pack(side="right", padx=3)
            view.pack(fill="both", expand=True)
            ttk.Label(center, textvariable=self.error, wraplength=575, style="Warning.TLabel").pack(anchor="w")
            ttk.Label(center, textvariable=self.note, wraplength=575).pack(anchor="w", pady=3)
        self.empty = ttk.Label(self.views[self.design], text="Open a plate or enter dimensions to preview it.",
                               padding=14, justify="center")
        mount = project.swashplate
        self.fill_number("blade_count", project.blade_count if project.blade_count > 1 else None)
        self.fill_number("root_offset_mm", project.root_offset_mm or None)
        self.fill_number("drop_mm", mount.drop_mm if mount else None)
        default = CYCLIC_HEAD if project.blade_count <= 2 else THREE_BLADE
        self.fill_plate(mount.plate if mount else default)
        self.saved_mount = self.mount_text()
        for key, var in self.values.items():
            var.trace_add("write", lambda *_, field=key: self.changed(field))
        self.refresh()

    @property
    def viewport(self):
        return self.views[self.rotor if self.tabs.select() == str(self.rotor) else self.design]

    def _inspect(self, _event=None):
        self._fitted.discard(self.views[self.design])
        self.refresh()

    def _preview(self, *geometry):
        view = self.viewport
        view.set_geometry(*geometry, fit=view not in self._fitted)
        self._fitted.add(view)

    def heading(self, parent, text, row):
        ttk.Label(parent, text=text, style="Section.TLabel").grid(
            row=row, columnspan=3, sticky="w", pady=(6, 5))

    def hint(self, parent, text, row):
        ttk.Label(parent, text=text, wraplength=303, style="Muted.TLabel").grid(
            row=row, columnspan=3, sticky="w", pady=10)

    def field(self, parent, key, label, row, column=None):
        self.labels[key] = label
        if key not in self.values:
            self.values[key] = tk.StringVar(self)
        if column != 2:
            ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", padx=(0, 8))
        ttk.Entry(parent, textvariable=self.values[key], width=12).grid(
            row=row, column=column or 1, columnspan=1 if column else 2, sticky="ew", padx=2, pady=2)

    def view(self, name):
        self.viewport.set_view(name)
        self.viewport.fit()

    def head_detail(self):
        if self.head_points:
            self.viewport.fit(self.head_points)

    def changed(self, key):
        if key == "blade_count":
            self.auto_count = not self.values[key].get()
        elif key == "pitch_count" and self.auto_count:
            self.values["blade_count"].set(self.values[key].get())
            self.auto_count = True
        if key in self.kind.__dataclass_fields__:
            self.preset.set("Custom")
        self.schedule()

    def schedule(self):
        if self.pending:
            self.after_cancel(self.pending)
        self.pending = self.after(200, self.refresh)

    def fill_number(self, key, number):
        self.original_numbers[key] = number
        self.values[key].set("" if number is None else self.app._display(number, key.endswith("_mm")))

    def fill_plate(self, plate):
        self._fitted.clear()
        self.kind = type(plate) if plate else Swashplate
        for form in self.forms.values():
            form.grid_remove()
        self.inspection.set(INSPECTIONS[0])
        self.selector.configure(state="readonly" if isinstance(plate, LinkedPlate) else "disabled")
        if isinstance(plate, CyclicHead):
            self.cyclic_form.grid(row=15, columnspan=3, sticky="ew")
        else:
            self.cyclic_form.grid_remove()
        if isinstance(plate, TwoBladeHead):
            self.servo_form.grid(row=14, columnspan=3, sticky="ew")
        else:
            self.servo_form.grid_remove()
        if isinstance(plate, GuidedPlate):
            self.head_hint.grid_remove()
            self.base_form.grid()
        else:
            self.base_form.grid_remove()
            self.head_hint.grid()
        self.forms[LinkedPlate if isinstance(plate, LinkedPlate) else Swashplate].grid(
            row=0, columnspan=3, sticky="nsew")
        self.values["name"].set(plate.name if plate else "")
        for key in self.kind.__dataclass_fields__:
            if key != "name":
                self.fill_number(key, getattr(plate, key) if plate else (0 if key.endswith("_deg") else None))
        if isinstance(plate, LinkedPlate):
            mounted = self.original.swashplate
            restore = mounted and mounted.plate == plate
            self.fill_number("blade_count", plate.pitch_count)
            offset = self.original.root_offset_mm
            self.fill_number("root_offset_mm", offset if restore else max(offset, 42))
            self.fill_number("drop_mm", mounted.drop_mm if restore else plate.suggested_drop)
            if isinstance(plate, CyclicHead):
                self.hardware_note.set("Two separate grips share a spindle yoke. "
                                       "Edit grip and pin dimensions in Blade design > Hardware.")
            else:
                self.hardware_note.set("Uses the current hub and grips." if self.original.hardware else
                                       "Applying this head adds hub and grip hardware with a bore matching the gimbal bore.")
        else:
            self.hardware_note.set("Hub and grip hardware is optional for custom rings.")
            if not self.original.swashplate:
                self.fill_number("blade_count", self.original.blade_count if self.original.blade_count > 1 else None)
                self.fill_number("root_offset_mm", self.original.root_offset_mm or None)
                self.fill_number("drop_mm", None)
                self.auto_count = self.original.blade_count == 1
                if plate and self.auto_count:
                    self.values["blade_count"].set(plate.pitch_count)
                    self.auto_count = True
        self.saved_plate = self.plate_text()
        self.saved_mount = self.mount_text()
        self.preset.set(next((key for key, value in PRESETS.items() if value == plate), "Custom"))

    def number(self, key):
        raw = self.values[key].get().strip()
        length = key.endswith("_mm")
        original = self.original_numbers[key]
        try:
            if key.endswith("_count"):
                return int(raw)
            if original is not None:
                return self.app._parse_or_original(raw, original, length)
            return self.app._number(raw, length)
        except (ValueError, OverflowError) as exc:
            prefix = key.split("_")[0].title() + " " if key.startswith(("servo_", "pitch_")) else ""
            raise ValueError(f"Enter a valid value for {prefix}{self.labels[key]}.") from exc

    def plate(self):
        if not self.values["name"].get().strip():
            raise ValueError("Open a swashplate or enter a name and dimensions on the Swashplate tab.")
        return self.kind(**{key: self.values[key].get().strip() if key == "name" else self.number(key)
                             for key in self.kind.__dataclass_fields__})

    def candidate(self):
        if self.original.family != "rc-heli-blade":
            raise ValueError("Open a helicopter blade project to pair a swashplate.")
        plate = self.plate()
        hardware = self.original.hardware
        if hardware and hardware.travel_fit and not isinstance(plate,CyclicHead):
            hardware = replace(hardware,travel_fit=False,stop_deg=0)
        if isinstance(plate, LinkedPlate) and not hardware:
            from .hardware import RotorHardware
            hardware = RotorHardware(shaft_bore_mm=plate.bore_mm, grip_width_mm=18)
        return replace(self.original, blade_count=self.number("blade_count"), hardware=hardware,
                       root_offset_mm=self.number("root_offset_mm"),
                       swashplate=SwashplateMount(plate, self.number("drop_mm")))

    def refresh(self):
        if self.pending:
            self.after_cancel(self.pending)
            self.pending = None
        if self.tabs.select() not in (str(self.design), str(self.rotor)):
            return
        self.error.set("")
        self.summary.set("Choose a swashplate")
        self.note.set("")
        self.head_points = None
        self.focus_head.configure(state="disabled")
        self.empty.place_forget()
        if not self.values["name"].get().strip() and self.plate_text() == self.saved_plate:
            if self.tabs.select() == str(self.rotor):
                mesh = preview_geometry(self.original, self.app.document.operating_point)
                self._preview(mesh.vertices, mesh.edges, mesh.faces)
                self.note.set("Active project only. Open a swashplate or create one on the Swashplate tab.")
            else:
                self.viewport.set_geometry([], [])
                self.empty.place(relx=.5, rely=.5, anchor="center")
            return
        try:
            plate = self.plate()
            self.summary.set(f"{plate.name}  /  {plate.pitch_count} pitch pickups")
            if self.tabs.select() == str(self.rotor):
                rotor = self.candidate()
                mesh = preview_geometry(rotor, self.app.document.operating_point)
                self._preview(mesh.vertices, mesh.edges, mesh.faces)
                self.head_points = preview_plate(plate, rotor.swashplate.drop_mm, rotor.azimuth_deg,
                                                 rotor, self.app.document.operating_point.collective_deg)[0]
                self.focus_head.configure(state="normal")
                self.note.set(f"{rotor.blade_count} blades with {plate.name}")
            else:
                if isinstance(plate, LinkedPlate):
                    parts = inspect_parts(layout(plate), self.inspection.get())
                    self._preview(*preview(parts))
                else:
                    self._preview(*preview_plate(plate))
                if self.inspection.get() != INSPECTIONS[0]:
                    self.note.set(f"{self.inspection.get()} only  /  STEP includes the full head")
                elif isinstance(plate, CyclicHead):
                    self.note.set("Two pitch links  /  Three servos at 120 degrees  /  Neutral pose")
                elif isinstance(plate, TwoBladeHead):
                    self.note.set("Two pitch links, twin drive scissors and three servo arms at neutral")
                elif isinstance(plate, GuidedPlate):
                    self.note.set("Stationary base with three lower ball mounts and a two-post guide")
                elif isinstance(plate, LinkedPlate):
                    self.note.set("Three pitch links, three control links and a two-link drive scissor")
                else:
                    self.note.set(f"{plate.name}   /   {plate.pitch_count} pitch holes   /   {plate.servo_count} servo holes")
        except (ValueError, TypeError, RuntimeError, OverflowError) as exc:
            self.viewport.set_geometry([], [])
            self.error.set(str(exc))

    def plate_text(self):
        return tuple(self.values[key].get() for key in self.kind.__dataclass_fields__)

    def mount_text(self):
        return ("" if self.auto_count else self.values["blade_count"].get(),
                self.values["root_offset_mm"].get(), self.values["drop_mm"].get())

    def discard(self, include_mount=False):
        if self.saved_plate == self.plate_text() and (not include_mount or self.saved_mount == self.mount_text()):
            return True
        return messagebox.askyesno("Discard changes?", "Discard unapplied edits in this editor?", parent=self)

    def cancel(self):
        if self.discard(True):
            self.destroy()

    def new(self):
        if self.discard(True):
            self.fill_plate(None)
            self.tabs.select(self.design)

    def choose_preset(self, _event=None):
        name = self.preset.get()
        if self.discard(True):
            self.fill_plate(PRESETS.get(name))
        else:
            self.preset.set(next((k for k, p in PRESETS.items() if type(p) is self.kind), "Custom"))

    def open_plate(self):
        path = filedialog.askopenfilename(parent=self, filetypes=FILES)
        if path and self.discard(True):
            try:
                from .swashplate import TailSlider
                plate = Swashplate.load(path)
                if isinstance(plate, TailSlider):
                    raise ValueError("Use the Tail rotor workspace to edit tail controls.")
                self.fill_plate(plate)
            except (ValueError, OSError, OverflowError) as exc:
                self.error.set(str(exc))

    def save_plate(self):
        try:
            plate = self.plate()
            path = filedialog.asksaveasfilename(parent=self, filetypes=FILES, defaultextension=".swashplate")
            if path:
                if Path(path).suffix.lower() != ".swashplate":
                    raise ValueError("Use a .swashplate filename.")
                plate.save(path, overwrite=Path(path).exists())
                self.saved_plate = self.plate_text()
                self.note.set(f"Saved {path}")
        except (ValueError, OSError) as exc:
            self.error.set(str(exc))

    def export_plate(self):
        if self.app.jobs.busy:
            self.error.set("Wait for the current CAD job to finish.")
            return
        try:
            plate = self.plate()
            path = filedialog.asksaveasfilename(parent=self, filetypes=[("STEP", "*.step *.stp")],
                                                defaultextension=".step")
            if path:
                if Path(path).suffix.lower() not in (".step", ".stp"):
                    raise ValueError("Use a .step or .stp filename.")
                if self.app._submit("plate-step", output=path, options=plate, overwrite=Path(path).exists()):
                    self.note.set("Building plate STEP. Follow progress in the status bar.")
        except (OSError, ValueError, RuntimeError) as exc:
            self.error.set(str(exc))

    def commit(self, project):
        if self.app.document.project != self.original:
            raise ValueError("The blade project changed. Reopen the editor.")
        self.app._change_project(project)
        self.app.viewport.fit()
        self.app.status.set("Rotor assembly updated" if project.swashplate else "Swashplate detached")
        self.destroy()
        return True

    def apply(self):
        try:
            return self.commit(self.candidate())
        except (ValueError, TypeError, RuntimeError, OverflowError) as exc:
            self.error.set(str(exc))
            return False

    def detach(self):
        if self.discard(True):
            hardware = self.original.hardware
            if hardware and hardware.travel_fit:
                hardware = replace(hardware,travel_fit=False,stop_deg=0)
            return self.commit(replace(self.original,swashplate=None,hardware=hardware))
        return False

    def destroy(self, restore=True):
        if self.pending:
            self.after_cancel(self.pending)
            self.pending = None
        self.rotor_panel.destroy()
        self.app.assembly_editor = None
        self.app._active_page = None
        if restore:
            self.tabs.select(self.app.design_tab)
        super().destroy()
