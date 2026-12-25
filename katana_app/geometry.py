"""Shared blade sections, inspection previews and verified STEP exchange.

Coordinates are millimetres: +Y is the first blade's radial direction, +X is
chordwise, +Z is the rotor axis. Section twist uses a configurable local chord-fraction axis before assembly placement.
The inexpensive preview uses the *same* section samples as the CAD loft. Its
hub and bore outlines are inspection aids; only the kernel performs booleans.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import math
import os
from pathlib import Path
import tempfile
import threading
from typing import TYPE_CHECKING
from .hardware import has_spindle_grips, root_fit
from .planform import effective_stations, tip_radial_offset
from .pose import collective_angle, cad_pose_hash, pitch_point, pitch_entities

if TYPE_CHECKING:
    from .model import Project

_KERNEL_LOCK = threading.Lock()
FRAME = "+Y reference-blade radial before placement; +X chordwise; +Z rotor axis; millimeters"
PREVIEW_NOTE = ("Sampled section preview; hub and bore outlines show intent. "
                "STEP export performs solid booleans and independent readback.")


@dataclass(frozen=True)
class PreviewMesh:
    vertices: tuple[tuple[float, float, float], ...]
    edges: tuple[tuple[int, int], ...]
    faces: tuple[tuple[int, ...], ...]
    bounds: tuple[float, float, float, float, float, float]
    stats: dict


def _profile_points(project: Project):
    points = tuple((float(x), float(y)) for x, y in project.airfoil.coordinates)
    if len(points) > 1 and points[0] == points[-1]:
        points = points[:-1]
    points = tuple(p for i, p in enumerate(points) if i == 0 or p != points[i - 1])
    if len(points) < 4 or not all(math.isfinite(v) for p in points for v in p):
        raise ValueError("An airfoil needs at least four finite outline points.")
    height = max(p[1] for p in points) - min(p[1] for p in points)
    if height <= 1e-8:
        raise ValueError("The airfoil outline has zero thickness.")
    # Start at the upper trailing edge. Both input winding directions work;
    # this gives each loft wire the same two surface curves and TE closure.
    start = max(range(len(points)), key=lambda i: (points[i][0], points[i][1]))
    points = points[start:] + points[:start]
    if points[1][1] < points[-1][1]:
        points = (points[0],) + tuple(reversed(points[1:]))
    return points, height


def section_profiles(project):
    stations = effective_stations(project)
    if project.airfoil_sections:
        from .airfoils import blended_profiles
        return tuple((profile, station.thickness_ratio) for station, profile in zip(stations, blended_profiles(project, stations)))
    return (_profile_points(project),) * len(stations)


def sample_sections(project: Project, operating_point=None):
    """Return section samples interpolated by the CAD loft's surface curves."""
    sections = []
    for station, (profile, profile_height) in zip(effective_stations(project), section_profiles(project)):
        theta = math.radians(station.twist_deg)
        cs, sn = math.cos(theta), math.sin(theta)
        points = []
        for px, pz in profile:
            axis = (project.twist_axis_fraction - .25) * station.chord_mm
            x = (px - project.twist_axis_fraction) * station.chord_mm
            z = pz * station.chord_mm * station.thickness_ratio / profile_height
            points.append((x * cs + z * sn + station.sweep_mm + axis,
                           station.radius_fraction * project.span_mm + tip_radial_offset(project, station.radius_fraction, px),
                           -x * sn + z * cs + station.dihedral_mm))
        sections.append(tuple(pitch_point(project,p,collective_angle(operating_point)) for p in points))
    return tuple(sections)


def _rotate(point, angle):
    x, y, z = point
    cs, sn = math.cos(angle), math.sin(angle)
    return x * cs - y * sn, x * sn + y * cs, z


def _bounds(vertices):
    return tuple(min(p[i] for p in vertices) for i in range(3)) + tuple(
        max(p[i] for p in vertices) for i in range(3))


def expected_solid_count(project):
    if project.family != "rc-heli-blade":
        return 1
    blades_and_hub = 2 * project.blade_count + 1 if project.hardware else project.blade_count
    if not project.swashplate:
        return blades_and_hub
    if has_spindle_grips(project):
        from .hardware import spindle_names
        blades_and_hub = project.blade_count + len(spindle_names(project))
    return blades_and_hub + len(plate_bodies(project.swashplate.plate, paired=True))


def place_blade_point(project, point, blade_index=0, collective_deg=0):
    x, y, z = pitch_point(project,point,collective_deg)
    if project.prop_hand == "left":
        x = -x
    if project.family == "rc-heli-blade":
        angle = math.radians(project.precone_deg)
        y, z = y*math.cos(angle)-z*math.sin(angle), y*math.sin(angle)+z*math.cos(angle)
        y += project.root_offset_mm
    return _rotate((x, y, z), math.radians(project.azimuth_deg)+2*math.pi*blade_index/project.blade_count)


def transform_blade_entities(occ, project, entities, blade_index=0, collective_deg=0):
    pitch_entities(occ,project,entities,collective_deg)
    if project.precone_deg:
        occ.rotate(entities,0,0,0,1,0,0,math.radians(project.precone_deg))
    if project.root_offset_mm:
        occ.translate(entities,0,project.root_offset_mm,0)
    angle=math.radians(project.azimuth_deg)+2*math.pi*blade_index/project.blade_count
    if angle:
        occ.rotate(entities,0,0,0,0,0,1,angle)


def _build_bodies(gmsh, project, collective_deg=0, *, diagnostics=None):
    """Place a checked blade or fused propeller; detached blades remain bodies."""
    occ = gmsh.model.occ
    if project.loop_spacing_mm:
        from .toroidal import build_loop
        body,_ = build_loop(project,project,collective_deg)
        with tempfile.TemporaryDirectory(prefix="katana-loop-") as folder:
            path = str(Path(folder)/"loop.brep")
            body.exportBrep(path)
            solids = occ.importShapes(path,highestDimOnly=True)
        if len(solids)!=1 or solids[0][0]!=3:
            raise ValueError("Loop propeller did not form a single solid.")
        return _validate_assembly(gmsh,solids)
    base = _build_solid(gmsh, project, collective_deg if project.family=="fpv-tri-blade" else 0)
    solids = [base]
    if project.family == "rc-heli-blade":
        if diagnostics is not None:
            from .root_quality import root_joints
            station_y = effective_stations(project)[1].radius_fraction*project.span_mm
            diagnostics["root_surface"] = root_joints(gmsh.model, base, project, station_y)
        for i in range(1, project.blade_count):
            solids.extend(occ.copy([base]))
        for i, solid in enumerate(solids):
            transform_blade_entities(occ,project,[solid],i,collective_deg)
    else:
        if project.prop_hand == "left":
            occ.mirror(solids, 1, 0, 0, 0)
        if project.azimuth_deg:
            occ.rotate(solids, 0, 0, 0, 0, 0, 1, math.radians(project.azimuth_deg))
    if project.hardware:
        from .hardware import build_hardware
        solids.extend(build_hardware(gmsh,project,collective_deg))
    if project.swashplate:
        from .swashplate import build_plate
        mount = project.swashplate
        solids.extend(build_plate(gmsh, mount.plate, mount.drop_mm, project.azimuth_deg, project, collective_deg))
    return _validate_assembly(gmsh, solids)


def _validate_assembly(gmsh, solids):
    occ = gmsh.model.occ
    if len(solids) > 1:
        # Keep both operands, and prevent OCCT from altering their shared
        # edges. Deleting fresh copies on every pair scales poorly on heads.
        option = "Geometry.OCCBooleanNonDestructive"
        previous = gmsh.option.getNumber(option)
        try:
            gmsh.option.setNumber(option, 1)
            _check_pairs(occ, solids)
        finally:
            gmsh.option.setNumber(option, previous)
    occ.synchronize()
    if sorted(gmsh.model.getEntities(3)) != sorted(solids):
        raise RuntimeError("Unexpected bodies remain after assembly placement.")
    return solids


def _check_pairs(occ, solids):
    boxes = [occ.getBoundingBox(*body) for body in solids]
    for i, first in enumerate(solids):
        for j, second in enumerate(solids[i+1:], i+1):
            if any(boxes[i][axis+3] < boxes[j][axis] or boxes[j][axis+3] < boxes[i][axis]
                   for axis in range(3)):
                continue
            overlap, _ = occ.intersect([first], [second], removeObject=False, removeTool=False)
            interfering = any(dim==3 and occ.getMass(dim,tag)>1e-7 for dim,tag in overlap)
            if interfering:
                raise ValueError(f"Assembly components {i+1} and {j+1} intersect. Check root offset, grip gap and swashplate drop.")
            # A contained operand can itself be the common shape. Never
            # delete an input body, even below the volume threshold.
            residue = [shape for shape in overlap if shape not in solids]
            if residue:
                occ.remove(residue, recursive=True)


def _measure_bodies(gmsh, solids, *, checked_blend=False):
    measurements = [_measure(gmsh, solid, checked_blend=checked_blend) for solid in solids]
    bounds = tuple(min(m[1][i] for m in measurements) for i in range(3)) + tuple(
        max(m[1][i] for m in measurements) for i in range(3, 6))
    bodies = [{"volume_mm3": volume, "bounds_mm": list(body_bounds), "face_count": faces}
              for volume, body_bounds, faces in measurements]
    return sum(m[0] for m in measurements), bounds, sum(m[2] for m in measurements), bodies


def preview_geometry(project: Project, operating_point=None) -> PreviewMesh:
    """Fast sampled preview, independent of Gmsh and suitable for UI edits.

It intentionally reports that boolean subtraction/fusion is pending; an
inspection rendering is not evidence of watertight CAD or export acceptance.
"""
    collective = collective_angle(operating_point)
    if project.loop_spacing_mm:
        from .toroidal import preview_sections
        sections = preview_sections(project,collective)
    else:
        sections = sample_sections(project)
    vertices, edges, faces = [], [], []
    blade_count = project.blade_count
    n = len(sections[0])
    for blade in range(blade_count):
        offset = len(vertices)
        for ring in sections:
            vertices.extend(place_blade_point(project,p,blade,0 if project.loop_spacing_mm else collective) for p in ring)
        for row in range(len(sections)):
            base = offset + row * n
            edges.extend((base + i, base + (i + 1) % n) for i in range(n))
            if row:
                previous = base - n
                # Show a sparse set of spanwise lines; every panel is retained.
                stride = max(1, n // 12)
                edges.extend((previous + i, base + i) for i in range(0, n, stride))
                faces.extend((previous + i, previous + (i + 1) % n,
                              base + (i + 1) % n, base + i) for i in range(n))
        faces.append(tuple(offset + i for i in reversed(range(n))))
        faces.append(tuple(offset + (len(sections) - 1) * n + i for i in range(n)))

    if project.prop_hand == "left":
        faces = [face[::-1] for face in faces]

    segments = 96 if project.family == "fpv-tri-blade" else 48

    def ring(radius, z, cy=0.0, segments=segments, blade_index=None, cx=0.0):
        start = len(vertices)
        vertices.extend((cx + radius * math.cos(2 * math.pi * i / segments),
                         cy + radius * math.sin(2 * math.pi * i / segments), z)
                        for i in range(segments))
        if blade_index is not None:
            vertices[start:] = [place_blade_point(project, p, blade_index, collective) for p in vertices[start:]]
        edges.extend((start + i, start + (i + 1) % segments) for i in range(segments))
        return start

    bore = project.bore_diameter_mm / 2
    if project.family == "fpv-tri-blade":
        bottom = -project.hub_thickness_mm / 2
        top = project.hub_thickness_mm / 2
        outer_low = ring(project.hub_radius_mm, bottom, segments=segments)
        outer_high = ring(project.hub_radius_mm, top, segments=segments)
        inner_low, inner_high = ring(bore, bottom), ring(bore, top)
        for i in range(segments):
            j = (i + 1) % segments
            faces.extend(((outer_low + i, outer_low + j, outer_high + j, outer_high + i),
                          (inner_low + j, inner_low + i, inner_high + i, inner_high + j),
                          (outer_high + i, outer_high + j, inner_high + j, inner_high + i),
                          (outer_low + j, outer_low + i, inner_low + i, inner_low + j)))
        edges.extend((outer_low + i, outer_high + i) for i in range(0, segments, segments//4))
        if project.boss_height_mm:
            lo = ring(project.boss_radius_mm, top)
            hi = ring(project.boss_radius_mm, top+project.boss_height_mm)
            inner = ring(bore, top+project.boss_height_mm)
            for i in range(segments):
                j = (i+1)%segments
                faces.extend(((lo+i, lo+j, hi+j, hi+i), (hi+i, hi+j, inner+j, inner+i),
                              (inner_high+j, inner_high+i, inner+i, inner+j)))
            edges.extend((lo+i, hi+i) for i in range(0, segments, 12))
        for x, y in project.bolt_centers():
            if project.prop_hand == "left":
                x = -x
            x, y, _ = _rotate((x, y, 0), math.radians(project.azimuth_deg))
            for level in (bottom, top):
                ring(project.bolt_diameter_mm/2, level, y, cx=x)
    else:
        # Root-hole outlines on nominal root thickness. Exact intersection is
        # calculated by the CAD boolean and visible in cad_preview_geometry.
        root = project.stations[0]
        half = root.chord_mm * root.thickness_ratio / 2
        for blade_index in range(blade_count):
            ring(bore, root.dihedral_mm - half, project.root_bore_offset_mm, blade_index=blade_index)
            ring(bore, root.dihedral_mm + half, project.root_bore_offset_mm, blade_index=blade_index)
    def append_mesh(points, lines, panels):
        offset = len(vertices)
        vertices.extend(points)
        edges.extend((a + offset, b + offset) for a, b in lines)
        faces.extend(tuple(i + offset for i in face) for face in panels)

    if project.hardware:
        from .hardware import preview_hardware
        append_mesh(*preview_hardware(project, collective))
    if project.swashplate:
        from .swashplate import preview_plate
        mount = project.swashplate
        append_mesh(*preview_plate(mount.plate, mount.drop_mm, project.azimuth_deg, project, collective))
    return PreviewMesh(tuple(vertices), tuple(edges), tuple(faces), _bounds(vertices), {
        "representation": "toroidal" if project.loop_spacing_mm else "sampled_sections", "blade_count": blade_count,
        "section_count": len(sections), "units": "mm", "note": PREVIEW_NOTE,
        "geometry_hash": project.geometry_hash(), "cad_pose_hash": cad_pose_hash(project,operating_point), "collective_deg": collective_angle(operating_point),
    })


def _load_gmsh():
    try:
        import gmsh
    except (ImportError, OSError) as exc:
        raise RuntimeError("STEP export requires Gmsh 4.15.2. Install Katana's CAD dependencies. "
                           f"Gmsh could not load: {exc}") from exc
    return gmsh


def _root_blend(gmsh, project, solid):
    """Blend blade/hub seams on props or both rims of the helicopter root bore."""
    occ = gmsh.model.occ
    occ.synchronize()
    prop = project.family == "fpv-tri-blade"
    curves = set()
    for dim, tag in gmsh.model.getBoundary([solid], oriented=False):
        if gmsh.model.getType(dim, tag) != "Cylinder":
            continue
        for _, edge in gmsh.model.getBoundary([(dim, tag)], oriented=False):
            if gmsh.model.getType(1, edge) == "Line":
                continue
            a, b = gmsh.model.getParametrizationBounds(1, edge)
            x, y, z = gmsh.model.getValue(1, edge, (a+b)/2)
            if prop:
                if (abs(math.hypot(x, y)-project.hub_radius_mm) > 1.e-4 or
                        abs(abs(z)-project.hub_thickness_mm/2) < 1.e-5):
                    continue
            elif abs(math.hypot(x, y-project.root_bore_offset_mm)-project.bore_diameter_mm/2) > 1.e-4:
                continue
            curves.add(edge)
    if not curves:
        raise ValueError("No suitable root edges for a fillet. Check the hub and blade overlap.")
    original = occ.getMass(*solid)
    try:
        result = occ.fillet([solid[1]], sorted(curves), [project.root_fillet_mm])
    except Exception as exc:
        raise ValueError("Root fillet failed. Reduce the radius or adjust the root section.") from exc
    if (len(result) != 1 or result[0][0] != 3 or
            abs(occ.getMass(*result[0])-original) < 1.e-8):
        raise ValueError("Root fillet did not form one changed solid. Reduce the radius.")
    return result


def _round_shoulders(gmsh, project, blade, sections, extent):
    """Round both external corners in the first planform strip."""
    occ = gmsh.model.occ
    radius = project.shoulder_radius_mm
    if any(abs(s.twist_deg) > 20 for s in effective_stations(project)[:2]):
        raise ValueError("Keep root strip twist within ±20 degrees for shoulder rounds.")
    root, next_row = sections[:2]
    dy = next_row[0][1]
    if project.loft_mode != "ruled" and (len(sections)<3 or sections[2][0][1]-dy > 4*dy):
        raise ValueError("Smooth shoulder rounds need a third section within four root strip lengths.")
    if radius < .1 or radius >= min(dy, (max(root)[0]-min(root)[0])*.4):
        raise ValueError("Shoulder radius must fit within the first strip and root chord.")
    for side, extreme in ((1,min),(-1,max)):
        x = extreme(root)[0]
        slope = side*(extreme(next_row)[0]-x)/dy
        if slope > 1.e-8:
            raise ValueError("Shoulder rounds need an outward flaring or straight root.")
        if project.shoulder_style in ("quintic","septic"):
            from .shoulder import make_cutter
            cutter = make_cutter(occ, x, side, slope, radius, extent,project.shoulder_style)
        else:
            norm = math.hypot(1, slope)
            # Clear exact tangencies by 0.1 micron so both cutters intersect the
            # loft transversally. Keep the requested cylinder radius unchanged.
            inset = radius-.0001
            cx = x+side*inset*(norm+slope)
            end = inset*(1+slope/norm)
            start = min(cx, x-side*(radius+1))
            width = abs(cx-x)+radius+1
            box = occ.addBox(start, -1, -extent, width, end+1, 2*extent)
            keep = occ.addCylinder(cx,inset,-extent-1,0,0,2*extent+2,radius)
            cutter,_ = occ.cut([(3,box)],[(3,keep)])
        # A small trim can change the integration error on a long spline
        # more than the volume removed. Measure the corner itself instead.
        corner,_ = occ.intersect(occ.copy(blade), occ.copy(cutter))
        removed = sum(occ.getMass(dim, tag) for dim,tag in corner if dim == 3)
        if corner:
            occ.remove(corner, recursive=True)
        if not math.isfinite(removed) or removed <= 1.e-9:
            raise ValueError("Shoulder cutter misses the blade. Adjust the radius.")
        blade,_ = occ.cut(blade,cutter)
        if len(blade) != 1 or blade[0][0] != 3:
            raise ValueError("Shoulder trim failed. Reduce the radius.")
    occ.synchronize()
    walls = [tag for _,tag in gmsh.model.getBoundary(blade, oriented=False)
             if gmsh.model.getType(2,tag) == "Cylinder"]
    if project.shoulder_style == "circular" and len(walls) < 2:
        raise ValueError("Both shoulder rounds must create cylindrical faces.")
    return blade


def _build_solid(gmsh, project, collective_deg=0, *, sections=None):
    occ = gmsh.model.occ
    wires = []
    if sections is None:
        sections = sample_sections(project)
    profile, _ = section_profiles(project)[0]
    leading = min(range(len(profile)), key=lambda i: profile[i][0])
    if leading < 2 or len(profile) - leading < 3:
        raise ValueError("Airfoil needs upper and lower surfaces in perimeter order.")
    finite_trailing_edge = abs(profile[0][0] - profile[-1][0]) < 1e-8
    if project.loft_mode != "ruled":
        from .loft import build
        blade = build(occ, project, sections, leading, finite_trailing_edge)
    else:
        for station, section in zip(effective_stations(project), sections):
            if not project.airfoil_sections and getattr(project.airfoil, "kind", "coordinates") == "legacy-ellipse":
                # v1/v2 files were analytic OpenCASCADE ellipses. Replacing those
                # curves with interpolated samples changes the loft and volume, so
                # migrations retain the original construction exactly.
                angle = math.radians(station.twist_deg)
                cx = (.5-project.twist_axis_fraction) * station.chord_mm * math.cos(angle) + station.sweep_mm + (project.twist_axis_fraction-.25)*station.chord_mm
                cy = station.radius_fraction * project.span_mm
                cz = -(.5-project.twist_axis_fraction) * station.chord_mm * math.sin(angle) + station.dihedral_mm
                ellipse = occ.addEllipse(cx, cy, cz, station.chord_mm / 2,
                                         station.chord_mm * station.thickness_ratio / 2,
                                         zAxis=[0, -1, 0], xAxis=[1, 0, 0])
                if angle:
                    occ.rotate([(1, ellipse)], cx, cy, cz, 0, 1, 0, angle)
                wires.append(occ.addWire([ellipse], checkClosed=True))
                continue
            points = [occ.addPoint(*point) for point in section]
            upper = occ.addSpline(points[:leading + 1])
            lower = occ.addSpline(points[leading:] if finite_trailing_edge
                                  else points[leading:] + [points[0]])
            curves = [upper, lower]
            if finite_trailing_edge:
                curves.append(occ.addLine(points[-1], points[0]))
            wires.append(occ.addWire(curves, checkClosed=True))
        blade = occ.addThruSections(wires, makeSolid=True, makeRuled=True)
    if len(blade) != 1 or blade[0][0] != 3:
        raise RuntimeError("Blade sections did not produce one solid. Check the station geometry.")
    if project.family == "fpv-tri-blade":
        pitch_entities(occ,project,blade,collective_deg)
        blades = list(blade)
        for i in range(1, project.blade_count):
            copied = occ.copy(blade)
            occ.rotate(copied, 0, 0, 0, 0, 0, 1, 2 * math.pi * i / project.blade_count)
            blades.extend(copied)
        hub = occ.addCylinder(0, 0, -project.hub_thickness_mm / 2,
                              0, 0, project.hub_thickness_mm, project.hub_radius_mm)
        solids, _ = occ.fuse([(3, hub)], blades)
        if len(solids) == 1 and project.root_fillet_mm:
            solids = _root_blend(gmsh, project, solids[0])
        if project.boss_height_mm:
            boss = occ.addCylinder(0, 0, project.hub_thickness_mm/2, 0, 0,
                                   project.boss_height_mm, project.boss_radius_mm)
            solids, _ = occ.fuse(solids, [(3, boss)])
        bore_y = 0.0
    else:
        solids = blade
        bore_y = project.root_bore_offset_mm
    if len(solids) != 1 or solids[0][0] != 3:
        raise RuntimeError("Blades must overlap the hub and form a single connected solid.")
    extent = max(project.span_mm, project.hub_thickness_mm + project.boss_height_mm,
                 *(abs(p[2]) for section in sections for p in section)) + 10
    if project.shoulder_radius_mm:
        solids = _round_shoulders(gmsh, project, solids, sections, extent)
    before_cut = occ.getMass(*solids[0])
    bore = occ.addCylinder(0, bore_y, -extent, 0, 0, 2 * extent,
                           project.bore_diameter_mm / 2)
    if project.shoulder_radius_mm and project.root_fillet_mm:
        # Locate the periodic seam on the span side of the same circular bore.
        # The chord-side seam can leave an unorientable fillet after STEP transfer.
        occ.rotate([(3, bore)], 0, bore_y, 0, 0, 0, 1, math.pi/2)
    solids, _ = occ.cut(solids, [(3, bore)])
    if len(solids) != 1 or solids[0][0] != 3:
        raise RuntimeError("The mounting bore split or removed the solid. Check root and bore sizes.")
    after_cut = occ.getMass(*solids[0])
    if before_cut - after_cut <= max(1e-8, abs(before_cut) * 1e-10):
        # Different integration partitions on a high-order trimmed surface
        # can obscure a small cut. Verify the cylindrical wall and open axis.
        occ.synchronize()
        walls = [tag for dim, tag in gmsh.model.getBoundary(solids, oriented=False)
                 if gmsh.model.getType(dim, tag) == "Cylinder"]
        if (project.family != "rc-heli-blade" or project.loft_mode == "ruled" or
                not walls or not any(occ.getMass(2, tag) > 1.e-6 for tag in walls) or
                gmsh.model.isInside(3, solids[0][1], [0, bore_y, project.stations[0].dihedral_mm])):
            raise RuntimeError("The mounting bore misses the solid. Adjust its position or root geometry.")
    if project.family == "rc-heli-blade" and project.root_fillet_mm:
        solids = _root_blend(gmsh, project, solids[0])
    if project.bolt_count:
        drills = [(3, occ.addCylinder(x, y, -extent, 0, 0, 2*extent, project.bolt_diameter_mm/2))
                  for x, y in project.bolt_centers()]
        solids, _ = occ.cut(solids, drills)
        if len(solids) != 1 or solids[0][0] != 3:
            raise ValueError("Hub drilling split the propeller.")
    occ.synchronize()
    if gmsh.model.getEntities(3) != solids:
        raise RuntimeError("Unexpected extra solid bodies remain after CAD construction.")
    # Interpolation points and loft construction wires are inputs, not exported
    # product geometry. Keep only entities owned by the finished B-rep.
    owned = {3: set(solids)}
    for dimension in (2, 1, 0):
        owned[dimension] = {(dim, abs(tag)) for dim, tag in gmsh.model.getBoundary(
            list(owned[dimension + 1]), combined=False, oriented=False, recursive=False)}
    for dimension in (2, 1, 0):
        unused = [entity for entity in gmsh.model.getEntities(dimension)
                  if entity not in owned[dimension]]
        if unused:
            occ.remove(unused, recursive=False)
    occ.synchronize()
    return solids[0]


def _measure(gmsh, solid, *, checked_blend=False):
    volume = gmsh.model.occ.getMass(*solid)
    bounds = tuple(gmsh.model.occ.getBoundingBox(*solid))
    if not math.isfinite(volume) or volume <= 0 or not all(math.isfinite(v) for v in bounds):
        raise RuntimeError("CAD solid has invalid volume or bounds.")
    faces = gmsh.model.getBoundary([solid], oriented=False, recursive=False)
    if not faces or any(dim != 2 for dim, _ in faces):
        raise RuntimeError("CAD solid has no closed boundary faces.")
    # Every boundary edge of a closed solid belongs to an even number of its
    # oriented face boundaries. Combined boundary of all faces must be empty.
    naked = gmsh.model.getBoundary(faces, combined=True, oriented=True, recursive=False)
    for dim, tag in naked:
        # OCCT reports a degenerate trim at each spherical pole. It has
        # neither length nor distinct endpoints. Never ignore an open seam.
        edge = abs(tag)
        ends = gmsh.model.getBoundary([(dim, edge)], combined=False)
        if (dim == 1 and len(ends) == 2 and ends[0] == ends[1]
                and gmsh.model.getType(1, edge) == "Unknown"
                and abs(gmsh.model.occ.getMass(1, edge)) < (3.e-5 if checked_blend else 1.e-10)):
            continue
        raise RuntimeError("CAD solid contains unpaired boundary edges.")
    return volume, bounds, len(faces)


def _initialize(gmsh):
    if gmsh.isInitialized():
        raise RuntimeError("The CAD kernel is already in use. Run Katana CAD jobs in an isolated worker.")
    gmsh.initialize([], readConfigFiles=False)
    gmsh.option.setNumber("General.Terminal", 0)
    gmsh.option.setString("Geometry.OCCTargetUnit", "MM")


def export_step(project: Project, path, *, overwrite=False, operating_point=None) -> dict:
    """Build, independently reimport, then atomically publish a STEP solid.

No file is published before the round-trip has passed. The report identifies
the captured input revision and exact STEP bytes; unit display preference does
not change geometry or STEP units.
"""
    layout = ("blades, integrated hub/forks and retention pins" if project.hardware else
              "detached helicopter blades; hub/grips not included" if project.family == "rc-heli-blade"
              else "fused propeller and hub")
    if has_spindle_grips(project):
        from .hardware import spindle_names
        layout = "blades, " + ", ".join(spindle_names(project))
    if project.swashplate:
        layout += ", " + ", ".join(plate_bodies(project.swashplate.plate, paired=True))
    collective = collective_angle(operating_point)
    metadata = {"geometry_hash": project.geometry_hash(), "cad_pose_hash": cad_pose_hash(project, operating_point),
                "collective_deg": collective, "loft_mode": project.loft_mode, "body_layout": layout,
                "shoulder_radius_mm": project.shoulder_radius_mm,
                "shoulder_style": project.shoulder_style if project.shoulder_radius_mm else None,
                "root_strip": "ruled with matched span derivative" if project.shoulder_radius_mm and project.loft_mode!="ruled" else None,
                "prop_hand": project.prop_hand if project.family == "fpv-tri-blade" else None,
                "root_fillet_mm": project.root_fillet_mm, "tangent_scale": project.tangent_scale,
                "root_tangent": project.root_tangent, "tip_tangent": project.tip_tangent,
                "bolt_count": project.bolt_count}
    if project.loop_spacing_mm:
        from .toroidal import sections
        _,radius = sections(project,project,collective)
        metadata.update(body_layout="toroidal propeller and hub",loft_mode="ruled loop",
                        loop_check=(project.blade_count,project.azimuth_deg,project.loop_spacing_mm,radius,project.hub_radius_mm))

    def build(gmsh):
        solids = _build_bodies(gmsh, project, collective, diagnostics=metadata)
        if project.hardware:
            metadata["root_fit"] = root_fit(gmsh.model.occ, project, solids)
        return solids

    return _checked_step(path, overwrite, build, expected_solid_count(project), project.span_mm, metadata, project)


def plate_bodies(plate, paired=False):
    from .swashplate import CyclicHead, GuidedPlate, LinkedPlate, TailSlider, TwoBladeHead
    if isinstance(plate, TailSlider):
        from .tail_rotor import part_names
        return part_names(plate, paired)
    if isinstance(plate, LinkedPlate):
        from .linked_head import part_names
        return part_names(paired, guided=isinstance(plate, GuidedPlate),
                          servo_head=isinstance(plate, TwoBladeHead), cyclic=isinstance(plate, CyclicHead))
    return ("rotating ring", "bearing envelope", "stationary ring")


def export_swashplate_step(plate, path, *, overwrite=False):
    from .swashplate import build_plate
    names = plate_bodies(plate)
    metadata = {"geometry_hash": plate.geometry_hash(), "body_layout": ", ".join(names)}
    return _checked_step(path, overwrite, lambda gmsh: _validate_assembly(gmsh, build_plate(gmsh, plate)),
                         len(names), max(plate.outer_mm, plate.height_mm), metadata)


def _integrate_bodies(solids, records, *, mapped=None):
    """Use adaptive integration for every trimmed body, independent of import order."""
    from .tooling import bounds
    if not records or len(solids) != len(records):
        raise ValueError("Body count changed during mass integration.")
    remaining = list(records)
    for solid in solids:
        if not solid.isValid() or not all(shell.Closed() for shell in solid.Shells()):
            raise ValueError("Adaptive integration requires a valid closed body.")
        volume = solid.Volume(1.e-8)
        if not math.isfinite(volume) or volume <= 0:
            raise ValueError("Invalid integrated body volume.")
        box = bounds(solid)
        def error(item):
            return max(abs(a-b) for a,b in zip(box, item["bounds_mm"]))
        item = min(remaining, key=error)
        # These records describe the same shapes through two kernel bindings.
        # Reject a questionable association before comparing STEP and source.
        scale = max(box[i+3]-box[i] for i in range(3))
        if len(records) > 1 and (error(item) > .05*scale or
                any(other is not item and error(other) <= error(item)+1.e-6 for other in remaining)):
            raise ValueError("Cannot match the integrated body to its CAD bounds.")
        if mapped is not None:
            mapped[item["id"]] = solid
        item["volume_mm3"] = volume
        remaining.remove(item)
    return math.fsum(item["volume_mm3"] for item in records)


def _checked_step(path, overwrite, build, count, size_mm, metadata, project=None):
    output = Path(path)
    if output.suffix.lower() not in {".step", ".stp"}:
        raise ValueError("Use a .step or .stp filename.")
    if output.exists() and not overwrite:
        raise FileExistsError(f"Output exists: {output}")
    if not output.parent.is_dir():
        raise FileNotFoundError(f"Output folder does not exist: {output.parent}")
    gmsh = _load_gmsh()
    with _KERNEL_LOCK, tempfile.TemporaryDirectory(prefix=".katana-step-", dir=output.parent) as folder:
        staged = Path(folder) / "validated.step"
        _initialize(gmsh)
        try:
            gmsh.model.add("katana-source")
            solids = build(gmsh)
            source_volume, source_bounds, _, source_bodies = _measure_bodies(gmsh, solids)
            adaptive = metadata.get("loop_check") or metadata.get("shoulder_radius_mm") or metadata.get("prop_hand") == "left"
            if adaptive:
                # Trimmed spline integration depends on the kernel's face partition.
                # Compare adaptive mass properties on both sides of STEP transfer.
                from .tooling import kernel
                brep = Path(folder)/"reference.brep"
                gmsh.write(str(brep))
                reference = kernel().Shape.importBrep(str(brep))
                source_volume = _integrate_bodies(reference.Solids(), source_bodies)
                if metadata.get("loop_check"):
                    from .tooling import bounds as tight_bounds
                    source_bounds = source_bodies[0]["bounds_mm"] = tight_bounds(reference)
            gmsh.write(str(staged))
            blend = bool(metadata.get("root_fillet_mm") or metadata.get("shoulder_radius_mm"))
            if blend or adaptive:
                from .tooling import kernel
                # Require closed, valid shells before accepting the tiny closed
                # pole trims OCCT creates at rolling-ball blend corners.
                check = kernel().importers.importStep(str(staged)).solids().vals()
                if (len(check) != count or any(not s.isValid() or s.Volume() <= 0 or
                        not all(shell.Closed() for shell in s.Shells()) for s in check)):
                    raise ValueError("Invalid fillet or mirrored body on STEP readback. Check the geometry.")
                if "loop_check" in metadata:
                    from .toroidal import verify_windows
                    args = metadata.pop("loop_check")
                    metadata["loop_openings"] = verify_windows(check[0], *args[:4],
                        hub=args[4], bend=2*args[3]-args[4])
                    metadata["windows_checked"] = args[0]
                else:
                    metadata["fillet_readback" if blend else "mirror_readback"] = "CadQuery valid solids and closed shells"
            relative = 1.e-5 if blend else 1.e-7
            # A fresh CAD model reads the exchange file, never the source tags.
            gmsh.model.add("katana-readback")
            gmsh.model.occ.importShapes(str(staged), highestDimOnly=True)
            gmsh.model.occ.synchronize()
            volumes = gmsh.model.getEntities(3)
            if len(volumes) != count:
                raise RuntimeError("STEP readback changed the expected body count.")
            volume, bounds, face_count, bodies = _measure_bodies(gmsh, volumes, checked_blend=blend)
            if adaptive:
                volume = _integrate_bodies(check, bodies)
                if "loop_openings" in metadata:
                    bounds = bodies[0]["bounds_mm"] = tight_bounds(check[0])
            if not math.isclose(volume, source_volume, rel_tol=relative, abs_tol=1e-6):
                raise RuntimeError("STEP readback changed the solid volume.")
            tolerance = max(.0002 if blend else 1e-5, size_mm * 1e-7)
            if any(abs(a - b) > tolerance for a, b in zip(bounds, source_bounds)):
                raise RuntimeError("STEP readback changed the solid bounds.")
            unmatched = list(bodies)
            if project is not None:
                from .components import components
                labels = components(project)
            for index,original in enumerate(source_bodies):
                match = next((body for body in unmatched if math.isclose(body["volume_mm3"], original["volume_mm3"], rel_tol=relative, abs_tol=1e-6)
                              and all(abs(a-b) <= tolerance for a,b in zip(body["bounds_mm"], original["bounds_mm"]))), None)
                if match is None:
                    raise RuntimeError("STEP readback changed an individual body.")
                unmatched.remove(match)
                if project is not None:
                    match.update(labels[index])
                    if index == 0 and project.family == "rc-heli-blade":
                        from .root_quality import root_joints
                        # Restore the local blade axes in the independent readback model.
                        occ = gmsh.model.occ
                        copy = occ.copy([volumes[bodies.index(match)]])
                        occ.rotate(copy,0,0,0,0,0,1,-math.radians(project.azimuth_deg))
                        occ.translate(copy,0,-project.root_offset_mm,0)
                        occ.rotate(copy,0,0,0,1,0,0,-math.radians(project.precone_deg))
                        pitch_entities(occ,project,copy,-metadata["collective_deg"])
                        occ.synchronize()
                        y = effective_stations(project)[1].radius_fraction * project.span_mm
                        metadata["step_surface"] = root_joints(gmsh.model,copy[0],project,y)
                        if project.tip_shape:
                            from .tip_quality import compare
                            metadata["tip_comparison"] = compare(metadata["root_surface"]["tip_skin"],
                                                                 metadata["step_surface"]["tip_skin"])
            report = {
                "schema_version": 1, **metadata,
                "units": "mm", "coordinate_frame": FRAME,
                "kernel": "Gmsh/OpenCASCADE", "gmsh_version": gmsh.__version__,
                "solid_count": len(solids), "face_count": face_count, "bodies": bodies,
                "bounds_mm": list(bounds), "volume_mm3": volume,
                "source_volume_mm3": source_volume, "source_bounds_mm": list(source_bounds),
                "validation": "STEP reimport: expected closed bodies; matching individual and aggregate bounds and volume",
                "preview_note": PREVIEW_NOTE,
            }
        finally:
            gmsh.finalize()
        payload = staged.read_bytes()
        if not payload.startswith(b"ISO-10303-21;"):
            raise RuntimeError("CAD writer did not produce a STEP exchange file.")
        report.update(sha256=hashlib.sha256(payload).hexdigest(), bytes=len(payload), path=str(output))
        with staged.open("rb+") as handle:
            os.fsync(handle.fileno())
        if overwrite:
            os.replace(staged, output)
        elif os.name == "nt":
            # Windows rename is an atomic no-replace operation and works on
            # managed folders which prohibit creation of hard links.
            os.rename(staged, output)
        else:
            # Hard-link publication is atomic and refuses a raced existing
            # destination; staging is on the same filesystem as the output.
            os.link(staged, output)
        return report


def cad_preview_geometry(project: Project, operating_point=None) -> PreviewMesh:
    """Kernel-tessellated boundary including the actual hub joins and bores.

This heavier optional preview is suitable for a captured background job. It
does not replace STEP readback or receiving-CAD acceptance.
"""
    if project.loop_spacing_mm:
        # Tessellate the exact loop body directly. Re-meshing its thin bend
        # faces in Gmsh can stall the interactive solid preview.
        from .toroidal import build_loop, verify_windows
        from .tooling import bounds as box
        collective = collective_angle(operating_point)
        body,radius = build_loop(project,project,collective)
        openings = verify_windows(body,project.blade_count,project.azimuth_deg,project.loop_spacing_mm,radius,
                                  hub=project.hub_radius_mm,bend=2*radius-project.hub_radius_mm)
        points,triangles = body.tessellate(.02,.15)
        edges = set()
        for edge in body.Edges():
            samples = edge.sample(32)[0]
            start = len(points)
            points.extend(samples)
            edges.update((i,i+1) for i in range(start,len(points)-1))
            if edge.IsClosed():
                edges.add((len(points)-1,start))
        if not triangles or not edges:
            raise ValueError("Loop tessellation produced no visible geometry.")
        from .components import components
        data = dict(volume_mm3=body.Volume(1.e-8),bounds_mm=box(body),face_count=len(body.Faces()),
                    face_start=0,mesh_faces=len(triangles),**components(project)[0])
        return PreviewMesh(tuple(p.toTuple() for p in points),tuple(sorted(edges)),tuple(triangles),
                           tuple(data["bounds_mm"]),dict(**data,representation="cad_boundary",units="mm",
                           solid_count=1,bodies=[data],loop_openings=openings,geometry_hash=project.geometry_hash(),
                           cad_pose_hash=cad_pose_hash(project,operating_point),collective_deg=collective,
                           note="Closed loop solid preview. STEP readback pending."))
    gmsh = _load_gmsh()
    with _KERNEL_LOCK:
        _initialize(gmsh)
        try:
            gmsh.model.add("katana-preview")
            diagnostics = {}
            solids = _build_bodies(gmsh, project, collective_angle(operating_point), diagnostics=diagnostics)
            volume, bounds, face_count, bodies = _measure_bodies(gmsh, solids)
            fit = root_fit(gmsh.model.occ, project, solids) if project.hardware else None
            gmsh.option.setNumber("Mesh.MinimumCirclePoints", 48)
            gmsh.option.setNumber("Mesh.MinimumCurvePoints", 4)
            gmsh.option.setNumber("Mesh.MeshSizeMin", max(0.04, project.span_mm / 300))
            gmsh.option.setNumber("Mesh.MeshSizeMax", max(0.15, project.span_mm / 65))
            if project.swashplate and project.swashplate.plate.version >= 2:
                # Preserve short socket rims even when the blade span is large.
                gmsh.option.setNumber("Mesh.MeshSizeMin", .12)
                gmsh.option.setNumber("Mesh.MeshSizeMax", 3)
                from .tail_rotor import is_tail
                if is_tail(project):
                    # A uniform blade-scale mesh can collapse the thin pitch rods.
                    controls = solids[-len(plate_bodies(project.swashplate.plate, paired=True)):]
                    points = gmsh.model.getBoundary(controls, combined=False, oriented=False, recursive=True)
                    gmsh.model.mesh.setSize(points, .55)
            gmsh.model.mesh.generate(2)
            tags, coords, _ = gmsh.model.mesh.getNodes()
            lookup = {int(tag): i for i, tag in enumerate(tags)}
            vertices = tuple(tuple(float(v) for v in coords[i:i + 3])
                             for i in range(0, len(coords), 3))
            from .components import components
            faces = []
            for solid,record,label in zip(solids,bodies,components(project),strict=True):
                record.update(label,face_start=len(faces))
                for _,surface in gmsh.model.getBoundary([solid],oriented=False):
                    types, _, node_lists = gmsh.model.mesh.getElements(2,surface)
                    for element_type, nodes in zip(types, node_lists):
                        _, dim, order, node_count, _, primary_count = gmsh.model.mesh.getElementProperties(element_type)
                        if dim != 2 or order != 1 or primary_count not in (3, 4):
                            raise RuntimeError("Unexpected CAD preview element type.")
                        faces.extend(tuple(lookup[int(node)] for node in nodes[i:i + primary_count])
                                     for i in range(0, len(nodes), node_count))
                record["mesh_faces"] = len(faces)-record["face_start"]
            edge_set = set()
            # Draw only CAD boundary curves in wireframe, not triangle seams.
            for _, tag in gmsh.model.getEntities(1):
                _, _, line_nodes = gmsh.model.mesh.getElements(1, tag)
                for nodes in line_nodes:
                    for i in range(0, len(nodes), 2):
                        edge_set.add(tuple(sorted((lookup[int(nodes[i])], lookup[int(nodes[i + 1])]))))
            return PreviewMesh(vertices, tuple(sorted(edge_set)), tuple(faces), bounds, {
                "representation": "cad_boundary", "units": "mm", "volume_mm3": volume,
                **diagnostics, "root_fit": fit,
                "solid_count": len(solids), "bodies": bodies,
                "face_count": face_count, "geometry_hash": project.geometry_hash(), "cad_pose_hash": cad_pose_hash(project,operating_point), "collective_deg": collective_angle(operating_point),
                "note": "CAD boundary preview with hub joins and mounting bores; STEP readback pending.",
            })
        finally:
            gmsh.finalize()
