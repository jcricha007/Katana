"""B-rep parting study. A valid CAD file alone cannot demonstrate mold release."""
import csv
import math

from .planform import effective_stations
from .tooling import bounds, checked_step, kernel, single, volume


def split_face(project, left, right, bottom, top, shift):
    cq = kernel()
    stations = effective_stations(project)
    if len(stations) > 160:
        raise ValueError("Reduce station density before fitting the parting surface.")
    rails = []
    for x in (left-2, right+2):
        ys = [bottom-1, *(s.radius_fraction*project.span_mm for s in stations), top+1]
        heights = [s.dihedral_mm - (x-s.sweep_mm-(project.twist_axis_fraction-.25)*s.chord_mm)
                   * math.tan(math.radians(s.twist_deg)) + shift for s in stations]
        points = [cq.Vector(x, y, z) for y,z in zip(ys, [heights[0], *heights, heights[-1]])]
        rails.append(cq.Edge.makeSpline(points, parameters=ys))
    return cq.Face.makeRuledSurface(*rails)


def cavity_probes(part, halves):
    """Measure unsigned surface distances at the midpoints of sampled CAD edges."""
    edges = [e for e in part.Edges() if e.Length() > .1 and e.geomType() != "LINE"]
    cq = kernel()
    shell = cq.Compound.makeCompound([s.outerShell() for s in halves])
    probes = []
    for edge in edges[::max(1, math.ceil(len(edges)/48))]:
        point = edge.positionAt(.5).toTuple()
        gap = shell.distance(cq.Vertex.makeVertex(*point))
        if not math.isfinite(gap):
            raise ValueError("Invalid cavity deviation.")
        probes.append([*point, gap])
    if not probes:
        raise ValueError("No usable blade edge probes.")
    return probes


def make_study(stage, part, options, record, plane, project):
    cq = kernel()
    x, y, z, X, Y, Z = bounds(part)
    f = options.flange_mm
    drill = (options.pin_mm+options.fit_mm)/2
    if f < 3*drill:
        raise ValueError("Widen the flange for the selected alignment pins.")
    pins = [(x-f/2,y-f/2),(X+f/2,y-f/2),(x-f/2,Y+f/2)]
    offset = options.split_offset_mm
    fitted = record["operation"] == "mold-fit"
    master = part
    if fitted:
        from .parting import fitted_master
        master,face = fitted_master(project, options.relief_mm, x-f,X+f,y-f,Y+f)
        missed = part.cut(master)
        lost = sum(abs(s.Volume(1.e-8)) for s in missed.Solids())
        if not missed.isValid() or not math.isfinite(lost) or lost > 1.e-5:
            raise ValueError(f"Relieved cavity misses {lost:.6g} mm³ of the blade. Change the fit.")
    else:
        face = split_face(project, x-f, X+f, y-f, Y+f, offset)
    box = bounds(face)
    lo = min(z, box[2])-options.wall_mm
    hi = max(Z, box[5])+options.wall_mm
    block = cq.Solid.makeBox(X-x+2*f, Y-y+2*f, hi-lo, (x-f,y-f,lo))
    axes = [(*point, drill) for point in pins] + [(0,project.root_bore_offset_mm,project.bore_diameter_mm/2)]
    holes = [cq.Solid.makeCylinder(r, hi-lo+2, (a,b,lo-1)) for a,b,r in axes]
    stock = single(block.cut(*holes), "Drilled stock")
    cavity = single(stock.cut(master), "Cavity")
    pieces = sorted(cavity.split(face).Solids(), key=lambda s: s.Center().z)
    if len(pieces) != 2 or any(not s.isValid() for s in pieces):
        raise ValueError("Invalid parting split. Adjust the offset or use the mesh study.")
    core = cq.Solid.makeCylinder(project.bore_diameter_mm/2, hi-lo, (0,project.root_bore_offset_mm,lo))
    checked_step(stage, "study-core", core.transformShape(plane.rG), record)
    halves, pulls = [], []
    for side, sign, piece in zip(("lower","upper"), (-1,1), pieces):
        checked = checked_step(stage, "study-"+side, piece.transformShape(plane.rG), record, adaptive=fitted)
        local = checked.transformShape(plane.fG)
        halves.append(local)
        for travel in ((.0025, .01, .05, .25, 1.) if fitted else (.01, .05, .25, 1.)):
            dz = sign*travel*(Z-z)
            clash = local.translate((0,0,dz)).intersect(part)
            amount = sum(abs(s.Volume(1.e-8)) for s in clash.Solids()) if fitted else volume(clash)
            if not math.isfinite(amount) or amount < 0:
                raise ValueError("Invalid pull intersection.")
            pulls.append(dict(half=side, setup_z_mm=dz, overlap_mm3=amount,
                              bounds_mm=bounds(clash) if amount > 1.e-5 else None))
    if volume(halves[0].intersect(halves[1])) > 1.e-5:
        raise ValueError("Reopened mold halves overlap.")
    # Integrate the curved split faces adaptively before subtracting large stock volumes.
    net = part.Volume(1.e-8)
    drift = abs(stock.Volume(1.e-8)-sum(s.Volume(1.e-8) for s in halves)-net)/net
    if not math.isfinite(drift) or drift > .005:
        raise ValueError(f"Split volume fails the 0.5% cavity check ({drift:.4%}).")
    probes = cavity_probes(part, halves)
    with (stage/"deviations.csv").open("w", newline="", encoding="utf8") as stream:
        writer = csv.writer(stream)
        writer.writerow(("setup_x_mm","setup_y_mm","setup_z_mm","distance_to_shell_mm"))
        writer.writerows(probes)
    worst = max(p[-1] for p in probes)
    blocked = any(p["overlap_mm3"] > 1.e-5 for p in pulls)
    record["status"] = ("HOLD - sampled pull interference" if blocked else
                        "HOLD - local deviation" if worst > options.tolerance_mm else
                        "Study only - sampled checks passed")
    record["mold"] = dict(alignment_xy_mm=pins, relative_volume_error=drift, pulls=pulls,
                          sample_count=len(probes), max_sample_gap_mm=worst, split_offset_mm=None if fitted else offset)
    if fitted:
        record["mold"].update(chord_relief_mm=options.relief_mm, height_factor=1.0018,
                              missed_volume_mm3=lost, method="Projected edge rails with local cap relief")
    (stage/"READ-ME-FIRST.txt").write_text(
        record["status"] + "\nEngineering study only. Remove core and pins before opening.\n"
        "See manifest.json for the signed Z pulls and deviations.csv for local edge samples.\n"
        "The clearance checks are discrete. No draft, shrinkage or continuous withdrawal qualification.\n",
        encoding="utf8")
