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
    exact = record["operation"] == "mold-exact"
    continuous = exact or record["operation"] == "mold-sweep"
    fitted = record["operation"] in ("mold-fit","mold-sweep")
    if exact:
        offset = 0.
    allowance_mm = options.cavity_allowance_mm if exact else 0.
    master = part
    if allowance_mm:
        from .cavity_master import relieved_master
        if allowance_mm > options.tolerance_mm:
            raise ValueError("Cavity allowance exceeds the proposed tolerance.")
        master = relieved_master(project,allowance_mm)
        readback = checked_step(stage,"relieved-master",master.transformShape(plane.rG),record,adaptive=True)
        master = readback.transformShape(plane.fG)
        missed = part.cut(master)
        lost = sum(abs(s.Volume(1.e-8)) for s in missed.Solids())
        if not missed.isValid() or not math.isfinite(lost) or lost > 1.e-5:
            raise ValueError(f"Relieved master misses {lost:.6g} mm³ of the finished blade.")
    if fitted:
        from .parting import fitted_master
        allowance = dict(root_clearance=options.root_clearance_mm,
                         cap_clearance=options.cap_clearance_mm) if continuous else {}
        master,face = fitted_master(project, options.relief_mm, x-f,X+f,y-f,Y+f,**allowance)
        missed = part.cut(master)
        lost = sum(abs(s.Volume(1.e-8)) for s in missed.Solids())
        if not missed.isValid() or not math.isfinite(lost) or lost > 1.e-5:
            raise ValueError(f"Relieved cavity misses {lost:.6g} mm³ of the blade. Change the fit.")
    elif (allowance_mm and project.loft_mode=="ruled" and not project.root_fillet_mm
          and not project.shoulder_radius_mm and not project.tip_shape and project.tip_rake_deg<=0
          and all(abs(st.twist_deg)<=25 for st in project.stations)):
        # The unconstrained camber-plane split can put an entire trailing edge
        # into a single half on twisted blades. Follow the projected silhouette.
        from .parting import fitted_master
        _,face = fitted_master(project,2*allowance_mm,x-f,X+f,y-f,Y+f)
    else:
        face = split_face(project, x-f, X+f, y-f, Y+f, offset)
    box = bounds(face)
    lo = min(z, box[2])-options.wall_mm
    hi = max(Z, box[5])+options.wall_mm
    block = cq.Solid.makeBox(X-x+2*f, Y-y+2*f, hi-lo, (x-f,y-f,lo))
    core_fit = options.core_fit_mm if exact else 0.
    if core_fit and (not allowance_mm or core_fit/2 > options.tolerance_mm):
        raise ValueError("Core guide clearance needs a relieved master and must fit the radial tolerance.")
    # Enlarge the tooling guides only. Keep the core and blade hole at design diameter.
    axes = [(*point, drill) for point in pins] + [(0,project.root_bore_offset_mm,(project.bore_diameter_mm+core_fit)/2)]
    holes = [cq.Solid.makeCylinder(r, hi-lo+2, (a,b,lo-1)) for a,b,r in axes]
    stock = single(block.cut(*holes), "Drilled stock")
    cavity = single(stock.cut(master), "Cavity")
    pieces = sorted(cavity.split(face).Solids(), key=lambda s: s.Center().z)
    if len(pieces) != 2 or any(not s.isValid() for s in pieces):
        raise ValueError("Invalid parting split. Adjust the offset or use the mesh study.")
    core = cq.Solid.makeCylinder(project.bore_diameter_mm/2, hi-lo, (0,project.root_bore_offset_mm,lo))
    checked_step(stage, "study-core", core.transformShape(plane.rG), record)
    halves, pulls, reverse = [], [], []
    for side, sign, piece in zip(("lower","upper"), (-1,1), pieces):
        checked = checked_step(stage, "study-"+side, piece.transformShape(plane.rG), record, adaptive=fitted or exact)
        local = checked.transformShape(plane.fG)
        halves.append(local)
        if continuous and options.axial_gap_mm:
            dz = -sign*options.axial_gap_mm
            clash = local.translate((0,0,dz)).intersect(part)
            overlap = math.fsum(abs(s.Volume(1.e-8)) for s in clash.Solids())
            if not clash.isValid() or not math.isfinite(overlap):
                raise ValueError("Invalid reverse STEP clearance intersection.")
            reverse.append(dict(half=side,setup_z_mm=dz,overlap_mm3=overlap))
        for travel in ((.0025, .01, .05, .25, 1.) if fitted or exact else (.01, .05, .25, 1.)):
            dz = sign*travel*(Z-z)
            clash = local.translate((0,0,dz)).intersect(part)
            amount = sum(abs(s.Volume(1.e-8)) for s in clash.Solids()) if fitted or exact else volume(clash)
            if not clash.isValid() or not math.isfinite(amount) or amount < 0:
                raise ValueError("Invalid pull intersection.")
            pulls.append(dict(half=side, setup_z_mm=dz, overlap_mm3=amount,
                              bounds_mm=bounds(clash) if amount > 1.e-5 else None))
    if volume(halves[0].intersect(halves[1])) > 1.e-5:
        raise ValueError("Reopened mold halves overlap.")
    # Integrate the curved split faces adaptively before subtracting large stock volumes.
    net = part.Volume(1.e-8)
    removed = stock.Volume(1.e-8)-sum(s.Volume(1.e-8) for s in halves)
    reference = net
    if allowance_mm:
        # Compare machined volume to a separate common of the drilled stock
        # and reopened cutter. Preserve the raw difference from the blade.
        common = single(stock.intersect(master),"Designed cavity in drilled stock")
        reference = common.Volume(1.e-8)
        if reference <= net:
            raise ValueError("Expanded cutter gave no positive cavity allowance.")
    drift = abs(removed-reference)/reference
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
    record["mold"]["worst_gap_xyz_mm"] = max(probes,key=lambda row:row[-1])[:3]
    if fitted:
        record["mold"].update(chord_relief_mm=options.relief_mm, height_factor=1.0018,
                              missed_volume_mm3=lost, method="Projected edge rails with local cap relief")
    if exact:
        record["mold"]["core_guide_clearance_mm"] = core_fit
        record["mold"].update(method="Direct subtraction of reopened finished blade, nominal fit",
                             missed_volume_mm3=0., split_offset_mm=0.)
    if allowance_mm:
        record["mold"].update(method="Relieved section loft with original shoulder and bore treatments",
                              missed_volume_mm3=lost,cavity_allowance_mm=allowance_mm,
                              machined_mm3=removed,designed_mm3=reference,
                              excess_vs_blade_fraction=removed/net-1)
    if continuous:
        record["mold"].update(reverse_pulls=reverse,requested_axial_gap_mm=options.axial_gap_mm)
        from .withdrawal import triangles, sweep
        mesh_stats = {"blade": {}, "lower": {}, "upper": {}}
        blade_box = (x, y, z, X, Y, Z)
        try:
            current_mesh = "blade"
            blade = triangles(part, blade_bounds=blade_box, evidence=mesh_stats["blade"])
            record["mold"]["withdrawal_mesh"] = mesh_stats
            results = {}
            for label,half,sign in zip(("lower","upper"),halves,(-1,1)):
                b = bounds(half)
                travel = (b[5]-z if sign<0 else Z-b[2])+options.axial_gap_mm+1
                current_mesh = label
                moving = triangles(half, blade_bounds=blade_box, evidence=mesh_stats[label])
                results[label] = sweep(blade,moving,sign,travel,options.axial_gap_mm)
                result = results[label]
                if result["flagged_pairs"]:
                    distance = (result["witness_start_mm"]+result["last_contact_mm"])/2
                    witness = half.translate((0,0,sign*distance)).intersect(part)
                    if not witness.isValid():
                        raise ValueError("Invalid STEP intersection at the mesh witness.")
                    result["witness_step"] = dict(setup_z_mm=sign*distance,
                        overlap_mm3=sum(abs(s.Volume(1.e-8)) for s in witness.Solids()))
            record["mold"]["continuous"] = results
            if any(r["flagged_pairs"] for r in results.values()):
                if any(r["first_pull_contact"] is not None for r in results.values()):
                    record["status"] = "HOLD - possible mesh contact during withdrawal"
                else:
                    record["status"] = "HOLD - insufficient axial clearance"
            elif not record["status"].startswith("HOLD"):
                record["status"] = "Study only - triangle sweep and sampled STEP checks passed"
            if any(p["overlap_mm3"]>1.e-5 for p in reverse):
                record["status"] = "HOLD - insufficient axial clearance on STEP"
            if blocked:
                record["status"] = "HOLD - sampled pull interference"
            if exact and not allowance_mm and not record["status"].startswith("HOLD"):
                record["status"] = "HOLD - nominal contact, no demonstrated release allowance"
            mesh_error = max(row["final_midpoint_error_mm"] for row in mesh_stats.values())
            uncertain = any(r["closing_contact_mm"] is not None and
                            r["closing_contact_mm"] <= options.axial_gap_mm+2*mesh_error
                            for r in results.values())
            record["mold"]["resolution_warning"] = uncertain
            if uncertain and record["status"].startswith("HOLD - possible mesh") and not blocked:
                record["status"] = "HOLD - possible mesh contact, resolution inconclusive"
            if uncertain and options.axial_gap_mm and not record["status"].startswith("HOLD"):
                record["status"] = "HOLD - clearance margin within mesh resolution"
        except (RuntimeError, ValueError) as exc:
            if not exact:
                raise
            record["mold"].update(withdrawal_mesh=mesh_stats, sweep_error=f"{current_mesh} - {exc}")
            record["status"] = "HOLD - continuous withdrawal unresolved"
    record["mold"]["summary"] = summary(record)
    (stage/"READ-ME-FIRST.txt").write_text(
        summary(record) + "\nEngineering study only. Remove core and pins before opening.\n"
        "See manifest.json for the signed Z pulls and deviations.csv for local edge samples.\n"
        + ("Continuous sweep uses tessellated surfaces. Contact includes sliding and mesh error. "
           "Negative travel tests axial clearance. Inspect continuous and withdrawal_mesh in manifest.json. "
           "First pull contact excludes the reverse stroke. A null closing contact means none within the probe. "
           "Midpoint errors are samples on interior mesh edges within the padded blade footprint. "
           "They do not bound the full CAD surface error.\n" if continuous else "")
        + "STEP pulls are discrete. No physical draft, shrinkage or process qualification.\n",
        encoding="utf8")


def summary(record):
    mold = record["mold"]
    lines = [record["status"]]
    if "requested_axial_gap_mm" in mold:
        if "chord_relief_mm" in mold:
            lines.append(f"Total chord relief {mold['chord_relief_mm']:.4f} mm.")
        else:
            lines.append(f"Core guide clearance {mold.get('core_guide_clearance_mm',0.):.4f} mm diametral.")
            lines.append(f"Cavity allowance {mold.get('cavity_allowance_mm',0.):.4f} mm per side.")
        lines.append(f"Requested axial separation {mold['requested_axial_gap_mm']:.4f} mm.")
    for check in mold.get("reverse_pulls",[]):
        if check["overlap_mm3"]>1.e-5:
            lines.append(f"{check['half']} at requested reverse stroke overlaps {check['overlap_mm3']:.6g} mm³.")
    worst = max(mold["pulls"],key=lambda r:r["overlap_mm3"])
    if worst["overlap_mm3"] > 1.e-5:
        lines.append(f"{worst['half']} at Z {worst['setup_z_mm']:+.4f} mm, overlap {worst['overlap_mm3']:.5g} mm³")
        if worst.get("bounds_mm"):
            box = worst["bounds_mm"]
            lines.append("Overlap box center XYZ " + ", ".join(f"{(a+b)/2:.4f}" for a,b in zip(box[:3],box[3:])))
    for half, row in mold.get("continuous",{}).items():
        first = row.get("first_pull_contact")
        point = (first or row).get("blade_triangle_mm")
        label = f"{half}  "
        if first:
            label += f"first mesh contact at {first['setup_z_mm']:+.5f} mm"
        elif row.get("closing_contact_mm") is not None:
            label += f"reverse contact {row['closing_contact_mm']:.6f} mm"
        else:
            label += "clear in sampled range"
        if row.get("clearance_shortfall_mm",0)>0:
            label += f", short by {row['clearance_shortfall_mm']:.6f} mm"
        if point:
            label += ", near XYZ " + ", ".join(f"{sum(col)/3:.3f}" for col in zip(*point))
        lines.append(label)
    if mold.get("sweep_error"):
        lines.append(mold["sweep_error"])
    if mold.get("resolution_warning"):
        lines.append("Mesh resolution is comparable to clearance. Confirm against CAD.")
    if "worst_gap_xyz_mm" in mold:
        lines.append(f"Max sampled shell gap {mold['max_sample_gap_mm']:.5f} mm at XYZ " +
                     ", ".join(f"{x:.3f}" for x in mold["worst_gap_xyz_mm"]))
    return "\n".join(lines)
