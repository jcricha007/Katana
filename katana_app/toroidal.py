"""Concept-only closed-loop propellers derived from the current propeller design."""
import hashlib
import math
from pathlib import Path
import tempfile

from .cfd import _publish_directory
from .model import fingerprint, OperatingPoint
from .pose import cad_pose_hash, collective_angle
from .session import Document, json_bytes
from .tooling import kernel, checked_step, single, package_options


def build_loop(project, options, collective):
    cq = kernel()
    gap = options.loop_spacing_mm/2
    half = options.loop_chord_mm/2
    root = .64*project.hub_radius_mm
    bend = project.span_mm-gap-half
    if (half >= gap*.85 or bend <= project.hub_radius_mm or
            math.hypot(root,gap+half) >= project.hub_radius_mm or
            root <= project.bore_diameter_mm/2 or
            gap+half >= project.hub_radius_mm*math.sin(math.pi/project.blade_count)):
        raise ValueError("Reduce arm spacing or chord, or increase hub radius to clear the bore and adjacent loops.")
    grid = sorted({root,bend,*(s.radius_fraction*project.span_mm for s in project.stations
                              if root < s.radius_fraction*project.span_mm < bend)})
    path = [(y,0.) for y in grid]
    path.extend((bend+gap*math.sin(i*math.pi/20),i*math.pi/20) for i in range(1,20))
    path.extend((y,math.pi) for y in reversed(grid))
    wires = []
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
        beta = math.radians(angle+collective)*x
        tangent = (-y_dir,x,0)
        major = (x*math.cos(beta),y_dir*math.cos(beta),-math.sin(beta))
        wires.append(cq.Wire.makeEllipse(half,half*ratio,(gap*x,y,0),tangent,major))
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
    drill = cq.Solid.makeCylinder(project.bore_diameter_mm/2,h+2,(0,0,-h/2-1))
    body = single(body.cut(drill),"Drilled loop assembly")
    if project.prop_hand == "left":
        body = body.mirror("YZ")
    return body.rotate((0,0,0),(0,0,1),project.azimuth_deg), (project.hub_radius_mm+bend)/2


def export_loop(project, output, operating_point=None, options=None, *, operation):
    if project.family != "fpv-tri-blade" or project.boss_height_mm or project.bolt_count or project.root_fillet_mm:
        raise ValueError("Select a propeller with a plain hub, without bolt pattern, boss or fillets.")
    operating = operating_point or OperatingPoint()
    dest = Path(output).absolute()
    if dest.exists() or dest.is_symlink():
        raise FileExistsError("Choose a new toroidal study directory.")
    identity = dict(operation=operation, revision=1, geometry_hash=project.geometry_hash(),
                    cad_pose_hash=cad_pose_hash(project,operating), options=package_options(options,operation))
    record = dict(identity, package_hash=fingerprint(identity), solids={}, units="mm",
                  status="Toroidal concept only - inspect loop sections before use",
                  method="Ruled elliptical sections, parallel arms and 20 bend intervals. Uses span, hub, bore, "
                  "blade count, hand, station twist and thickness ratio, azimuth and collective. "
                  "Replaces airfoil, chord, sweep, dihedral and tip. Excludes material assignments.")
    with tempfile.TemporaryDirectory(dir=dest.parent,prefix=".katana-loop-") as folder:
        stage = Path(folder)
        body, radius = build_loop(project,options,collective_angle(operating))
        measured = checked_step(stage,"toroidal",body,record,adaptive=True)
        if measured.isInside((0,0,0)) or not all(s.Closed() for s in measured.Shells()):
            raise ValueError("The bore or shell failed STEP verification.")
        # Each window must remain open between two material samples.
        for i in range(project.blade_count):
            a = math.radians(project.azimuth_deg+360*i/project.blade_count)
            for sign in (-1,0,1):
                x = sign*options.loop_spacing_mm/2
                point = (x*math.cos(a)-radius*math.sin(a),x*math.sin(a)+radius*math.cos(a),0)
                if measured.isInside(point) != bool(sign):
                    raise ValueError("Loop window failed STEP readback.")
        record["windows_checked"] = project.blade_count
        (stage/"project.katana").write_bytes(json_bytes(Document(project,operating).to_dict()))
        record["files"] = {p.name:dict(sha256=hashlib.sha256(p.read_bytes()).hexdigest(), bytes=p.stat().st_size)
                           for p in stage.iterdir()}
        (stage/"manifest.json").write_bytes(json_bytes(record))
        _publish_directory(stage,dest)
    return {k:record[k] for k in ("status","package_hash","geometry_hash","cad_pose_hash","units")} | {"output":str(dest)}
