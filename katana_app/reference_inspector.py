"""Desktop helpers for read-only reference inspection and report export."""
from __future__ import annotations

import json
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from .session import atomic_write, json_bytes
from .theme import palette_for


class _STLUnitsDialog(tk.Toplevel):
    def __init__(self, parent, source):
        super().__init__(parent)
        self.title("Choose STL units")
        self.configure(background=palette_for(self)["panel"])
        self.transient(parent)
        self.resizable(False, False)
        self.result = None
        # STL stores no units. Project display units must never imply a source scale.
        self.units = tk.StringVar(self, value="")
        frame = ttk.Frame(self, padding=18)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text=Path(source).name, style="Section.TLabel",
                  wraplength=420).pack(anchor="w")
        ttk.Label(frame, text="STL files do not store units. Choose the units used when this file was exported.",
                  wraplength=420).pack(anchor="w", pady=(8, 12))
        for value, label in (("mm", "Millimetres (mm)"), ("in", "Inches (in)"), ("m", "Metres (m)")):
            ttk.Radiobutton(frame, text=label, variable=self.units, value=value,
                            command=self._selection_changed).pack(anchor="w", pady=3)
        buttons = ttk.Frame(frame)
        buttons.pack(fill="x", pady=(14, 0))
        ttk.Button(buttons, text="Cancel", command=self.destroy).pack(side="right")
        self.inspect_button = ttk.Button(buttons, text="Inspect", command=self._accept, state="disabled")
        self.inspect_button.pack(side="right", padx=(0, 8))
        self.bind("<Escape>", lambda event: self.destroy())
        self.bind("<Return>", lambda event: self._accept())
        self.protocol("WM_DELETE_WINDOW", self.destroy)
        self.grab_set()

    def _selection_changed(self):
        self.inspect_button.configure(state="normal" if self.units.get() in {"mm", "in", "m"} else "disabled")

    def _accept(self):
        if self.units.get() in {"mm", "in", "m"}:
            self.result = self.units.get()
            self.destroy()


def _choose_stl_units(parent, source):
    dialog = _STLUnitsDialog(parent, source)
    parent.wait_window(dialog)
    return dialog.result


def choose_reference_request(parent, project):
    """Choose a source and explicit STL scale without modifying the project.

    STEP uses embedded units; ``mm`` is the inspector's output-unit sentinel.
    The project parameter is accepted for the desktop action's stable interface,
    but its display units deliberately do not preselect a unitless STL's scale.
    """
    source = filedialog.askopenfilename(
        parent=parent, title="Inspect reference geometry",
        filetypes=(("Reference geometry", "*.stl *.STL *.step *.STEP *.stp *.STP"),
                   ("STL mesh", "*.stl *.STL"), ("STEP geometry", "*.step *.STEP *.stp *.STP")))
    if not source:
        return None
    extension = Path(source).suffix.lower()
    if extension not in {".stl", ".step", ".stp"}:
        messagebox.showerror("Unsupported reference", "Choose an STL or STEP file.", parent=parent)
        return None
    units = _choose_stl_units(parent, source) if extension == ".stl" else "mm"
    if units is None:
        return None
    return {"source": source, "units": units}


def _number(value):
    return f"{value:,.6g}"


def _dimensions(values):
    return "  |  ".join(f"{axis}: {_number(value)}" for axis, value in zip("XYZ", values))


def format_reference_report(report):
    """Format the inspector's JSON schema as a concise, readable snapshot."""
    kind = report["format"]
    format_name = {"binary_stl": "Binary STL", "ascii_stl": "ASCII STL", "step_brep": "STEP"}.get(kind, kind)
    lines = [report["source_name"], f"Format: {format_name}",
             f"Source units: {report['source_units']}", "Reported dimensions: millimetres (mm)", "",
             "REFERENCE ENVELOPE", f"Size (mm)    {_dimensions(report['extents_mm'])}",
             f"Minimum (mm)    {_dimensions(report['bounds_mm'][:3])}",
             f"Maximum (mm)    {_dimensions(report['bounds_mm'][3:])}"]
    if kind == "step_brep":
        lines.extend(("", "STEP GEOMETRY", f"Solids: {report['solid_count']:,}  |  Faces: {report['face_count']:,}"))
        volume = report.get("volume_mm3")
        lines.append(f"Solid volume (mm³): {_number(volume)}" if volume is not None else "Solid volume: unavailable (no solids)")
    else:
        topology = report["topology"]
        lines.extend(("", "STL MESH", f"Triangles: {report['triangle_count']:,}  |  Vertices: {report['unique_vertex_count']:,}",
                      f"Surface area (mm²): {_number(report['surface_area_mm2'])}",
                      "Every edge has two incident triangles: " + ("Yes" if topology["all_edges_paired"] else "No"),
                      f"Boundary edges: {topology['boundary_edges']:,}  |  Nonmanifold edges: {topology['nonmanifold_edges']:,}",
                      f"Inconsistent winding edges: {topology['inconsistent_winding_edges']:,}",
                      f"Degenerate triangles: {topology['degenerate_triangles']:,}  |  Duplicate triangles: {topology['duplicate_triangles']:,}",
                      "Vertices match by exact coordinates; nearby seams are not welded.",
                      "Edge checks do not establish a valid manufacturing solid."))
    comparison = report.get("comparison")
    if comparison:
        lines.extend(("", "DESIGN AT INSPECTION TIME",
                      f"Size (mm)    {_dimensions(comparison['project_extents_mm'])}",
                      f"Minimum (mm)    {_dimensions(comparison['project_bounds_mm'][:3])}",
                      f"Maximum (mm)    {_dimensions(comparison['project_bounds_mm'][3:])}",
                      f"Reference minus design size (mm)    {_dimensions(comparison['extents_delta_mm'])}",
                      f"Reference minus design minimum (mm)    {_dimensions(comparison['bounds_delta_mm'][:3])}",
                      f"Reference minus design maximum (mm)    {_dimensions(comparison['bounds_delta_mm'][3:])}",
                      f"Collective: {_number(comparison['collective_deg'])}°",
                      "The design envelope uses sampled blade sections in the captured assembly pose.",
                      "The same origin and axes are assumed; no alignment was performed.",
                      "Envelope dimensions do not measure surface deviation or prove that shapes match."))
    else:
        lines.extend(("", "No current-design comparison was requested."))
    if report.get("warnings"):
        lines.extend(("", "NOTES"))
        lines.extend(f"• {warning}" for warning in report["warnings"])
    lines.extend(("", "SOURCE RECORD", f"Bytes: {report['source_bytes']:,}", f"SHA-256: {report['source_sha256']}"))
    return "\n".join(lines) + "\n"


def save_reference_report(report, destination):
    """Atomically save JSON to a new path; never replace an existing file."""
    atomic_write(destination, json_bytes(report), overwrite=False)


class ReferenceReportWindow(tk.Toplevel):
    def __init__(self, parent, report):
        # Capture a JSON-valid snapshot so later project/report changes cannot
        # silently change what the user reads or saves from this window.
        self.report = json.loads(json_bytes(report))
        rendered = format_reference_report(self.report)
        super().__init__(parent)
        self.title("Reference geometry inspection")
        self.configure(background=palette_for(self)["panel"])
        self.transient(parent)
        self.geometry("820x680")
        self.minsize(590, 390)
        frame = ttk.Frame(self, padding=14)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="Reference inspection", style="Section.TLabel").pack(anchor="w")
        ttk.Label(frame, text="Read-only report. The current blade design is unchanged.",
                  style="Muted.TLabel").pack(anchor="w", pady=(3, 10))
        content = ttk.Frame(frame)
        content.pack(fill="both", expand=True)
        palette = palette_for(self)
        self.text = tk.Text(content, wrap="word", borderwidth=0, padx=12, pady=12,
                            background=palette["field"], foreground=palette["foreground"],
                            selectbackground=palette["selection"], selectforeground=palette["selected_text"],
                            font=("Segoe UI", 10))
        scrollbar = ttk.Scrollbar(content, orient="vertical", command=self.text.yview)
        self.text.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self.text.pack(side="left", fill="both", expand=True)
        self.text.insert("1.0", rendered)
        self.text.configure(state="disabled")
        self.status = tk.StringVar(self, value="")
        ttk.Label(frame, textvariable=self.status, style="Muted.TLabel", wraplength=740).pack(anchor="w", pady=(8, 0))
        buttons = ttk.Frame(frame)
        buttons.pack(fill="x", pady=(8, 0))
        ttk.Button(buttons, text="Close", command=self.destroy).pack(side="right")
        ttk.Button(buttons, text="Save JSON…", command=self.save_report).pack(side="right", padx=(0, 8))
        self.bind("<Escape>", lambda event: self.destroy())

    def save_report(self, destination=None):
        if destination is None:
            destination = filedialog.asksaveasfilename(
                parent=self, title="Save inspection report to a new file", defaultextension=".json",
                initialfile=Path(self.report["source_name"]).stem + "-inspection.json",
                filetypes=(("JSON report", "*.json"),), confirmoverwrite=False)
        if not destination:
            return False
        try:
            save_reference_report(self.report, destination)
        except FileExistsError:
            self.status.set("That file already exists. Choose a new filename; the existing file was kept.")
            return False
        except (OSError, ValueError) as exc:
            self.status.set(f"Could not save report: {exc}")
            return False
        self.status.set(f"Saved {Path(destination).name}")
        return True


def show_reference_report(parent, report):
    """Open a nonmodal, read-only report window for a completed inspection."""
    return ReferenceReportWindow(parent, report)
