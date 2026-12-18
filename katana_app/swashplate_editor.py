"""Swashplate design and assembly placement for the active blade project."""
from dataclasses import replace
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from .geometry import preview_geometry
from .swashplate import PRESETS, Swashplate, SwashplateMount, preview_plate
from .ui import ModelViewport


FILES = [("Katana swashplate", "*.swashplate")]
RINGS = (("bore_mm", "Shaft bore"), ("rotating_od_mm", "Rotating OD"),
         ("fixed_id_mm", "Stationary ID"), ("outer_mm", "Outside diameter"),
         ("height_mm", "Stack height"))
PATTERNS = (("count", "Count"), ("pcd_mm", "Circle diameter"),
            ("hole_mm", "Hole diameter"), ("phase_deg", "Phase (deg)"))


class SwashplateEditor(tk.Toplevel):
    def __init__(self, app, rotor=False):
        super().__init__(app.root)
        self.app = app
        self.original = project = app.document.project
        self.title("KATANA | Swashplate and rotor assembly")
        self.transient(app.root)
        self.grab_set()
        self.protocol("WM_DELETE_WINDOW", self.cancel)
        self.values = {}
        self.labels = {}
        self.original_numbers = {}
        self.pending = None
        self.error = tk.StringVar(self)
        self.note = tk.StringVar(self)
        self.auto_count = project.blade_count == 1
        self.summary = tk.StringVar(self)
        self.preset = tk.StringVar(self, "Custom")
        body = ttk.Frame(self, padding=12)
        body.pack(fill="both", expand=True)
        bar = ttk.Frame(body)
        bar.pack(fill="x", pady=(0, 10))
        ttk.Label(bar, text="Swashplate", style="Section.TLabel").pack(side="left", padx=(0, 8))
        choices = ttk.Combobox(bar, state="readonly", width=21, textvariable=self.preset,
                               values=("Custom", *PRESETS))
        choices.pack(side="left", padx=(0, 10))
        choices.bind("<<ComboboxSelected>>", self.choose_preset)
        for label, command in (("New", self.new), ("Open", self.open_plate),
                               ("Save as", self.save_plate), ("Export plate STEP", self.export_plate)):
            ttk.Button(bar, text=label, command=command).pack(side="left", padx=2)
        ttk.Button(bar, text="Close", command=self.cancel).pack(side="right")
        self.tabs = ttk.Notebook(body)
        self.tabs.pack(side="left", fill="y", padx=(0, 12))
        self.design = ttk.Frame(self.tabs, padding=12)
        self.rotor = ttk.Frame(self.tabs, padding=12)
        self.tabs.add(self.design, text="Swashplate")
        self.tabs.add(self.rotor, text="Rotor assembly")
        units = project.display_units
        for tab in (self.design, self.rotor):
            tab.columnconfigure(1, weight=1)
            tab.columnconfigure(2, weight=1)
        self.heading(self.design, f"Ring dimensions ({units})", 0)
        for row, (key, label) in enumerate((("name", "Name"), *RINGS), 1):
            self.field(self.design, key, label, row)
        self.heading(self.design, "Pickup holes", 7)
        for col, text in enumerate(("Pitch", "Servo"), 1):
            ttk.Label(self.design, text=text, style="Muted.TLabel").grid(row=8, column=col)
        for row, (suffix, label) in enumerate(PATTERNS, 9):
            self.field(self.design, "pitch_" + suffix, label, row, 1)
            self.field(self.design, "servo_" + suffix, label, row, 2)
        self.hint(self.design, "The bearing fills the space between the two rings. "
                  "Phase starts on +Y and turns about +Z. Pitch holes follow the blades.", 13)
        ttk.Button(self.design, text="Pair with blades", command=lambda: self.tabs.select(self.rotor)
                   ).grid(row=14, columnspan=3, sticky="ew")
        self.heading(self.rotor, "Active blade design", 0)
        self.hint(self.rotor, f"{project.name}\n{app._display(project.span_mm, True)} {units} span"
                  f"   /   {project.blade_count} blade(s)\n"
                  + ("Includes hub and grips" if project.hardware else "Hub and grips are optional in Blade & hub"), 1)
        ttk.Label(self.rotor, textvariable=self.summary, wraplength=295, style="Section.TLabel"
                  ).grid(row=2, columnspan=3, sticky="w", pady=8)
        self.field(self.rotor, "blade_count", "Blade count", 3)
        self.field(self.rotor, "root_offset_mm", f"Root offset ({units})", 4)
        self.field(self.rotor, "drop_mm", f"Center drop ({units})", 5)
        self.hint(self.rotor, "Drop is measured down from the rotor plane to the swashplate center. "
                  "Use one rotating pickup per blade. The stationary ring stays fixed as azimuth changes.", 6)
        ttk.Button(self.rotor, text="Apply rotor assembly", command=self.apply
                   ).grid(row=7, columnspan=3, sticky="ew", pady=4)
        ttk.Button(self.rotor, text="Detach swashplate", command=self.detach,
                   state="normal" if project.swashplate else "disabled"
                   ).grid(row=8, columnspan=3, sticky="ew")
        self.hint(self.rotor, "Use Save in the main window to keep the rotor and its embedded swashplate together.", 9)

        right = ttk.Frame(body)
        right.pack(side="left", expand=True, fill="both")
        views = ttk.Frame(right)
        views.pack(fill="x", pady=(0, 6))
        for name in ("Isometric", "Top", "Side"):
            ttk.Button(views, text=name, command=lambda view=name: self.view(view)).pack(side="left", padx=2)
        self.viewport = ModelViewport(right, width=505, height=310)
        ttk.Button(views, text="Fit", command=self.viewport.fit).pack(side="right")
        self.viewport.pack(fill="both", expand=True)
        self.empty = ttk.Label(self.viewport, text="Open a saved swashplate or enter dimensions\n"
                               "to preview the rings and pickup holes.", padding=14, justify="center")
        self.export_status = ttk.Label(right, textvariable=app.status, wraplength=480)
        ttk.Label(right, textvariable=self.error, wraplength=485, style="Warning.TLabel"
                  ).pack(anchor="w", pady=(8, 0))
        ttk.Label(right, textvariable=self.note, wraplength=485).pack(anchor="w", pady=4)
        ttk.Label(right, text="Static layout with a bearing envelope. Linkages and motion are excluded. "
                  "Check cuts and interference with Solid preview after pairing.",
                  style="Muted.TLabel", wraplength=485).pack(anchor="w")

        mount = project.swashplate
        self.fill_number("blade_count", project.blade_count if project.blade_count > 1 else None)
        self.fill_number("root_offset_mm", project.root_offset_mm or None)
        self.fill_number("drop_mm", mount.drop_mm if mount else None)
        self.fill_plate(mount.plate if mount else None)
        self.saved_mount = self.mount_text()
        for key, var in self.values.items():
            var.trace_add("write", lambda *_, field=key: self.changed(field))
        self.tabs.bind("<<NotebookTabChanged>>", lambda _: self.schedule())
        if rotor:
            self.tabs.select(self.rotor)
        self.refresh()

    def heading(self, parent, text, row):
        ttk.Label(parent, text=text, style="Section.TLabel").grid(
            row=row, columnspan=3, sticky="w", pady=(6, 5))

    def hint(self, parent, text, row):
        ttk.Label(parent, text=text, wraplength=303, style="Muted.TLabel").grid(
            row=row, columnspan=3, sticky="w", pady=10)

    def field(self, parent, key, label, row, column=None):
        self.labels[key] = label
        self.values[key] = tk.StringVar(self)
        if column != 2:
            ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", padx=(0, 8))
        ttk.Entry(parent, textvariable=self.values[key], width=12).grid(
            row=row, column=column or 1, columnspan=1 if column else 2, sticky="ew", padx=2, pady=2)

    def view(self, name):
        self.viewport.set_view(name)
        self.viewport.fit()

    def changed(self, key):
        if key == "blade_count":
            self.auto_count = not self.values[key].get()
        elif key == "pitch_count" and self.auto_count:
            self.values["blade_count"].set(self.values[key].get())
            self.auto_count = True
        if key in Swashplate.__dataclass_fields__:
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
        self.values["name"].set(plate.name if plate else "")
        for key in Swashplate.__dataclass_fields__:
            if key != "name":
                self.fill_number(key, getattr(plate, key) if plate else (0 if key.endswith("_deg") else None))
        self.saved_plate = self.plate_text()
        self.preset.set("Custom")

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
        return Swashplate(**{key: self.values[key].get().strip() if key == "name" else self.number(key)
                             for key in Swashplate.__dataclass_fields__})

    def candidate(self):
        if self.original.family != "rc-heli-blade":
            raise ValueError("Open a helicopter blade project to pair a swashplate.")
        plate = self.plate()
        return replace(self.original, blade_count=self.number("blade_count"),
                       root_offset_mm=self.number("root_offset_mm"),
                       swashplate=SwashplateMount(plate, self.number("drop_mm")))

    def refresh(self):
        if self.pending:
            self.after_cancel(self.pending)
            self.pending = None
        self.error.set("")
        self.summary.set("Choose a swashplate")
        self.note.set("")
        self.empty.place_forget()
        if not self.values["name"].get().strip() and self.plate_text() == self.saved_plate:
            if self.tabs.select() == str(self.rotor):
                mesh = preview_geometry(self.original, self.app.document.operating_point)
                self.viewport.set_geometry(mesh.vertices, mesh.edges, mesh.faces, fit=True)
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
                self.viewport.set_geometry(mesh.vertices, mesh.edges, mesh.faces, fit=True)
                self.note.set(f"{rotor.blade_count} blades with {plate.name}")
            else:
                self.viewport.set_geometry(*preview_plate(plate), fit=True)
                self.note.set(f"{plate.name}   /   {plate.pitch_count} pitch holes   /   {plate.servo_count} servo holes")
        except (ValueError, TypeError, RuntimeError, OverflowError) as exc:
            self.viewport.set_geometry([], [])
            self.error.set(str(exc))

    def plate_text(self):
        return tuple(self.values[key].get() for key in Swashplate.__dataclass_fields__)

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
        if self.discard():
            self.fill_plate(None)
            self.tabs.select(self.design)

    def choose_preset(self, _event=None):
        name = self.preset.get()
        if name in PRESETS and self.discard():
            self.fill_plate(PRESETS[name])
            self.preset.set(name)
        else:
            self.preset.set("Custom")

    def open_plate(self):
        path = filedialog.askopenfilename(parent=self, filetypes=FILES)
        if path and self.discard():
            try:
                self.fill_plate(Swashplate.load(path))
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
                    self.export_status.pack(anchor="w", pady=4)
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
            return self.commit(replace(self.original, swashplate=None))
        return False

    def destroy(self):
        if self.pending:
            self.after_cancel(self.pending)
            self.pending = None
        super().destroy()
