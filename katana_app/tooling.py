"""Independent tooling solids in the captured blade coordinate system."""
from dataclasses import dataclass, field
import hashlib
import math
from pathlib import Path
import tempfile

from .cfd import _publish_directory
from .geometry import export_step, place_blade_point
from .model import Project, OperatingPoint, finite, fingerprint
from .pose import cad_pose_hash, collective_angle
from .session import Document, json_bytes


@dataclass(frozen=True)
class ToolOptions:
    allowance_mm: float = .75
    raw_margin_mm: float = 3.
    flange_mm: float = 16.
    wall_mm: float = 10.
    pin_mm: float = 5.
    fit_mm: float = .1
    tolerance_mm: float = .1
    split_offset_mm: float = .018
    drop_length_mm: float = 6.
    loop_spacing_mm: float = 7.
    loop_chord_mm: float = 3.
    insert_cover_mm: float = field(default=.05,kw_only=True)
    relief_mm: float = .07
    root_clearance_mm: float = .02
    cap_clearance_mm: float = .04
    axial_gap_mm: float = 0.
    closeout_mm: float = .8
    cavity_allowance_mm: float = 0.
    core_fit_mm: float = 0.

    def __post_init__(self):
        for key, (label, low, high) in DIMENSIONS.items():
            finite(getattr(self, key), label, low, high)


DIMENSIONS = {
    "cavity_allowance_mm": ("Cavity allowance per side", 0, .25),
    "core_fit_mm": ("Diametral core guide clearance", 0, .25),
    "root_clearance_mm": ("Root end clearance", 0, .5),
    "cap_clearance_mm": ("Tip span allowance", 0, .5),
    "axial_gap_mm": ("Minimum axial separation", 0, .25),
    "relief_mm": ("Total chord relief", .01, .2),
    "loop_spacing_mm": ("Loop arm spacing", 1, 200),
    "loop_chord_mm": ("Loop section chord", .5, 100),
    "insert_cover_mm": ("Minimum resin cover", .01, 5),
    "closeout_mm": ("Closeout width at root", .1, 50),
    "drop_length_mm": ("Ply drop taper length", .1, 1000),
    "split_offset_mm": ("Parting surface Z offset", -5, 5),
    "tolerance_mm": ("Proposed linear tolerance", .001, 5),
    "flange_mm": ("Parting flange width", 6, 150),
    "wall_mm": ("Backing thickness", 3, 100),
    "pin_mm": ("Alignment pin diameter", 1, 25),
    "fit_mm": ("Diametral guide clearance", .01, 1),
    "allowance_mm": ("Minimum blank allowance", .05, 25),
    "raw_margin_mm": ("Stock outside blank", .1, 500),
}


def initial_options(operation, project):
    """Pick a starting relief before removing placement and control hardware."""
    from .tail_rotor import is_tail
    if operation == "mold-sweep" and is_tail(project):
        return ToolOptions(relief_mm=.045)
    return ToolOptions()


def package_options(options, operation):
    values = _selected_options(options, operation)
    # Preserve the revision 2 identity when the guide remains a nominal fit.
    if operation=="mold-exact" and not options.core_fit_mm:
        values.pop("core_fit_mm",None)
    return values


def _selected_options(options, operation):
    from .design_exports import TOOL_PACKAGES
    if operation in ("mold-exact", "mold-study", "mold-fit", "mold-sweep", "layer-solids", "layer-normal", "layer-bonded", "layer-edge", "layer-insert", "toroidal"):
        return {key:getattr(options,key) for key in TOOL_PACKAGES[operation][1]}
    # Keep the original seven keys for all existing release identities.
    return {key:getattr(options,key) for key in ("allowance_mm","raw_margin_mm","flange_mm",
                                                 "wall_mm","pin_mm","fit_mm","tolerance_mm")}


def kernel():
    try:
        import cadquery as cq
    except (ImportError, OSError) as exc:
        raise RuntimeError("Tooling needs CadQuery. Install katana-cad[tooling].") from exc
    return cq


def bounds(shape):
    b = shape.BoundingBox()
    return [b.xmin, b.ymin, b.zmin, b.xmax, b.ymax, b.zmax]


def single(shape, label):
    solids = shape.Solids()
    if len(solids) != 1 or not shape.isValid() or not math.isfinite(solids[0].Volume()) or solids[0].Volume() <= 0:
        raise ValueError(f"{label} must be a single valid solid.")
    return solids[0]


def read_single_step(path):
    roots = kernel().importers.importStep(str(path)).vals()
    if len(roots) != 1:
        raise ValueError(f"{path.name} must contain one STEP root.")
    return single(roots[0], path.name)


def checked_step(stage, name, shape, record, *, adaptive=False):
    part = single(shape, name)
    path = stage / (name+".step")
    part.exportStep(str(path))
    result = read_single_step(path)
    tol = 1.e-8 if adaptive else None
    if (not math.isclose(result.Volume(tol), part.Volume(tol), rel_tol=1e-6, abs_tol=1e-6)
            or max(abs(a-b) for a,b in zip(bounds(part),bounds(result))) > .001):
        raise ValueError(f"{name} dimensions or volume changed on STEP readback.")
    record["solids"][path.name] = {"volume_mm3": result.Volume(tol), "bounds_mm": bounds(result)}
    return result


def frame(project, operating):
    cq = kernel()
    def locate(x,y,z):
        return cq.Vector(*place_blade_point(project,(x,y,z),collective_deg=collective_angle(operating)))
    origin = locate(0,0,0)
    return cq.Plane(origin, locate(1,0,0)-origin, locate(0,0,1)-origin)


def prism_envelope(part, gap):
    """Intersect circumscribed prisms. Each support plane leaves at least gap."""
    cq = kernel()
    box = part.BoundingBox()
    extent = 2*(box.DiagonalLength + box.center.Length + gap + 1)
    blank = None
    for plane in ("XY", "XZ", "YZ"):
        work = cq.Plane.named(plane)
        polygon = [(-extent,-extent),(extent,-extent),(extent,extent),(-extent,extent)]
        for i in range(24):
            # Support planes are spaced by 15 degrees in each view.
            angle = math.pi*i/12
            x,y = math.cos(angle), math.sin(angle)
            normal = work.xDir*x + work.yDir*y
            axis = work.zDir.cross(normal)
            rotated = cq.Plane((0,0,0),normal,normal.cross(axis)).toLocalCoords(part)
            distance = rotated.BoundingBox().xmax + gap
            clipped = []
            for a,b in zip(polygon,polygon[1:]+polygon[:1]):
                u,v = (x*p[0]+y*p[1]-distance for p in (a,b))
                if u <= 0:
                    clipped.append(a)
                if (u < 0 < v) or (v < 0 < u):
                    clipped.append(tuple(s+(t-s)*u/(u-v) for s,t in zip(a,b)))
            polygon = clipped
        prism = cq.Workplane(plane).polyline(polygon).close().extrude(extent,both=True).val()
        blank = prism if blank is None else blank.intersect(prism)
    return single(blank,"Blank")


def verify_clearance(inner, outer, gap):
    if sum(s.Volume() for s in inner.cut(outer).Solids()) > 1e-5:
        raise ValueError("Nested solids failed containment.")
    clearance = inner.distance(outer.outerShell())
    if not math.isfinite(clearance) or clearance < gap-.001:
        raise ValueError("Minimum stock clearance failed.")
    return clearance


def make_blank(stage, part, options, record, plane, project):
    cq = kernel()
    blank = prism_envelope(part, options.allowance_mm)
    margin = options.raw_margin_mm
    b = bounds(blank)
    raw = cq.Solid.makeBox(*(b[i+3]-b[i]+2*margin for i in range(3)),
                           pnt=tuple(v-margin for v in b[:3]))
    finished = part.transformShape(plane.rG)
    blank = checked_step(stage, "machining-blank", blank.transformShape(plane.rG), record)
    raw = checked_step(stage, "raw-stock", raw.transformShape(plane.rG), record)
    record["blank"] = {
        "method":"faceted convex allowance, excess at concavities, bore left solid",
        "minimum_clearance_mm":verify_clearance(finished, blank, options.allowance_mm),
        "stock_clearance_mm":verify_clearance(blank, raw, margin)}


def volume(shape):
    return sum(s.Volume() for s in shape.Solids())


def make_mold(stage, part, options, record, plane, project):
    cq = kernel()
    f, wall = options.flange_mm, options.wall_mm
    drill = (options.pin_mm + options.fit_mm)/2
    if f < 3*drill:
        raise ValueError("Widen the flange for the selected alignment pins.")
    x,y,z,X,Y,Z = bounds(part)
    if not z < 0 < Z:
        raise ValueError("The Z=0 parting plane must cross the blade.")
    # The matching planar flange carries three non-symmetric through guides.
    pins = [(x-f/2,y-f/2), (X+f/2,y-f/2), (x-f/2,Y+f/2)]
    lo, hi = z-wall, Z+wall
    width, length = X-x+2*f, Y-y+2*f
    axes = [(*point,drill) for point in pins]+[(0,project.root_bore_offset_mm,project.bore_diameter_mm/2)]
    holes = [cq.Solid.makeCylinder(radius,hi-lo+2,(a,b,lo-1)) for a,b,radius in axes]
    halves = []
    for side, bottom, top, sign in (("lower",lo,0,-1),("upper",0,hi,1)):
        block = cq.Solid.makeBox(width,length,top-bottom,(x-f,y-f,bottom))
        block = single(block.cut(*holes),"Drilled mold")
        half = single(block.cut(part),"Cavity")
        if half.Volume() >= block.Volume():
            raise ValueError("The cavity did not intersect both mold halves.")
        checked = checked_step(stage, "mold-"+side, half.transformShape(plane.rG), record)
        local = checked.transformShape(plane.fG)
        halves.append(local)
        for travel in (.05, .25, .5, 1.):
            distance = travel*(Z-z)
            clash = local.translate((0,0,sign*distance)).intersect(part)
            overlap = volume(clash)
            if overlap > 1e-5:
                _, y_min, _, _, y_max, _ = bounds(clash)
                raise ValueError(
                    f"Planar mold has an undercut on the {side} half at {travel:.0%} pull "
                    f"({sign*distance:+.3f} mm along setup Z). Overlap {overlap:.6g} mm^3 "
                    f"spans setup Y {y_min:.3f} to {y_max:.3f} mm. "
                    "Change the blade or choose the machining route.")
    if volume(halves[0].intersect(halves[1])) > 1e-5:
        raise ValueError("Mold halves interfere.")
    if max(abs(bounds(halves[0])[5]),abs(bounds(halves[1])[2])) > .001:
        raise ValueError("Mold faces missed the split plane.")
    # A removable central core runs through the finished root hole.
    core = cq.Solid.makeCylinder(project.bore_diameter_mm/2,hi-lo,(0,project.root_bore_offset_mm,lo))
    checked_step(stage, "bore-core", core.transformShape(plane.rG), record)
    record["mold"] = dict(parting_plane="setup Z = 0", alignment_xy_mm=pins,
        guide_diameter_mm=2*drill, pin_diameter_mm=options.pin_mm,
        core="Nominal through core. Withdraw before opening. Specify fit before use.",
        pull_check="sampled at 5, 25, 50 and 100 percent of blade height along +/-Z",
        limitations="No shrinkage, draft compensation, vents or casting process allowance.")


def make_layers(*args):
    from .layer_solids import make_layers as generate
    generate(*args)


def make_study(*args):
    from .mold_study import make_study as generate
    generate(*args)


def make_conformal(*args):
    from .conformal import make_conformal as generate
    generate(*args)


def make_fixture(*args):
    from .fixture import make_fixture as generate
    generate(*args)


def make_drawings(*args):
    from .drawings import make_drawings as generate
    generate(*args)


def make_release(*args):
    from .release import make_release as generate
    generate(*args)


OPERATIONS = {"release": make_release, "release-mold": make_release, "release-conformal": make_release, "drawing": make_drawings,
              "blank": make_blank, "mold": make_mold, "mold-conformal": make_conformal,
              "fixture": make_fixture, "mold-study": make_study, "mold-fit": make_study,
              "mold-sweep": make_study, "mold-exact": make_study,
              "layer-solids": make_layers, "layer-normal": make_layers,
              "layer-bonded": make_layers, "layer-edge": make_layers, "layer-insert": make_layers}


def export_tooling(project, output, operating_point=None, options=None, *, operation):
    if not isinstance(project, Project) or project.family != "rc-heli-blade" or project.blade_count != 1 or project.hardware:
        raise ValueError("Select a single helicopter blade without grip hardware for tooling.")
    operating = OperatingPoint() if operating_point is None else operating_point
    options = ToolOptions() if options is None else options
    if not isinstance(options, ToolOptions) or not isinstance(operating, OperatingPoint) or operation not in OPERATIONS:
        raise ValueError("Invalid tooling request.")
    dest = Path(output).absolute()
    if dest.exists() or dest.is_symlink():
        raise FileExistsError("Choose a new tooling directory.")
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix=".katana-tools-") as folder:
        stage = Path(folder)
        step = stage/"finished-blade.step"
        report = export_step(project, step, operating_point=operating)
        (stage/"project.katana").write_bytes(json_bytes(Document(project,operating).to_dict()))
        release = operation.startswith("release")
        revisions = {"layer-solids":4, "layer-normal":3, "layer-bonded":3, "mold-fit":3, "mold-sweep":5, "mold-exact":2}
        identity = dict(operation=operation, revision=2 if release else revisions.get(operation,1),
                        geometry_hash=project.geometry_hash(),
                        cad_pose_hash=cad_pose_hash(project, operating), options=package_options(options, operation))
        if operation.startswith("layer-"):
            identity["revision"] += 1
        if project.layers or project.fill_material:
            identity["layup_hash"] = project.material_hash()
        plane = frame(project, operating)
        record = dict(identity, units="mm", package_hash=fingerprint(identity),
                      status="engineering review required", solids={},
                      setup={key:list(getattr(plane,key).toTuple()) for key in ("origin","xDir","yDir","zDir")})
        try:
            finished = read_single_step(step)
            record["solids"][step.name] = dict(bounds_mm=bounds(finished), volume_mm3=finished.Volume())
            if report["sha256"] != hashlib.sha256(step.read_bytes()).hexdigest():
                raise ValueError("Finished STEP changed during export.")
            OPERATIONS[operation](stage, plane.toLocalCoords(finished), options, record, plane, project)
        except Exception as exc:
            raise RuntimeError(f"Could not generate {operation}: {exc}") from exc
        record["files"] = {p.name:dict(sha256=hashlib.sha256(p.read_bytes()).hexdigest(), bytes=p.stat().st_size)
                           for p in sorted(stage.iterdir())}
        if release:
            from .release import manifest_checksum
            record["manifest_sha256"] = manifest_checksum(record)
        (stage/"manifest.json").write_bytes(json_bytes(record))
        if release:
            from .release import verify_release
            verify_release(stage)
        _publish_directory(stage, dest)
    result = dict(output=str(dest),status=record["status"],package_hash=record["package_hash"],
                  geometry_hash=identity["geometry_hash"],cad_pose_hash=identity["cad_pose_hash"],units="mm")
    if "mold" in record and "pulls" in record["mold"]:
        from .mold_study import summary
        result["study_summary"] = summary(record)
    if "laminate" in record:
        stack = record["laminate"]
        result["stack_summary"] = (f"STEP mass {stack['measured_mass_g']:.3f} g · nominal {stack['nominal_mass_g']:.3f} g\n"
                                   f"{stack['sections']['measured']} sections · {stack['compressed_samples']} compressed samples")
        if "edge_fill" in stack:
            edge = stack["edge_fill"]
            checks = edge["depth_screen"]
            result["stack_summary"] += (
                f"\nEdge fill {edge['resin_mass_g']:.3f} g, retained chord {edge['retained_chord_fraction']:.1%}."
                f" {checks['lines']} ply depths, {checks['thin']} thin, {checks['unresolved']} unresolved,"
                f" {len(checks['unmeasured_plies'])} unmeasured plies.")
        if "insert" in stack:
            insert = stack["insert"]
            result["stack_summary"] += (f"\nCore insert saved {insert['mass_saved_g']:.3f} g. "
                                        f"Minimum resin cover {insert['cover_mm']:.4f} mm.")
        if "worst_retained" in stack:
            worst = stack["worst_retained"]
            result["stack_summary"] += (f"\nLowest retained depth {worst['retained_fraction']:.2%} at "
                                        f"{worst['span_fraction']:.2%} span. Inspect edge treatment.")
    return result
