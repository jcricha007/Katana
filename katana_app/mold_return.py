"""Independent STEP readback and tolerance checks on a returned finished mold."""
import hashlib
import math
from pathlib import Path

from .model import finite, fingerprint
from .pose import cad_pose_hash
from .session import Document, read_bounded_json
from .tooling import ToolOptions, bounds, frame, read_single_step, package_options

ROLES = ("lower","upper","core")


def inputs(values):
    keys = {"source","returned","surface_mm","exchange_mm"}
    if not isinstance(values,dict) or set(values)!=keys:
        raise ValueError("Choose the original mold, returned parts and both tolerances.")
    finite(values["surface_mm"],"Per-face machining variation",0.,1.)
    finite(values["exchange_mm"],"STEP comparison tolerance",.00001,.1)
    out = dict(values)
    for key in ("source","returned"):
        folder = values[key]
        if not isinstance(folder,(str,Path)) or not str(folder).strip() or not Path(folder).is_dir():
            raise ValueError(f"Choose an existing {key} folder.")
        out[key] = str(Path(folder).resolve())
    return out


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for data in iter(lambda:stream.read(1024*1024),b""):
            h.update(data)
    return h.hexdigest()


def _source(folder):
    meta = read_bounded_json(folder/"manifest.json",16*1024**2,"Mold manifest")
    if not isinstance(meta,dict) or (meta.get("operation"),meta.get("revision"),meta.get("units")) != ("mold-exact",2,"mm"):
        raise ValueError("Use a revision 2 finished-surface mold study in mm.")
    if any(not isinstance(meta.get(k),dict) for k in ("files","setup","options","mold")) or not isinstance(meta.get("status"),str):
        raise ValueError("Incomplete mold study record.")
    files = meta["files"]
    for name in ("project.katana","finished-blade.step",*(f"study-{role}.step" for role in ROLES)):
        path = folder/name
        info = files.get(name,{})
        if not isinstance(info,dict) or info.get("bytes")!=path.stat().st_size or info.get("sha256")!=digest(path):
            raise ValueError(f"Source mismatch for {name}. Re-export the original study.")
    doc = Document.open(folder/"project.katana")
    p,op = doc.project,doc.operating_point
    try:
        options = ToolOptions(**meta["options"])
    except TypeError as exc:
        raise ValueError("Unknown mold option.") from exc
    identity = dict(operation="mold-exact",revision=2,geometry_hash=p.geometry_hash(),
                    cad_pose_hash=cad_pose_hash(p,op),options=package_options(options,"mold-exact"))
    if p.layers or p.fill_material:
        identity["layup_hash"] = p.material_hash()
    if any(meta.get(k)!=v for k,v in identity.items()) or fingerprint(identity)!=meta.get("package_hash"):
        raise ValueError("The mold project, pose or options changed.")
    plane = frame(p,op)
    for key in ("origin","xDir","yDir","zDir"):
        vec = meta["setup"].get(key)
        if (not isinstance(vec,list) or len(vec)!=3 or
            any(type(v) not in (int,float) or not math.isfinite(v) for v in vec) or
            math.dist(vec,getattr(plane,key).toTuple())>1.e-8):
            raise ValueError("Setup axes have changed.")
    return p,options,plane,meta


def _second_reader(paths):
    import gmsh
    from .geometry import _initialize, _KERNEL_LOCK
    rows = {}
    with _KERNEL_LOCK:
        _initialize(gmsh)
        try:
            for name,path in paths.items():
                gmsh.clear()
                model = gmsh.model
                model.occ.importShapes(str(path))
                model.occ.synchronize()
                solids = model.getEntities(3)
                if len(solids)!=1:
                    raise ValueError(f"{name} must contain one closed STEP solid.")
                faces = model.getBoundary(solids,oriented=False)
                if not faces or set(faces)!=set(model.getEntities(2)) or model.getBoundary(faces,combined=True,oriented=False):
                    raise ValueError(f"{name} includes open or unattached surfaces.")
                dim,tag = solids[0]
                v = float(model.occ.getMass(dim,tag))
                center = list(model.occ.getCenterOfMass(dim,tag))
                if not math.isfinite(v) or v<=0 or not all(map(math.isfinite,center)):
                    raise ValueError(f"Invalid mass properties for {name}.")
                rows[name] = dict(volume_mm3=v,centroid_mm=center,faces=len(faces))
        finally:
            gmsh.finalize()
    return rows


def _cylinders(shape):
    result = []
    for face in shape.Faces():
        if face.geomType()!="CYLINDER":
            continue
        surface = face._geomAdaptor().Cylinder()
        axis = surface.Axis().Direction().Coord()
        if math.hypot(*axis[:2])>1.e-7:
            continue
        xy = surface.Location().Coord()[:2]
        radius = surface.Radius()
        if not any(math.dist(xy,a)<1.e-7 and abs(radius-b)<1.e-7 for a,b in result):
            result.append((xy,radius))
    return result


def fits(shapes,part,project,options,t,exchange,flags):
    x,y,_,X,Y,_ = bounds(part)
    f = options.flange_mm/2
    pins = ((x-f,y-f),(X+f,y-f),(x-f,Y+f))
    datum = (0.,project.root_bore_offset_mm)
    cores = _cylinders(shapes["core"])
    if len(cores)!=1:
        raise ValueError("Cannot resolve a single axial core.")
    (core_xy,core_r), = cores
    if abs(core_r-project.bore_diameter_mm/2)+math.dist(datum,core_xy)>exchange:
        flags.append("Core radius or location changed")
    results = []
    for side in ("lower","upper"):
        candidates = _cylinders(shapes[side])
        for i,point in enumerate((*pins,datum)):
            matches = [(xy,r) for xy,r in candidates if math.dist(xy,point)<.25]
            if len(matches)!=1:
                raise ValueError(f"Unresolved axial guide {i+1} on {side}.")
            (xy,r), = matches
            label = f"pin {i+1}" if i<3 else "core"
            target = (options.pin_mm+options.fit_mm)/2 if i<3 else (project.bore_diameter_mm+options.core_fit_mm)/2
            offset = math.dist(xy,point if i<3 else core_xy)
            gap = r-(options.pin_mm/2 if i<3 else core_r)-offset
            if abs(target-r)+math.dist(xy,point)>exchange:
                flags.append(f"{side} {label} guide changed")
            if gap-2*t<=1.e-6:
                flags.append(f"{side} {label} radial fit consumed")
            results.append(dict(half=side,guide=label,center_mm=xy,diameter_mm=2*r,
                                axis_offset_mm=offset,radial_gap_mm=gap,remaining_mm=gap-2*t))
    return results


def _overlap(a,b):
    clash = a.intersect(b)
    v = math.fsum(abs(s.Volume(1.e-8)) for s in clash.Solids())
    if not clash.isValid() or not math.isfinite(v):
        raise ValueError("Unresolved STEP intersection.")
    return v


def _pulls(part,shapes,required,flags):
    from .withdrawal import triangles, sweep
    data = {}
    box = bounds(part)
    meshes = {"blade":{}}
    blade = triangles(part,blade_bounds=box,evidence=meshes["blade"])
    for role,sign in (("lower",-1),("upper",1)):
        half = shapes[role]
        b = bounds(half)
        travel = (b[5]-box[2] if sign<0 else box[5]-b[2])+required+1.
        meshes[role] = {}
        moving = triangles(half,blade_bounds=box,evidence=meshes[role])
        result = sweep(blade,moving,sign,travel,required)
        result["closed_overlap_mm3"] = _overlap(half,part)
        shifted = half.translate((0.,0.,-sign*required))
        result["reverse_overlap_mm3"] = _overlap(shifted,part)
        err = sum(meshes[k]["final_midpoint_error_mm"] for k in ("blade",role))
        distance = result["closing_contact_mm"]
        limit = result["closing_probe_mm"] if distance is None else distance
        result["sampled_margin_mm"] = limit-required-err
        result["limited_by_probe"] = distance is None
        if (result["flagged_pairs"] or result["sampled_margin_mm"]<=0. or
            max(result["closed_overlap_mm3"],result["reverse_overlap_mm3"])>1.e-5):
            flags.append(f"{role} withdrawal or reverse stroke")
        data[role] = result
    return data,meshes


def verify(source,returned,surface_mm,exchange_mm=.001):
    """Compare actual return files. Keep the original study and any HOLD intact."""
    request = inputs(dict(source=source,returned=returned,surface_mm=surface_mm,exchange_mm=exchange_mm))
    folder,other = Path(request["source"]),Path(request["returned"])
    p,o,plane,meta = _source(folder)
    flags = []
    if (not meta["status"].startswith("Study only - triangle sweep") or not o.cavity_allowance_mm or
        meta["mold"].get("resolution_warning",True) or "sweep_error" in meta["mold"]):
        flags.append("Original mold study held or inconclusive")
    paths = {role:other/f"study-{role}.step" for role in ROLES}
    originals = {role:folder/path.name for role,path in paths.items()}
    stamps = {key:digest(path) for key,path in paths.items()}
    before,after = _second_reader(originals),_second_reader(paths)
    exchange,shapes = {},{}
    dimensions_ok = True
    for role,path in paths.items():
        a,b = before[role],after[role]
        ref,actual = read_single_step(originals[role]),read_single_step(path)
        shift = math.dist(a["centroid_mm"],b["centroid_mm"])
        span = max(abs(x-y) for x,y in zip(bounds(ref),bounds(actual)))
        vol = abs(actual.Volume(1.e-8)/ref.Volume(1.e-8)-1.)
        # Compare each reader to itself. The default mass quadratures differ for splines.
        drift = abs(b["volume_mm3"]/a["volume_mm3"]-1.)
        if (not all(map(math.isfinite,(shift,span,vol,drift))) or max(shift,span)>exchange_mm or
            vol>1.e-6 or drift>1.e-5):
            dimensions_ok = False
            flags.append(f"{role} dimensions, centroid or volume changed")
        exchange[role] = dict(sha256=stamps[role],source_sha256=meta["files"][path.name]["sha256"],
            centroid_shift_mm=shift,bounds_shift_mm=span,relative_volume_change=vol,
            gmsh_source=a,gmsh_return=b,gmsh_relative_change=drift)
        shapes[role] = plane.toLocalCoords(actual)
    part = plane.toLocalCoords(read_single_step(folder/"finished-blade.step"))
    different = [k for k,v in exchange.items() if v["source_sha256"]!=v["sha256"]]
    report = dict(revision=1,units="mm",operation="verify-mold",package_hash=meta["package_hash"],
                  source_status=meta["status"],surface_mm=surface_mm,exchange_mm=exchange_mm,
                  changed_files=different,exchange=exchange,flags=flags,
                  required_reverse_mm=o.axial_gap_mm+2*surface_mm,
                  scope="Sampled geometry and independent STEP readback. Two opposing face deviations. "
                        "Shared Open CASCADE kernel. No evidence of machine capability, shrinkage or receiver identity.")
    if not different:
        flags.append("Identical STEP files. Independent return unconfirmed")
    elif len(different)!=len(ROLES):
        flags.append("Some STEP files are unchanged. Independent return incomplete")
    if dimensions_ok:
        from .mold_study import cavity_probes
        try:
            report["guides"] = fits(shapes,part,p,o,surface_mm,exchange_mm,flags)
            lower,upper,core = (shapes[k] for k in ROLES)
            clash = max(_overlap(lower,upper),_overlap(lower,core),_overlap(upper,core))
            report["max_tool_overlap_mm3"] = clash
            if clash>1.e-5:
                flags.append("Assembled mold interference")
            probes = cavity_probes(part,(lower,upper))
            report["worst_cavity_probe_mm"] = max(probes,key=lambda row:row[-1])
            report["cavity_margin_mm"] = o.tolerance_mm-max(row[-1] for row in probes)-2*surface_mm
            if report["cavity_margin_mm"]<0.:
                flags.append("Cavity deviation budget consumed")
            report["pulls"],report["meshes"] = _pulls(part,shapes,report["required_reverse_mm"],flags)
        except (RuntimeError,ValueError,ArithmeticError) as exc:
            flags.append(f"Unresolved geometry check - {exc}")
    if any(digest(path)!=stamps[key] for key,path in paths.items()) or _source(folder)[3]!=meta:
        raise ValueError("Mold input changed during verification.")
    report["status"] = "HOLD" if flags else "review"
    return report
