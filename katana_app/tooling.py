"""Independent tooling solids in the captured blade coordinate system."""
from dataclasses import asdict, dataclass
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

    def __post_init__(self):
        for key, (label, low, high) in DIMENSIONS.items():
            finite(getattr(self, key), label, low, high)


DIMENSIONS = {
    "allowance_mm": ("Minimum blank allowance", .05, 25),
    "raw_margin_mm": ("Stock outside blank", .1, 500),
}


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


def checked_step(stage, name, shape, record):
    part = single(shape, name)
    path = stage / (name+".step")
    part.exportStep(str(path))
    result = single(kernel().importers.importStep(str(path)).val(), name)
    if (not math.isclose(result.Volume(), part.Volume(), rel_tol=1e-6, abs_tol=1e-6)
            or max(abs(a-b) for a,b in zip(bounds(part),bounds(result))) > .001):
        raise ValueError(f"{name} dimensions or volume changed on STEP readback.")
    record["solids"][path.name] = {"volume_mm3": result.Volume(), "bounds_mm": bounds(result)}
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


OPERATIONS = {"blank": make_blank}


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
        identity = dict(operation=operation, revision=1, geometry_hash=project.geometry_hash(),
                        cad_pose_hash=cad_pose_hash(project, operating), options=asdict(options))
        plane = frame(project, operating)
        record = dict(identity, units="mm", package_hash=fingerprint(identity),
                      status="engineering review required", solids={},
                      setup={key:list(getattr(plane,key).toTuple()) for key in ("origin","xDir","yDir","zDir")})
        try:
            finished = single(kernel().importers.importStep(str(step)).val(), step.name)
            record["solids"][step.name] = dict(bounds_mm=bounds(finished), volume_mm3=finished.Volume())
            if report["sha256"] != hashlib.sha256(step.read_bytes()).hexdigest():
                raise ValueError("Finished STEP changed during export.")
            OPERATIONS[operation](stage, plane.toLocalCoords(finished), options, record, plane, project)
        except Exception as exc:
            raise RuntimeError(f"Could not generate {operation}: {exc}") from exc
        record["files"] = {p.name:dict(sha256=hashlib.sha256(p.read_bytes()).hexdigest(), bytes=p.stat().st_size)
                           for p in sorted(stage.iterdir())}
        (stage/"manifest.json").write_bytes(json_bytes(record))
        _publish_directory(stage, dest)
    return dict(output=str(dest),package_hash=record["package_hash"],geometry_hash=identity["geometry_hash"],
                cad_pose_hash=identity["cad_pose_hash"],units="mm")
