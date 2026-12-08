"""Katana non-flight CAD workflow prototype."""
import argparse
from dataclasses import dataclass
import itertools
import math
from pathlib import Path
import tempfile

from katana_units import UNITS, format_length, to_mm


@dataclass(frozen=True)
class Block:
    length: float = 100
    width: float = 60
    height: float = 30

    @property
    def dimensions(self):
        return (self.length, self.width, self.height)

    def __post_init__(self):
        if not all(math.isfinite(v) and 0.1 <= v <= 1000 for v in self.dimensions):
            raise ValueError("Each dimension must be 0.1 to 1000 mm.")

    def wireframe(self):
        corners = tuple(itertools.product(*((0, v) for v in self.dimensions)))
        edges = tuple((i, i ^ bit) for i in range(8) for bit in (1, 2, 4) if not i & bit)
        return corners, edges


def export_step(block, output):
    """Create and reimport a single solid before writing a new file."""
    output = Path(output)
    if output.suffix.lower() not in {".step", ".stp"}:
        raise ValueError("Use a .step or .stp filename.")
    if output.exists():
        raise FileExistsError(f"Choose a new filename: {output}")
    try:
        import gmsh
    except (ImportError, OSError) as exc:
        raise RuntimeError(f"Gmsh could not load: {exc}") from exc

    with tempfile.TemporaryDirectory(prefix="katana-") as folder:
        staged = Path(folder) / "fixture.step"
        gmsh.initialize([], readConfigFiles=False)
        try:
            gmsh.option.setNumber("General.Terminal", 0)
            gmsh.model.add("fixture")
            gmsh.model.occ.addBox(0, 0, 0, *block.dimensions)
            gmsh.model.occ.synchronize()
            gmsh.write(str(staged))
            gmsh.model.add("reimport")
            gmsh.model.occ.importShapes(str(staged))
            gmsh.model.occ.synchronize()
            volumes = gmsh.model.getEntities(3)
            if len(volumes) != 1:
                raise RuntimeError("Reimport did not contain exactly one solid.")
            volume = volumes[0]
            faces = gmsh.model.getBoundary([volume], oriented=False)
            if len(faces) != 6:
                raise RuntimeError("Reimport did not contain six boundary faces.")
            measured = gmsh.model.occ.getMass(*volume)
            if not math.isclose(measured, math.prod(block.dimensions), rel_tol=1e-8):
                raise RuntimeError("Reimport changed the solid volume.")
            bounds = gmsh.model.occ.getBoundingBox(*volume)
            for i, expected in enumerate(block.dimensions):
                if abs(bounds[i]) > 1e-5 or abs(bounds[i + 3] - expected) > 1e-5:
                    raise RuntimeError("Reimport changed the solid bounds.")
        finally:
            gmsh.finalize()

        payload = staged.read_bytes()
        with output.open("xb") as handle:
            handle.write(payload)
    return measured


def desktop():
    import tkinter as tk
    from tkinter import filedialog, ttk

    window = tk.Tk()
    window.title("Katana | CAD workflow prototype")
    window.geometry("860x550")
    window.minsize(660, 420)
    window.columnconfigure(1, weight=1)
    window.rowconfigure(0, weight=1)
    controls = ttk.Frame(window, padding=16)
    controls.grid(row=0, column=0, sticky="nsw")
    canvas = tk.Canvas(window, background="#10252a", highlightthickness=0)
    canvas.grid(row=0, column=1, sticky="nsew")
    note = tk.StringVar()
    ttk.Label(window, textvariable=note, padding=8, wraplength=600).grid(
        row=1, column=0, columnspan=2, sticky="ew"
    )
    block = Block()
    edited_valid = True
    current_unit = "mm"
    switching_units = False
    yaw, pitch = 0.65, 0.46
    zoom, pan_x, pan_y = 1., 0., 0.
    anchor = (0, 0)

    def draw(_event=None):
        width, height = canvas.winfo_width(), canvas.winfo_height()
        scale = min(width, height) * 0.72 * zoom / math.hypot(*block.dimensions)
        corners, edges = block.wireframe()
        cy, sy = math.cos(yaw), math.sin(yaw)
        cp, sp = math.cos(pitch), math.sin(pitch)
        points = []
        for corner in corners:
            x, y, z = (v - dim / 2 for v, dim in zip(corner, block.dimensions))
            u = x * cy - y * sy
            depth = x * sy + y * cy
            v = z * cp - depth * sp
            points.append((width / 2 + pan_x + u * scale, height / 2 + pan_y - v * scale))
        canvas.delete("all")
        for a, b in edges:
            canvas.create_line(*points[a], *points[b], fill="#76dfc5", width=2)

    def edit(*_):
        nonlocal block, edited_valid
        if switching_units:
            return
        try:
            block = Block(*(v if field.get() == format_length(v, current_unit)
                            else to_mm(field.get(), current_unit)
                            for v, field in zip(block.dimensions, fields)))
        except ValueError:
            note.set("Enter valid dimensions. Showing the last valid preview.")
            edited_valid = False
            button.state(["disabled"])
            selector.state(["disabled"])
            return
        edited_valid = True
        button.state(["!disabled"])
        selector.state(["!disabled", "readonly"])
        note.set("Left drag: pan  |  Right drag: orbit  |  Scroll: zoom")
        draw()

    def begin(event):
        nonlocal anchor
        anchor = (event.x, event.y)

    def drag(event, orbit=False):
        nonlocal pan_x, pan_y, yaw, pitch, anchor
        dx, dy = event.x - anchor[0], event.y - anchor[1]
        anchor = (event.x, event.y)
        if orbit:
            yaw += dx / 150
            pitch = max(-math.pi / 2, min(math.pi / 2, pitch + dy / 150))
        else:
            pan_x += dx
            pan_y += dy
        draw()

    def scroll(event):
        nonlocal zoom
        up = event.num == 4 or (event.num not in (4, 5) and event.delta > 0)
        zoom = min(8., max(0.2, zoom * (1.12 if up else 1 / 1.12)))
        draw()

    def fit():
        nonlocal zoom, pan_x, pan_y
        zoom, pan_x, pan_y = 1., 0., 0.
        draw()

    def save():
        if not edited_valid:
            return
        target = filedialog.asksaveasfilename(
            parent=window, defaultextension=".step", filetypes=[("STEP", "*.step *.stp")]
        )
        if target:
            try:
                export_step(block, target)
                note.set(f"Reimported one solid with matching bounds. Saved {target}")
            except Exception as exc:
                note.set(f"Export stopped: {exc}")

    def set_units(_event=None):
        nonlocal current_unit, switching_units
        current_unit = unit_field.get()
        switching_units = True
        try:
            for label, name, field, value in zip(labels, names, fields, block.dimensions):
                label.configure(text=f"{name} ({current_unit})")
                field.set(format_length(value, current_unit))
        finally:
            switching_units = False
        draw()

    ttk.Label(controls, text="Calibration block").pack(anchor="w", pady=(0, 12))
    ttk.Label(controls, text="Non-flight fixture").pack(anchor="w", pady=(0, 12))
    fields, labels = [], []
    names = ("Length", "Width", "Height")
    unit_field = tk.StringVar(value=current_unit)
    selector = ttk.Combobox(controls, textvariable=unit_field, values=UNITS, state="readonly", width=12)
    selector.pack(anchor="w", pady=(0, 12))
    selector.bind("<<ComboboxSelected>>", set_units)
    for name, default in zip(names, block.dimensions):
        label = ttk.Label(controls, text=f"{name} (mm)")
        label.pack(anchor="w")
        labels.append(label)
        field = tk.StringVar(value=format_length(default, current_unit))
        fields.append(field)
        ttk.Entry(controls, textvariable=field, width=14).pack(anchor="w", pady=(0, 8))
    button = ttk.Button(controls, text="Export STEP", command=save)
    button.pack(fill="x", pady=(8, 4))
    ttk.Button(controls, text="Fit view", command=fit).pack(fill="x")
    for field in fields:
        field.trace_add("write", edit)
    canvas.bind("<Configure>", draw)
    for key in (1, 3):
        canvas.bind(f"<ButtonPress-{key}>", begin)
    canvas.bind("<B1-Motion>", drag)
    canvas.bind("<B3-Motion>", lambda event: drag(event, orbit=True))
    for event in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
        canvas.bind(event, scroll)
    edit()
    window.mainloop()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--step", type=Path, help="export a non-flight fixture without opening the desktop")
    parser.add_argument("--units", choices=UNITS, default="mm")
    for name in ("length", "width", "height"):
        parser.add_argument(f"--{name}")
    args = parser.parse_args()
    if args.step:
        try:
            dimensions = (default if value is None else to_mm(value, args.units)
                          for default, value in zip(Block().dimensions, (args.length, args.width, args.height)))
            volume = export_step(Block(*dimensions), args.step)
        except (ValueError, OSError, RuntimeError) as exc:
            parser.exit(1, f"STEP export stopped: {exc}\n")
        print(f"STEP reimport passed: one solid, six faces, {volume:g} mm^3. {args.step}")
    else:
        desktop()


if __name__ == "__main__":
    from multiprocessing import freeze_support
    import sys
    freeze_support()
    if len(sys.argv)>1 and sys.argv[1].startswith("--") and "--step" in sys.argv[1:]:
        # Retain the original block calibration command for regression checks.
        main()
    else:
        from katana_app.cli import main as workbench_main
        raise SystemExit(workbench_main())

