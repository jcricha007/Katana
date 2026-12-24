"""Section-depth laminate study with shared interfaces and tapered drops."""
from bisect import bisect_left
import math

from .geometry import sample_sections, section_profiles
from .planform import effective_stations
from .tooling import checked_step, kernel, single, bounds
from .layup import write_schedule


def fraction(ply, r, taper, root):
    return max(0., min(1., (r-ply.start)/taper if ply.start > root else 1.,
                       (ply.end-r)/taper if ply.end < 1 else 1.))


def depth_factors(points, depth):
    """Project section depths onto the sampled outer surface normals."""
    import numpy as np
    span = np.gradient(points, axis=0)
    chord = np.gradient(points, axis=1)
    normal = np.cross(span, chord)
    den = np.linalg.norm(normal,axis=2)*np.linalg.norm(depth,axis=2)
    projection = np.abs((normal*depth).sum(axis=2))
    cosine = np.divide(projection,den,out=np.ones_like(den),where=den>1.e-12)
    # Limit grazing corrections to avoid a singular offset at a sharp edge.
    return 1/np.clip(cosine,.5,1.)


def interfaces(project, length, normal=False, evidence=None, *, diagnostics=None, probes=None, edge=.04, skin_ids=None, envelope=None):
    """Build all boundaries on one span grid in blade coordinates."""
    import numpy as np
    radii = [s.radius_fraction for s in effective_stations(project)]
    grid = set(radii)
    root = radii[0]
    taper = length/project.span_mm
    for ply in project.layers:
        grid.update((ply.start, ply.end))
        ramps = (ply.start > root) + (ply.end < 1)
        if ramps*taper >= ply.end-ply.start:
            raise ValueError("Shorten the taper to fit inside the ply span.")
        if ply.start > root:
            grid.add(ply.start+taper)
        if ply.end < 1:
            grid.add(ply.end-taper)
    profiles = section_profiles(project)
    for profile, _ in profiles:
        if len(profile)%2 != 1 or any(abs(a[0]-b[0]) > 1.e-8 for a,b in zip(profile, reversed(profile))):
            raise ValueError("Use paired upper and lower samples with a finite trailing edge.")
    rows = np.asarray(sample_sections(project))
    mid = rows.shape[1]//2
    outer,inner = rows[:,:mid+1],rows[:,:mid-1:-1]
    factors = [depth_factors(surface,inner-outer) if normal else np.ones(outer.shape[:2])
               for surface in (outer,inner)]
    bodies = {"core":[]}
    clipped = 0
    previous = prior_row = None
    for r in sorted(grid):
        if previous is not None and (r-previous)*project.span_mm < .001:
            raise ValueError("Move a ply drop or taper at least 0.001 mm from adjacent stations.")
        i = max(1, bisect_left(radii,r))
        t = (r-radii[i-1])/(radii[i]-radii[i-1])
        row = (1-t)*rows[i-1]+t*rows[i]
        upper, lower = row[:mid+1], row[:mid-1:-1]
        if prior_row is not None and probes is not None:
            # The core and closeout boundaries follow root chord sample indices.
            profile = profiles[0][0]
            # Probe each strip, including both sides of every taper boundary.
            # The chordwise trace crosses the core and the edge closeouts.
            midrow = (prior_row+row)/2
            a, b = midrow[:mid+1], midrow[:mid-1:-1]
            centers = (a+b)/2
            span = (previous+r)/2
            probes.append((span, "chord", centers[mid//2], centers[0]-centers[-1]))
            for name, x in (("leading", edge), ("middle", .5), ("trailing", 1-edge)):
                j = min(range(1,mid), key=lambda j:abs(profile[j][0]-x))
                probes.append((span, name, centers[j], b[j]-a[j]))
        previous,prior_row = r,row
        if envelope is not None:
            envelope.append((upper,lower))
        if skin_ids is not None:
            skin_ids.update((id(upper),id(lower)))
        gap = lower-upper
        height = np.linalg.norm(gap, axis=1)
        thickness = [p.thickness_mm*fraction(p,r,taper,root) for p in project.layers]
        up,down = ((1-t)*f[i-1]+t*f[i] for f in factors)
        top = [h if p.side != "lower" else 0 for p,h in zip(project.layers, thickness)]
        bottom = [h if p.side != "upper" else 0 for p,h in zip(project.layers, thickness)]
        if evidence is not None:
            from .section_offsets import offsets
            top = offsets(upper, gap, top, evidence, diagnostics, r, "upper")
            bottom = offsets(lower, -gap, bottom, evidence, diagnostics, r, "lower")
        else:
            top = [h*up for h in top]
            bottom = [h*down for h in bottom]
        total = sum(top) + sum(bottom)
        if min(height[:-1]) <= 1.e-6 or total[height.argmax()] >= max(height):
            raise ValueError("No clearance for the core at this section.")
        # Reserve 15% of local section depth for the core at thin edges.
        squeezed = np.flatnonzero(height[:-1]*.85 < total[:-1])
        clipped += len(squeezed)
        if diagnostics is not None:
            for j in squeezed:
                diagnostics.append((r, "both", "", int(j), "compression", .85*height[j]/total[j]))
        direction = gap/np.maximum(height, np.maximum(total/.85,1.e-9))[:,None]
        for n,(p,h) in enumerate(zip(project.layers, thickness),1):
            if not p.start <= r <= p.end:
                continue
            if p.side != "lower":
                inner = upper if h == 0 else upper + top[n-1][:,None]*direction
                bodies.setdefault(f"ply-{n:02}-upper",[]).append((upper,inner))
                upper = inner
            if p.side != "upper":
                inner = lower if h == 0 else lower - bottom[n-1][:,None]*direction
                bodies.setdefault(f"ply-{n:02}-lower",[]).append((lower,inner))
                lower = inner
        bodies["core"].append((upper,lower))
    return bodies, clipped


def enclose(rows, name, interval=None, skin_ids=()):
    cq = kernel()
    def curve(points):
        import numpy as np
        # Match the chord-length interpolation of the finished outer spline,
        # including exposed patches after an asymmetric or tapered ply drop.
        index = np.arange(len(points))
        params = (np.r_[0., np.cumsum(np.linalg.norm(np.diff(points,axis=0),axis=1))]
                  if id(points) in skin_ids else index)
        edge = cq.Edge.makeSpline([cq.Vector(*p) for p in points], parameters=params.tolist())
        return edge.trim(*np.interp(interval,index,params)) if interval else edge
    pairs = [(curve(a),curve(b)) for a,b in rows]
    ruled = cq.Face.makeRuledSurface
    faces = []
    for (a,b),(c,d) in zip(pairs,pairs[1:]):
        faces.extend((ruled(a,c), ruled(b,d)))
        faces.append(ruled(cq.Edge.makeLine(a.startPoint(),c.startPoint()),
                           cq.Edge.makeLine(b.startPoint(),d.startPoint())))
        if (a.endPoint()-b.endPoint()).Length > 1.e-7:
            faces.append(ruled(cq.Edge.makeLine(a.endPoint(),c.endPoint()),
                               cq.Edge.makeLine(b.endPoint(),d.endPoint())))
    for a,b in (pairs[0],pairs[-1]):
        if (a.startPoint()-b.startPoint()).Length > 1.e-7:
            faces.append(ruled(a,b))
    shell = cq.Shell.makeShell(faces)
    from OCP.BRep import BRep_Tool
    if not BRep_Tool.IsClosed_s(shell.wrapped):
        raise ValueError(f"{name} has an open seam.")
    return single(cq.Solid.makeSolid(shell), name)


def make_layers(stage, part, options, record, plane, project):
    from .availability import detailed
    finished = detailed(project)
    if not project.layers:
        raise ValueError("Define the material layers first.")
    matched = finished and project.loft_mode != "ruled"
    normal = record["operation"] == "layer-normal"
    insert = record["operation"]=="layer-insert"
    fill = insert or record["operation"] == "layer-edge"
    bonded = fill or record["operation"] == "layer-bonded"
    edge_report = {} if fill else None
    replaced, envelope = [], []
    stats = dict(normal_samples=0, fallback_samples=0)
    intervals = {}
    skin_ids = set()
    if bonded:
        import numpy as np
        film = project.layers[-1]
        if (not project.fill_material or len(project.layers) < 2 or film.kind != "adhesive" or
                film.side != "both" or film.start != 0 or film.end != 1):
            raise ValueError("Assign a core and finish with a full-span adhesive layer on both sides.")
        ratio = options.closeout_mm/project.stations[0].chord_mm
        if ratio >= .4:
            raise ValueError("Reduce closeout width below 40% of the root chord.")
        profile = section_profiles(project)[0][0]
        mid = len(profile)//2
        x = [pt[0] for pt in profile[mid::-1]]
        if min(np.diff(x)) <= 0:
            raise ValueError("Closeouts require ordered chord samples.")
        a,b = np.interp([ratio, 1-ratio], x, np.arange(mid,-1,-1))
        intervals = {"core": (b,a), "closeout-leading": (a,mid), "closeout-trailing": (0,b)}
    from .layer_audit import audit_sections, materials, table
    diagnostics,probes,refined = [],[],[]
    if finished:
        from .finished_layers import split_layers, probes_for
        if matched:
            from .skin_partitions import partition
            bodies, depth, cuts = partition(part, project, options, intervals, normal or bonded, stats,
                                             replaced if fill else diagnostics, edge_fill=edge_report)
            clipped = len(diagnostics)
            probes, limits = probes_for(part, project, depth, cuts=cuts, taper=options.drop_length_mm/project.span_mm)
            if not fill:
                diagnostics.extend(limits)
        else:
            if normal or bonded:
                raise ValueError("Use a matched C1 or C2 loft for detailed layers.")
            bodies, depth = split_layers(part,project)
            probes, diagnostics = probes_for(part,project,depth)
            clipped = 0
    else:
        bodies, clipped = interfaces(project, options.drop_length_mm, normal, stats if bonded else None,
                                     diagnostics=replaced if fill else diagnostics, probes=probes,
                                     skin_ids=skin_ids, edge=ratio/2 if bonded else .04,
                                     envelope=envelope if fill else None)
        if fill:
            from .edge_fill import plan
            plan(project,intervals,replaced,edge_report)
            for name in bodies:
                intervals[name] = intervals["core"]
            clipped = 0
        # Probe immediately inboard/outboard of drops and through the bore wall.
        from .finished_layers import probes_for
        if not project.tip_shape:
            extra,_ = probes_for(part,project,dict(upper=0., lower=0.))
            refined.extend(row for row in extra if row[1] == "bore")
            for ply in project.layers:
                for r in (ply.start,ply.end):
                    if 0 < r < 1:
                        for sign in (-1,1):
                            rr = r + sign*.015/project.span_mm
                            if 0 < rr < 1:
                                refined.append((rr,"drop",(0,rr*project.span_mm,0),(0,0,1)))
    if bonded and not finished:
        for label in ("closeout-leading", "closeout-trailing"):
            bodies[label] = envelope if fill else bodies["core"]
    cq = kernel()
    box = bounds(part)
    bore = cq.Solid.makeCylinder(project.bore_diameter_mm/2, box[5]-box[2]+2,
                                 (0,project.root_bore_offset_mm,box[2]-1))
    net = part.Volume(1.e-8)
    record["solids"]["finished-blade.step"]["volume_mm3"] = net
    gross = write_schedule(stage, project, net)
    mass = volume = 0.
    reopened = {}
    parts = list(bodies.items())
    for name, rows in parts:
        shape = rows if finished or name=="trailing-insert" else single(
            enclose(rows,name,intervals.get(name),skin_ids).cut(bore),name)
        if insert and name=="closeout-trailing":
            from .edge_insert import make_insert
            shape,plug,spec,rings = make_insert(shape,project,options.insert_cover_mm)
            parts.append(("trailing-insert",plug))
        body = checked_step(stage,name,shape.transformShape(plane.rG),record,adaptive=True)
        reopened[name] = body.transformShape(plane.fG)
        item = record["solids"][name+".step"]
        if name in ("core","trailing-insert"):
            item.update(material=project.fill_material or "unassigned void",density_kg_m3=project.fill_density_kg_m3)
        elif name.startswith("closeout"):
            item.update(material=film.material, density_kg_m3=film.density_kg_m3, kind="closeout",
                        source=film.source, revision=film.revision)
        else:
            ply = project.layers[int(name.split("-")[1])-1]
            item.update(material=ply.material,density_kg_m3=ply.density_kg_m3, angle_deg=ply.angle_deg)
            item["ply"] = ply.record()
            item["kind"] = ply.kind
        item["mass_g"] = item["volume_mm3"]*item["density_kg_m3"]*1.e-6
        mass += item["mass_g"]
        volume += item["volume_mm3"]
    error = abs(volume/net-1)
    if not math.isfinite(error) or error > .01:
        raise ValueError(f"Layer volume differs from finished STEP by {error:.3%}.")
    record["laminate"] = dict(volume_error=error, measured_mass_g=mass, nominal_mass_g=gross["blade_mass_g"],
                              compressed_samples=clipped, method="Depth along matched section pairs, tapered drops, "
                              "15% depth reserved for core. Edge thinning is illustrative. No drape or fit certification.")
    if insert:
        from .edge_insert import verify_insert
        verify_insert(stage,spec,rings,reopened,project)
        spec["baseline_mass_g"] = mass+spec["mass_saved_g"]
        record["laminate"]["insert"] = spec
        from .drape import survey
        record["laminate"]["drape"] = survey(stage,project,edge_report,options.drop_length_mm)
    totals = materials(record["solids"], gross, net)
    table(stage/"material-balance.csv", totals)
    if fill:
        from .edge_fill import classify_limits, write_design, depth_audit
        write_design(stage,project,edge_report,replaced,record["solids"])
        depths = depth_audit(stage,project,edge_report,reopened,options.drop_length_mm/project.span_mm)
        edge_report["depth_screen"] = depths
        if matched:
            covered,unresolved = classify_limits(part,reopened,limits)
            edge_report["verified_resin_columns"] = covered
            diagnostics.extend(unresolved)
    if diagnostics:
        fields = ("span_fraction","side","ply","index_from_trailing_edge","condition","retained_fraction")
        if finished:
            fields += ("x_mm","y_mm")
        table(stage/"layer-limits.csv", [dict(zip(fields,row)) for row in diagnostics])
        retained = [row for row in diagnostics if row[5] != ""]
        if retained:
            record["laminate"]["worst_retained"] = dict(zip(fields,min(retained,key=lambda row:row[5])))
    audit = audit_sections(stage, part, reopened, probes)
    record["laminate"].update(materials=totals, sections=audit)
    record["status"] = "Layer study - inspect edge thinning and mass comparison"
    audit["review_limit_mm"] = .001
    worst = max(audit["max_overlap_mm"],audit["max_gap_mm"],audit["max_excess_mm"])
    if audit["unresolved"] or worst > audit["review_limit_mm"]:
        record["status"] = "HOLD - inspect layer-sections.csv for stack discrepancies or missed probes"
    if refined:
        detail = audit_sections(stage, part, reopened, refined, filename="layer-refined.csv")
        record["laminate"]["refinement"] = detail
        if detail["unresolved"] or max(detail["max_overlap_mm"],detail["max_gap_mm"],detail["max_excess_mm"]) > audit["review_limit_mm"]:
            record["status"] = "HOLD - inspect layer-refined.csv near bores and drops"
    if finished:
        from .finished_layers import volume_check
        stack = record["laminate"]
        stack.update(method="Finished STEP, local Z offsets, outside in, upper first. "
                     "Thin regions terminate at the envelope. Inspect the edge treatment.",
                     terminated_samples=sum(row[4] == "edge termination" for row in diagnostics), depth_mm=depth)
        record["status"] = ("HOLD - inspect edge termination and remaining thickness"
                            if diagnostics and not record["status"].startswith("HOLD") else record["status"])
        try:
            if fill:
                # Avoid a second geometry conversion on coincident STEP seams.
                # Audit in the exact saved frame. Line probes use blade coordinates.
                from .tooling import read_single_step
                exported = {name:read_single_step(stage/(name+".step")) for name in reopened}
                check = volume_check(read_single_step(stage/"finished-blade.step"),exported,sequential=True)
                check["frame"] = "original STEP coordinates"
            else:
                check = volume_check(part,reopened)
            stack["intersections"] = check
            if max(check[key] for key in ("overlap_mm3","excess_mm3","missing_mm3")) > check["review_limit_mm3"]:
                record["status"] = "HOLD - finished ply volume discrepancy"
        except (ValueError,RuntimeError) as exc:
            stack["intersection_error"] = str(exc)
            record["status"] = "HOLD - unresolved volume intersection"
    if normal:
        record["laminate"].update(method="Local outer normal projection, capped at twice nominal depth. "
                                   "15% depth reserved for core. No drape or fit certification.")
    if bonded:
        record["laminate"].update(
            **stats, closeout_fraction=ratio,
            method="Section spline normal offsets with bounded fallback, 15% residual depth at thin edges. "
                   "Closeout bands follow root chord fractions.",
            adhesive_mass_g=sum(item["mass_g"] for item in record["solids"].values()
                                if item.get("kind") in ("adhesive", "closeout")))
    if matched:
        record["laminate"].update(method="Matched STEP spline control nets with tapered drops and shared interfaces. "
            "Compression reserves 15% of depth at paired poles. " +
            ("Normal projection capped at twice nominal depth. " if normal or bonded else "Section depth. ") +
            ("Closeouts follow root chord fractions. " if bonded else "") + "Inspect skin and trim thickness.")
        if normal:
            record["laminate"].update(stats)
    if fill:
        stack = record["laminate"]
        # These projection counts describe the pre-trim stack. Chord fractions
        # of the actual leading and trailing bands are reported individually.
        edge_report["original_normal_samples"] = stack.pop("normal_samples")
        if stack.pop("fallback_samples") != edge_report["original_fallback_samples"]:
            raise ValueError("Unaccounted normal fallback in the retained stack.")
        edge_report["minimum_root_fraction"] = stack.pop("closeout_fraction")
        stack.update(edge_fill=edge_report,
            method="Ply stack trimmed to the shared uncompressed chord band. Full-depth resin at both edges. "
                   "Review adhesive suitability, ply terminations and measured mass.")
        if depths["thin"] or depths["unresolved"] or depths["unmeasured_plies"]:
            record["status"] = "HOLD - inspect missing or thin retained sections in ply-depth.csv"
        if not record["status"].startswith("HOLD"):
            record["status"] = "Study only - inspect full-depth edge fill and ply terminations"
    if insert:
        stack["method"] = ("Stack trimmed at both edges. A sealed trailing core insert replaces part of the "
                           "bulk adhesive. Review the measured jacket cover, ply ends and fabric deformation.")
        if not record["status"].startswith("HOLD"):
            record["status"] = "Study only - inspect trailing insert, coverage and ply ends"
    if clipped and not record["status"].startswith("HOLD"):
        record["status"] = "HOLD - inspect layer-limits.csv for local compression"
