"""Neutral display geometry for the three-blade linked swashplate.

Generate one list of primitives for both wireframe inspection and solid CAD.
Lengths are millimetres. The moving frame uses blade azimuth about +Z.
"""
from dataclasses import dataclass, field
import math


def add(a, b):
    return tuple(x + y for x, y in zip(a, b))


def sub(a, b):
    return tuple(x - y for x, y in zip(a, b))


def scale(a, k):
    return tuple(x * k for x in a)


@dataclass(frozen=True)
class Cylinder:
    start: tuple
    end: tuple
    radius: float


@dataclass(frozen=True)
class Ball:
    center: tuple
    radius: float
    half_height: float | None = None


@dataclass
class Part:
    name: str
    solids: list = field(default_factory=list)
    cuts: list = field(default_factory=list)


def part_names(paired, guided=False):
    names = ["Mast", "Gimbal ball", "Rotating plate and pitch balls", "Stationary plate and control balls",
             "Bearing envelope"]
    for i in range(1, 4):
        names.extend([f"Pitch link {i}", f"Control link {i}"])
        if paired:
            names.append(f"Pitch horn {i}")
    names.extend(("Drive collar", "Lower scissor", "Upper scissor", "Plate pivot", "Knee pivot", "Collar pivot"))
    if guided:
        names.append("Control base and anti-rotation guide")
    return tuple(names)


def layout(plate, drop=0, azimuth=0, project=None, collective=0):
    """Describe the plate-centered assembly or its placement under the active hub."""
    from .swashplate import GuidedPlate
    p = plate
    parts = []
    high, low = -drop + p.spacing_mm / 2, -drop - p.spacing_mm / 2
    outer, globe, ball = p.outer_mm / 2, p.gimbal_mm / 2, p.ball_mm / 2
    sleeve = globe + 1.15
    fixed_id = sleeve + .55

    def part(name):
        item = Part(name)
        parts.append(item)
        return item

    def axial(bottom, top, radius):
        return Cylinder((0, 0, bottom), (0, 0, top), radius)

    def radial(angle, radius, z, lateral=0):
        a = math.radians(angle)
        return (lateral * math.cos(a) - radius * math.sin(a),
                lateral * math.sin(a) + radius * math.cos(a), z)

    def across(angle, radius, z, width, size, offset=0):
        return Cylinder(radial(angle, radius, z, offset - width / 2),
                        radial(angle, radius, z, offset + width / 2), size)

    mast_top = 6 if project else p.suggested_drop + 6
    part("Mast").solids.append(axial(mast_top - p.mast_length_mm, mast_top, p.mast_mm / 2))
    gimbal = part("Gimbal ball")
    gimbal.solids.append(Ball((0, 0, -drop), globe, 10))
    gimbal.cuts.append(axial(-drop - 11, -drop + 11, p.bore_mm / 2))

    upper = part("Rotating plate and pitch balls")
    upper.solids.extend([axial(low, high + 2, sleeve), axial(high - 2, high + 2, outer)])
    upper.cuts.append(Ball((0, 0, -drop), globe + .18))
    lower = part("Stationary plate and control balls")
    lower.solids.append(axial(low - 2, low + 6.9, outer))
    lower.cuts.append(axial(low - 3, low + 8, fixed_id))
    bearing = part("Bearing envelope")
    bearing.solids.append(axial(low + .1, low + 6.8, fixed_id - .05))
    bearing.cuts.append(axial(low, low + 7, sleeve + .05))

    def pickup(body, angle, r, z, size):
        point = radial(angle, r, z)
        body.solids.extend([
            Cylinder(radial(angle, outer - .8, z), radial(angle, r - 4.6, z), 1.95),
            Cylinder(radial(angle, r - 5.5, z), point, 1.25), Ball(point, size)])

    def rod(label, angle, r, z, end_z):
        link = part(label)
        direction = 1 if end_z > z else -1
        for level in (z, end_z):
            link.solids.append(Cylinder(radial(angle, r - 1.5, level),
                                        radial(angle, r + 1.5, level), ball + 1.45))
            link.cuts.append(Ball(radial(angle, r, level), ball + .13))
        link.solids.append(Cylinder(radial(angle, r, z + direction * (ball + .6)),
                                    radial(angle, r, end_z - direction * (ball + .6)), 1.35))

    def horn(index, angle, r, z):
        # The post terminates on the underside of the posed fork. Its length
        # depends on placement and does not imply a solved control linkage.
        from .geometry import place_blade_point
        h = project.hardware
        depth = h.grip_gap_mm / 2 + h.plate_thickness_mm
        local_y = 18 - project.root_offset_mm
        def on_fork(distance):
            return place_blade_point(project, (0, local_y, -depth - distance), index, collective)
        base, foot = on_fork(0), on_fork(2)
        elbow = (foot[0], foot[1], z)
        if foot[2] < z - .01:
            raise ValueError("Increase center drop to clear the posed pitch horns.")
        adapter = part(f"Pitch horn {index + 1}")
        corner = radial(angle, r - 6, z)
        tip = radial(angle, r, z)
        def boss(point):
            return Cylinder(add(point, (0, 0, -1.65)), add(point, (0, 0, 1.65)), 2.05)
        adapter.solids.extend([Cylinder(base, foot, 1.65),
                               Cylinder(add(foot, (0, 0, .4)), elbow, 1.5),
                               boss(elbow), Cylinder(elbow, corner, 1.45),
                               boss(corner), Cylinder(corner, tip, 1.25), Ball(tip, ball)])

    for i in range(3):
        pitch = azimuth + p.pitch_phase_deg + i * 120
        servo = p.servo_phase_deg + i * 120
        pr, sr = p.pitch_pcd_mm / 2, p.servo_pcd_mm / 2
        pickup(upper, pitch, pr, high, ball)
        pickup(lower, servo, sr, low, ball)
        rod(f"Pitch link {i + 1}", pitch, pr, high, high + p.upper_link_mm)
        rod(f"Control link {i + 1}", servo, sr, low, low - p.lower_link_mm)
        if project:
            horn(i, pitch, pr, high + p.upper_link_mm)

    # The separate anti-rotation pickup stays in the control frame.
    stop = p.servo_phase_deg + 180
    lower.solids.extend([Cylinder(radial(stop, outer - .6, low), radial(stop, outer + 5, low), 1.35),
                         Ball(radial(stop, outer + 5, low), 3)])

    # Two staggered drive links share a knee pin. The collar follows the mast.
    drive = azimuth + p.pitch_phase_deg + 60
    bottom = (outer + 5, high)
    knee = (outer + 10, high + p.upper_link_mm * .44)
    top = (11, high + p.upper_link_mm * .72)
    collar = part("Drive collar")
    collar.solids.append(axial(top[1] - 3, top[1] + 3, p.mast_mm / 2 + 2))
    collar.cuts.append(axial(top[1] - 4, top[1] + 4, p.mast_mm / 2 + .15))

    def pivot(body, point, lane):
        body.solids.append(across(drive, *point, 2.8, 3.2, lane))
        body.cuts.append(across(drive, *point, 4, 1.45, lane))

    for body, point, start, lane in ((upper, bottom, outer - 1, 1.7),
                                     (collar, top, p.mast_mm / 2 + .6, -1.7)):
        pivot(body, point, lane)
        body.solids.append(Cylinder(radial(drive, start, point[1], lane),
                                    radial(drive, point[0], point[1], lane), 1.3))
    for label, point, lane in (("Lower scissor", bottom, -1.7), ("Upper scissor", top, 1.7)):
        link = part(label)
        pivot(link, point, lane)
        pivot(link, knee, lane)
        link.solids.append(Cylinder(radial(drive, *point, lane), radial(drive, *knee, lane), 1.3))
    for label, point in (("Plate pivot", bottom), ("Knee pivot", knee), ("Collar pivot", top)):
        pin = part(label)
        pin.solids.extend([across(drive, *point, 7.6, 1.3), across(drive, *point, .8, 2.2, 3.7)])
    if isinstance(p, GuidedPlate):
        # All features below stay in the stationary frame, including the fork
        # on either side of the 6 mm anti-rotation pickup.
        base = part("Control base and anti-rotation guide")
        eye_z = low - p.lower_link_mm
        deck = eye_z - 9
        floor = deck - p.base_thickness_mm
        control_r = p.servo_pcd_mm / 2
        post_r = control_r + 7
        base.solids.append(axial(floor, deck, post_r + 5))
        base.cuts.append(axial(floor - 1, deck + 1, outer - 3))
        for i in range(3):
            angle = p.servo_phase_deg + 120 * i
            eye = radial(angle, control_r, eye_z)
            shoulder = radial(angle, post_r, eye_z)
            base.solids.extend([
                Cylinder(radial(angle, post_r, deck - 1), radial(angle, post_r, eye_z + 2), 2.5),
                Cylinder(shoulder, eye, 1.25), Ball(eye, ball)])
            base.cuts.append(Cylinder(radial(angle + 30, post_r, floor - 1),
                                      radial(angle + 30, post_r, deck + 1), 1.75))
        for direction in (-1, 1):
            lateral = direction * (3 + p.guide_gap_mm + 2)
            base.solids.append(Cylinder(radial(stop, outer + 5, deck - 1, lateral),
                                        radial(stop, outer + 5, low + 4, lateral), 2))
    return parts


def build(gmsh, parts):
    occ = gmsh.model.occ

    def solid(item):
        if isinstance(item, Cylinder):
            return (3, occ.addCylinder(*item.start, *sub(item.end, item.start), item.radius))
        if item.half_height:
            angle = math.asin(item.half_height / item.radius)
            return (3, occ.addSphere(*item.center, item.radius, angle1=-angle, angle2=angle))
        body = (3, occ.addSphere(*item.center, item.radius))
        x, y, _ = item.center
        if x or y:
            # Place the pole on the pickup axis, away from the socket rim.
            occ.rotate([body], *item.center, -y, x, 0, math.pi / 2)
        return body

    result = []
    for part in parts:
        items = [solid(item) for item in part.solids]
        if len(items) > 1:
            items, _ = occ.fuse(items[:1], items[1:])
        if part.cuts:
            items, _ = occ.cut(items, [solid(item) for item in part.cuts])
        if len(items) != 1 or items[0][0] != 3:
            raise ValueError(f"{part.name} must form a single solid. Check dimensions and placement.")
        result.extend(items)
    occ.synchronize()
    return result


def preview(parts):
    """Facets for quick inspection. Internal booleans are left to Solid preview."""
    vertices, edges, faces = [], [], []

    def cross(a, b):
        return (a[1]*b[2] - a[2]*b[1], a[2]*b[0] - a[0]*b[2], a[0]*b[1] - a[1]*b[0])

    def unit(a):
        return scale(a, 1 / math.hypot(*a))

    def surface(axis, levels, n, cut=False):
        normal = unit(axis)
        x = unit(cross(normal, (1, 0, 0) if abs(normal[0]) < .8 else (0, 1, 0)))
        y = cross(normal, x)
        start = len(vertices)
        for row, (center, radius) in enumerate(levels):
            base = len(vertices)
            for i in range(n):
                a = i * math.tau / n
                delta = add(scale(x, radius * math.cos(a)), scale(y, radius * math.sin(a)))
                vertices.append(add(center, delta))
                j = (i + 1) % n
                if row in (0, len(levels) - 1) or row == len(levels) // 2:
                    edges.append((base+i, base+j))
                if row:
                    if not cut:
                        faces.append((base-n+i, base-n+j, base+j, base+i))
                    if i % (n // 4) == 0:
                        edges.append((base-n+i, base+i))
        if not cut:
            faces.append(tuple(reversed(range(start, start + n))))
            faces.append(tuple(range(base, base+n)))

    for part in parts:
        for item in part.solids:
            if isinstance(item, Cylinder):
                surface(sub(item.end, item.start), [(item.start, item.radius), (item.end, item.radius)],
                        32 if item.radius > 6 else 12)
            else:
                extent = math.asin(item.half_height / item.radius) if item.half_height else math.pi / 2
                levels = []
                for i in range(-3, 4):
                    angle = i * extent / 3
                    center = add(item.center, (0, 0, item.radius * math.sin(angle)))
                    levels.append((center, item.radius * math.cos(angle)))
                surface((0, 0, 1), levels, 24 if item.radius > 6 else 12)
        for item in part.cuts:
            if isinstance(item, Cylinder) and item.radius < 6:
                surface(sub(item.end, item.start), [(item.start, item.radius), (item.end, item.radius)], 12, True)
            elif isinstance(item, Ball) and item.radius < 4:
                x, y, _ = item.center
                axis = unit((x, y, 0))
                r = math.sqrt(item.radius**2 - 1.5**2)
                surface(axis, [(add(item.center, scale(axis, d)), r) for d in (-1.5, 1.5)], 12, True)
    return vertices, edges, faces
