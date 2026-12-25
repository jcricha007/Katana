"""Concept-only closed-loop propellers derived from the current propeller design."""
import csv
import hashlib
import math
from pathlib import Path
import tempfile

from .cfd import _publish_directory
from .model import fingerprint, OperatingPoint, loop_dimensions, loop_chords
from .pose import cad_pose_hash, collective_angle
from .session import Document, json_bytes
from .tooling import kernel, checked_step, single, package_options


def sections(project, options, collective):
    gap,_,root,bend = loop_dimensions(project,options)
    out_root, back_root, out_tip, back_tip = loop_chords(project, options)
    grid = sorted({root,bend,*(s.radius_fraction*project.span_mm for s in project.stations
                              if root < s.radius_fraction*project.span_mm < bend)})
    # Keep the legacy wire set for uniform arms. Sample the new hub flare
    # and taper on both arms, merging any coincident station planes.
    if project.loop_flare_mm or out_tip != out_root or back_tip != back_root:
        for i in (1, 2, 3, 4, 5, 6, 8, 12, 16, 20, 22, 23):
            y = root + (bend-root)*i/24
            if all(abs(y-other) > 1.e-5 for other in grid):
                grid.append(y)
        grid.sort()
    reach = project.loop_bend_mm or gap
    path = [(y,0.) for y in grid]
    path.extend((bend+reach*math.sin(i*math.pi/20),i*math.pi/20) for i in range(1,20))
    path.extend((y,math.pi) for y in reversed(grid))
    frames = []
    for y,a in path:
        u = y/project.span_mm
        angle = project.stations[0].twist_deg
        ratio = project.stations[0].thickness_ratio
        for s,t in zip(project.stations,project.stations[1:]):
            if s.radius_fraction <= u <= t.radius_fraction:
                f = (u-s.radius_fraction)/(t.radius_fraction-s.radius_fraction)
                angle = s.twist_deg+f*(t.twist_deg-s.twist_deg)
                ratio = s.thickness_ratio+f*(t.thickness_ratio-s.thickness_ratio)
                break
        x,y_dir = math.cos(a),math.sin(a)
        blend = (1-x)/2
        span = min(1., max(0., (y-root)/(bend-root)))
        taper = span**2*(3-2*span)
        f = max(0., 1-4*span)
        flare = project.loop_flare_mm*f*f*(3-2*f)
        outbound = out_root+(out_tip-out_root)*taper
        returning = back_root+(back_tip-back_root)*taper
        half = (outbound+(returning-outbound)*blend+flare)/2
        upper = project.outbound_ratio or ratio
        lower = project.return_ratio or ratio
        ratio = upper+(lower-upper)*blend
        bias = project.return_twist_deg*blend
        beta = math.radians(angle+collective+bias)*x
        if reach != gap:
            # The section plane stays perpendicular to the elliptical path.
            norm = math.hypot(reach*x, gap*y_dir)
            x,y_dir = reach*x/norm, gap*y_dir/norm
        tangent = (-y_dir,x,0)
        major = (x*math.cos(beta),y_dir*math.cos(beta),-math.sin(beta))
        frames.append((half,half*ratio,(gap*math.cos(a),y,0),tangent,major))
    return frames, (project.hub_radius_mm+bend)/2


def write_loop_csv(writer, project, collective):
    """Construction frames in the first loop's local, unmirrored coordinates."""
    frames,_ = sections(project,project,collective)
    arm = (len(frames)-19)//2
    writer.writerow(("arm","profile","chord_mm","thickness_mm","x_mm","y_mm","z_mm",
                     "tangent_x","tangent_y","tangent_z","chord_x","chord_y","chord_z",
                     "hand","azimuth_deg","collective_deg","hub_fillet_mm"))
    for i,(a,b,point,tangent,major) in enumerate(frames):
        side = "outbound" if i < arm else "bend" if i < arm+19 else "return"
        writer.writerow((side,project.loop_profile,2*a,2*b,*point,*tangent,*major,project.prop_hand,
                         project.azimuth_deg,collective,project.loop_blend_mm))


def section_points(frame, profile):
    # Rounded asymmetric chord distribution, symmetric about its chord line.
    a,b,origin,(tx,ty,_),(x,y,z) = frame
    minor = (ty*z,-tx*z,tx*y-ty*x)
    bias = .35 if profile == "airfoil" else 0.
    peak = 2*bias/(1+math.sqrt(1+8*bias*bias))
    scale = math.sqrt(1-peak*peak)*(1+bias*peak)
    for i in range(64):
        t = math.tau*i/64
        u,v = math.cos(t),math.sin(t)*(1+bias*math.cos(t))/scale
        yield tuple(c+a*d*u+b*n*v for c,d,n in zip(origin,(x,y,z),minor))


def preview_sections(project, collective):
    frames,_ = sections(project,project,collective)
    return tuple(tuple(section_points(frame,project.loop_profile)) for frame in frames)


def build_loop(project, options, collective):
    cq = kernel()
    frames,radius = sections(project,options,collective)
    if project.loop_profile == "ellipse":
        wires = [cq.Wire.makeEllipse(*frame) for frame in frames]
    else:
        wires = [cq.Wire.assembleEdges([cq.Edge.makeSpline(
            [cq.Vector(*point) for point in section_points(f,project.loop_profile)],periodic=True)])
            for f in frames]
    # Keep a common seam through the bend. Automatic wire reordering can
    # silently twist a closed ellipse by half a turn on the return arm.
    from OCP.BRepOffsetAPI import BRepOffsetAPI_ThruSections
    loft = BRepOffsetAPI_ThruSections(True, True)
    loft.CheckCompatibility(False)
    for wire in wires:
        loft.AddWire(wire.wrapped)
    loft.Build()
    if not loft.IsDone():
        raise ValueError("Loop loft failed. Adjust spacing or pitch.")
    arm = single(cq.Shape.cast(loft.Shape()), "Loop")
    h = project.hub_thickness_mm
    hub = cq.Solid.makeCylinder(project.hub_radius_mm,h,(0,0,-h/2))
    loops = [arm.rotate((0,0,0),(0,0,1),360*i/project.blade_count) for i in range(project.blade_count)]
    body = single(hub.fuse(*loops),"Loop assembly")
    if project.loop_blend_mm:
        joints = [e for e in body.Edges() if e.geomType()=="BSPLINE" and
                  all(abs(math.hypot(*e.positionAt(t).toTuple()[:2])-project.hub_radius_mm)<1.e-4
                      for t in (.15,.45,.85))]
        if len(joints)<2*project.blade_count:
            raise ValueError("Unable to identify all loop roots for the fillet.")
        try:
            body = single(body.fillet(project.loop_blend_mm,joints),"Blended loop roots")
        except Exception as exc:
            raise ValueError("Loop hub fillet failed. Reduce radius or increase root clearance.") from exc
    drill = cq.Solid.makeCylinder(project.bore_diameter_mm/2,h+2,(0,0,-h/2-1))
    body = single(body.cut(drill),"Drilled loop assembly")
    if project.prop_hand == "left":
        body = body.mirror("YZ")
    return body.rotate((0,0,0),(0,0,1),project.azimuth_deg), radius


def verify_windows(measured, count, phase, spacing, radius, *, hub, bend):
    if measured.isInside((0,0,0)) or not all(s.Closed() for s in measured.Shells()):
        raise ValueError("The bore or shell failed STEP verification.")
    for i in range(count):
        a = math.radians(phase+360*i/count)
        for sign in (-1,0,1):
            x = sign*spacing/2
            point = (x*math.cos(a)-radius*math.sin(a),x*math.sin(a)+radius*math.cos(a),0)
            if measured.isInside(point) != bool(sign):
                raise ValueError("Loop window failed STEP readback.")
    # Trace the actual mid-plane material on every loop. Measure the straight
    # passage separately from the intentional closure at the bend.
    from .cad_sections import LineSection
    from .bend_clearance import measure
    reader = LineSection(measured)
    extent = measured.BoundingBox().DiagonalLength*2
    windows = []
    for i in range(count):
        a = math.radians(phase+360*i/count)
        radial = (-math.sin(a),math.cos(a),0.)
        across = (math.cos(a),math.sin(a),0.)
        center = reader.intervals((0,0,0), radial, extent)
        outward = [(u,v) for u,v in center if u > 0]
        if len(outward) != 2 or abs(outward[0][1]-hub) > .001 or outward[1][0] <= bend:
            raise ValueError("The loop opening does not run from hub to bend.")
        end = outward[1][0]
        samples = []
        for j in range(1,20):
            y = hub+(bend-hub)*j/16 if j <= 16 else bend+(end-bend)*(j-16)/4
            cuts = reader.intervals(tuple(y*v for v in radial), across, extent)
            left = max((v for _,v in cuts if v < 0), default=None)
            right = min((u for u,_ in cuts if u > 0), default=None)
            if (left is None or right is None or any(u <= 0 <= v for u,v in cuts)
                    or (j <= 16 and not all(any(u < x < v for u,v in cuts)
                                           for x in (-spacing/2,spacing/2)))):
                raise ValueError(f"Loop {i+1} blocked or missing an arm at radius {y:.4f} mm.")
            samples.append(dict(radius_mm=y,opening_mm=right-left, region="arms" if j<=16 else "bend"))
        minimum = min(samples[:16], key=lambda s:s["opening_mm"])
        # Challenge an uninterrupted rectangular opening across the entire
        # shaft direction, including obstructions above or below Z=0.
        width = min(spacing*.25,minimum["opening_mm"]*.5)
        box = kernel().Solid.makeBox(width,bend-hub-.002,extent,
                                     (-width/2,hub+.001,-extent/2))
        intrusion = measured.intersect(box.rotate((0,0,0),(0,0,1),phase+360*i/count))
        if not intrusion.isValid() or intrusion.Solids():
            raise ValueError(f"Loop {i+1} fails the full-depth {width:.3f} mm passage check.")
        try:
            turning = measure(measured,phase+360*i/count,hub,bend,end,width,extent)
        except (ValueError,RuntimeError) as exc:
            raise ValueError(f"Loop {i+1} bend inspection failed. {exc}") from exc
        windows.append(dict(loop=i+1, length_mm=end-hub, minimum_arm_opening_mm=minimum["opening_mm"],
                            bend_clearance=turning,
                            verified_passage_mm=width, radial_limits_mm=[hub+.001,bend-.001],
                            minimum_radius_mm=minimum["radius_mm"], sections=samples))
    critical = min((dict(row,loop=w["loop"]) for w in windows for row in w["bend_clearance"]["sections"]),
                   key=lambda row:row["opening_mm"])
    return dict(plane_z_mm=0., windows=windows, verified_passage_mm=min(w["verified_passage_mm"] for w in windows),
                smallest_sampled_bend=critical,
                verified_bend_passage_mm=min(w["bend_clearance"]["verified_passage_mm"] for w in windows),
                minimum_arm_opening_mm=min(row["minimum_arm_opening_mm"] for row in windows))


def export_loop(project, output, operating_point=None, options=None, *, operation):
    if project.family != "fpv-tri-blade" or project.boss_height_mm or project.bolt_count or project.root_fillet_mm:
        raise ValueError("Select a propeller with a plain hub, without bolt pattern, boss or fillets.")
    operating = operating_point or OperatingPoint()
    dest = Path(output).absolute()
    if dest.exists() or dest.is_symlink():
        raise FileExistsError("Choose a new toroidal study directory.")
    identity = dict(operation=operation, revision=3, geometry_hash=project.geometry_hash(),
                    cad_pose_hash=cad_pose_hash(project,operating), options=package_options(options,operation))
    record = dict(identity, package_hash=fingerprint(identity), solids={}, units="mm",
                  status="Toroidal concept only - inspect loop sections before use",
                  method="Ruled elliptical sections, parallel arms and 20 bend intervals. Uses span, hub, bore, "
                  "blade count, hand, station twist, arm chord and thickness settings, hub flare, azimuth and collective. "
                  "Replaces conventional airfoil, chord, sweep, dihedral and tip. Excludes material assignments.")
    with tempfile.TemporaryDirectory(dir=dest.parent,prefix=".katana-loop-") as folder:
        stage = Path(folder)
        body, radius = build_loop(project,options,collective_angle(operating))
        measured = checked_step(stage,"toroidal",body,record,adaptive=True)
        record["loop_openings"] = verify_windows(measured,project.blade_count,project.azimuth_deg,
            options.loop_spacing_mm,radius,hub=project.hub_radius_mm,bend=2*radius-project.hub_radius_mm)
        record["windows_checked"] = project.blade_count
        with (stage/"bend-clearance.csv").open("w",encoding="utf8",newline="") as stream:
            writer = csv.DictWriter(stream,fieldnames=("loop","fraction","radius_mm","left_mm","right_mm",
                "opening_mm","centered_mm","closure_radius_mm","strip_start_mm","strip_end_mm","strip_width_mm"))
            writer.writeheader()
            for window in record["loop_openings"]["windows"]:
                bend = window["bend_clearance"]
                for j,row in enumerate(bend["sections"]):
                    line = dict(row,loop=window["loop"],closure_radius_mm=bend["closure_radius_mm"])
                    if j:
                        line.update({"strip_"+k:v for k,v in bend["strips"][j-1].items()})
                    writer.writerow(line)
        (stage/"project.katana").write_bytes(json_bytes(Document(project,operating).to_dict()))
        record["files"] = {p.name:dict(sha256=hashlib.sha256(p.read_bytes()).hexdigest(), bytes=p.stat().st_size)
                           for p in stage.iterdir()}
        (stage/"manifest.json").write_bytes(json_bytes(record))
        _publish_directory(stage,dest)
    return {k:record[k] for k in ("status","package_hash","geometry_hash","cad_pose_hash","units",
                                   "loop_openings")} | {"output":str(dest)}
