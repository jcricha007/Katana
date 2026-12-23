"""Neutral display geometry for linked swashplates.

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


def radial(angle, radius, z, lateral=0):
    a = math.radians(angle)
    return (lateral * math.cos(a) - radius * math.sin(a),
            lateral * math.sin(a) + radius * math.cos(a), z)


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


@dataclass(frozen=True)
class Prism:
    """Closed profile in a plane, extruded by a vector."""
    outline: tuple
    vector: tuple


@dataclass(frozen=True)
class Sleeve:
    """Open annular section on the mast axis."""
    bottom: float
    top: float
    outer: float
    inner: float


@dataclass(frozen=True)
class Case:
    """Rectangular stock with a local rotation about the mast axis."""
    center: tuple
    angle: float
    size: tuple

    def corners(self):
        a = math.radians(self.angle)
        w, d, h = scale(self.size, .5)
        return [add(self.center, (x*math.cos(a) - y*math.sin(a),
                                  x*math.sin(a) + y*math.cos(a), z))
                for z in (-h, h) for x, y in ((-w,-d), (w,-d), (w,d), (-w,d))]


@dataclass
class Part:
    name: str
    solids: list = field(default_factory=list)
    cuts: list = field(default_factory=list)
    group: str = "Ring stack"


INSPECTIONS = ("Full head", "Ring stack", "Pitch drive", "Servo bank")


def inspect_parts(parts, selection):
    """A display filter only. The solid builder always receives the full layout."""
    if selection not in INSPECTIONS:
        raise ValueError("Unknown head inspection selection.")
    if selection == "Full head":
        return parts
    # Hide the full length of the shaft so Fit can frame the selected parts.
    return [item for item in parts if item.group == selection]


def part_names(paired, guided=False, servo_head=False, cyclic=False):
    names = ["Mast", "Gimbal ball", "Rotating plate and pitch balls", "Stationary plate and control balls",
             "Bearing envelope"]
    for i in range(1, 4):
        pitch = not servo_head or i <= 2
        if pitch:
            names.append(f"Pitch link {i}")
        names.append(f"Control link {i}")
        if pitch and paired:
            names.append(f"Pitch horn {i}")
    names.append("Drive collar")
    for suffix in ("", " opposite") if servo_head else ("",):
        names.extend(label + suffix for label in
                     ("Lower scissor", "Upper scissor", "Plate pivot", "Knee pivot", "Collar pivot"))
    if guided:
        names.append("Control base and anti-rotation guide")
        if cyclic:
            names.append("Mast support bearing")
    if servo_head:
        for i in range(1, 4):
            names.extend((f"Servo housing {i}", f"Servo arm {i}"))
        if not paired:
            names.append("Rotor yoke and pitch horns")
    if cyclic:
        names.append("Bearing retainer")
        names.extend(f"Retainer screw {i}" for i in range(1, 4))
        names.extend(f"Servo mounting bolt {i}" for i in range(1, 7))
    return tuple(names)


def layout(plate, drop=0, azimuth=0, project=None, collective=0):
    """Describe the plate-centered assembly or its placement under the active hub."""
    from .swashplate import CyclicHead, GuidedPlate, TwoBladeHead
    from . import cyclic_head
    cyclic = isinstance(plate, CyclicHead)
    detailed = isinstance(plate, TwoBladeHead)
    p = plate
    travel = bool(cyclic and project and project.hardware and project.hardware.travel_fit)
    parts = []
    high, low = -drop + p.spacing_mm / 2, -drop - p.spacing_mm / 2
    outer, globe, ball = p.outer_mm / 2, p.gimbal_mm / 2, p.ball_mm / 2
    sleeve = globe + 1.15
    fixed_id = sleeve + .55

    def part(name, group="Ring stack"):
        item = Part(name, group=group)
        parts.append(item)
        return item

    def axial(bottom, top, radius):
        return Cylinder((0, 0, bottom), (0, 0, top), radius)

    def across(angle, radius, z, width, size, offset=0):
        return Cylinder(radial(angle, radius, z, offset - width / 2),
                        radial(angle, radius, z, offset + width / 2), size)

    mast_top = 6 if project else p.suggested_drop + 6
    part("Mast", "Mast").solids.append(axial(mast_top - p.mast_length_mm, mast_top, p.mast_mm / 2))
    gimbal = part("Gimbal ball")
    gimbal.solids.append(Ball((0, 0, -drop), globe, 10))
    gimbal.cuts.append(axial(-drop - 11, -drop + 11, p.bore_mm / 2))

    upper = part("Rotating plate and pitch balls")
    if cyclic:
        bore = p.bore_mm / 2
        if travel:
            bore = max(bore,p.mast_mm/2+1.8)
        upper.solids.extend([Sleeve(low, high + 1.2, sleeve, bore),
                             Sleeve(high - 2, high + 2, outer, sleeve - 1),
                             Sleeve(high + 1, high + 3.5, globe + .5, bore),
                             Sleeve(high + 3.2, high + 5.1, bore + 2, bore)])
    else:
        upper.solids.extend([axial(low, high + 2, sleeve), axial(high - 2, high + 2, outer)])
    upper.cuts.append(Ball((0, 0, -drop), globe + .18))
    lower = part("Stationary plate and control balls")
    bearing = part("Bearing envelope")
    if cyclic:
        lower.solids.extend([Sleeve(low - 2, low + 6.9, outer, fixed_id),
                             Sleeve(low - 1, low + .7, outer + .85, fixed_id),
                             Sleeve(low + 4.7, low + 6.9, outer + .65, fixed_id)])
        bearing.solids.append(Sleeve(low + .1, low + 6.8, fixed_id - .05, sleeve + .05))
    else:
        lower.solids.append(axial(low - 2, low + 6.9, outer))
        lower.cuts.append(axial(low - 3, low + 8, fixed_id))
        bearing.solids.append(axial(low + .1, low + 6.8, fixed_id - .05))
        bearing.cuts.append(axial(low, low + 7, sleeve + .05))

        if detailed:
            # Raised boss, stepped lower race and split-level retaining flange.
            upper.solids.append(axial(high + 1, high + 4, globe * .75))
            upper.cuts.append(axial(high, high + 5, p.bore_mm / 2))
            lower.solids.append(axial(low - .8, low + 1, outer + .9))
            lower.solids.append(axial(low + 4.5, low + 6.3, outer + .65))

    def pickup(body, angle, r, z, size):
        if cyclic:
            cyclic_head.pickup(body, angle, outer, r, z, size)
            return
        point = radial(angle, r, z)
        body.solids.extend([
            Cylinder(radial(angle, outer - .8, z), radial(angle, r - 4.6, z), 1.95),
            Cylinder(radial(angle, r - 5.5, z), point, 1.25), Ball(point, size)])

    def rod(label, angle, r, z, end_z):
        direction = 1 if end_z > z else -1
        link = part(label, "Pitch drive" if direction > 0 else "Servo bank")
        for level in (z, end_z):
            link.solids.append(Cylinder(radial(angle, r - 1.5, level),
                                        radial(angle, r + 1.5, level), ball + 1.45))
            link.cuts.append(Ball(radial(angle, r, level), ball + .13))
        if cyclic and direction > 0:
            cyclic_head.pitch_link(link, angle, r, z, end_z)
        elif cyclic:
            cyclic_head.turnbuckle(link, angle, r, z, end_z, ball, p.rod_diameter_mm)
        else:
            link.solids.append(Cylinder(radial(angle, r, z + direction * (ball + .6)),
                                        radial(angle, r, end_z - direction * (ball + .6)), 1.35))

    def horn(index, angle, r, z):
        # The post terminates on the underside of the posed fork. Its length
        # depends on placement and does not imply a solved control linkage.
        from .geometry import place_blade_point
        h = project.hardware
        depth = h.grip_gap_mm / 2 + h.plate_thickness_mm
        from .cyclic_rotor import horn_station
        local_y = (horn_station(project) if cyclic else 18) - project.root_offset_mm
        def on_fork(distance):
            return place_blade_point(project, (0, local_y, -depth - distance), index, collective)
        base, foot = on_fork(0), on_fork(2)
        elbow = (foot[0], foot[1], z)
        if foot[2] < z - .01:
            raise ValueError("Increase center drop to clear the posed pitch horns.")
        adapter = part(f"Pitch horn {index + 1}", "Pitch drive")
        corner = radial(angle, r - 6, z)
        tip = radial(angle, r, z)
        def boss(point):
            return Cylinder(add(point, (0, 0, -1.65)), add(point, (0, 0, 1.65)), 2.05)
        adapter.solids.extend([Cylinder(base, foot, 1.65),
                               Cylinder(add(foot, (0, 0, .4)), elbow, 1.5),
                               boss(elbow), cyclic_head.horn_web(elbow, corner) if cyclic else Cylinder(elbow, corner, 1.45),
                               boss(corner), Cylinder(corner, tip, 1.25), Ball(tip, ball)])

    pr, sr = p.pitch_pcd_mm / 2, p.servo_pcd_mm / 2
    for i in range(p.servo_count):
        servo = p.servo_phase_deg + i * 360 / p.servo_count
        pickup(lower, servo, sr, low, ball)
        if i < p.pitch_count:
            pitch = azimuth + p.pitch_phase_deg + i * 360 / p.pitch_count
            pickup(upper, pitch, pr, high, ball)
            rod(f"Pitch link {i + 1}", pitch, pr, high, high + p.upper_link_mm)
        rod(f"Control link {i + 1}", servo, sr, low, low - p.lower_link_mm)
        if project and i < p.pitch_count:
            horn(i, pitch, pr, high + p.upper_link_mm)

    # The separate anti-rotation pickup stays in the control frame.
    stop = p.servo_phase_deg + 180
    lower.solids.extend([Cylinder(radial(stop, outer - .6, low), radial(stop, outer + 5, low), 1.35),
                         Ball(radial(stop, outer + 5, low), 3)])

    # Two staggered drive links share a knee pin. The collar follows the mast.
    bottom = (outer + 5, high)
    knee = (outer + 10, high + p.upper_link_mm * .44)
    top = (11, high + p.upper_link_mm * .72)
    collar = part("Drive collar", "Pitch drive")
    if cyclic:
        collar.solids.append(Sleeve(top[1] - 3, top[1] + 3, p.mast_mm / 2 + 2, p.mast_mm / 2 + .15))
    else:
        collar.solids.append(axial(top[1] - 3, top[1] + 3, p.mast_mm / 2 + 2))
        collar.cuts.append(axial(top[1] - 4, top[1] + 4, p.mast_mm / 2 + .15))

    for suffix in ("", " opposite") if detailed else ("",):
        drive = azimuth + p.pitch_phase_deg + 180 / p.pitch_count + (180 if suffix else 0)
        def pivot(body, point, lane):
            body.solids.append(across(drive, *point, 2.8, 3.2, lane))
            relief = travel and point==bottom and lane<0
            body.cuts.append(across(drive, *point, 4, 1.85 if relief else 1.45, lane))

        for body, point, start, lane in ((upper, bottom, outer - 1, 1.7),
                                         (collar, top, p.mast_mm / 2 + .6, -1.7)):
            pivot(body, point, lane)
            body.solids.append(Cylinder(radial(drive, start, point[1], lane),
                                        radial(drive, point[0], point[1], lane), 1.3))
        for label, point, lane in (("Lower scissor", bottom, -1.7), ("Upper scissor", top, 1.7)):
            link = part(label + suffix, "Pitch drive")
            pivot(link, point, lane)
            pivot(link, knee, lane)
            if cyclic:
                cyclic_head.scissor(link, drive, point, knee, lane)
            else:
                link.solids.append(Cylinder(radial(drive, *point, lane), radial(drive, *knee, lane), 1.3))
        for label, point in (("Plate pivot", bottom), ("Knee pivot", knee), ("Collar pivot", top)):
            pin = part(label + suffix, "Pitch drive")
            # Stand the inboard head off the tilted lower strap.
            stand = .45 if travel and point==bottom else 0.
            pin.solids.extend([across(drive, *point, 7.6+stand, 1.3, -stand/2), across(drive, *point, .8, 2.2, 3.7)])
            if detailed:
                pin.solids.append(across(drive, *point, 1.1, 2.2, -3.85-stand))
                pin.cuts.append(across(drive, *point, .8, .95, 4.05))
    if cyclic:
        cyclic_head.servos(part, p, low, travel=travel)
    elif isinstance(p, GuidedPlate):
        # All features below stay in the stationary frame, including the fork
        # on either side of the 6 mm anti-rotation pickup.
        base = part("Control base and anti-rotation guide", "Servo bank")
        eye_z = low - p.lower_link_mm
        deck = eye_z - (p.servo_height_mm + 7 if detailed else 9)
        floor = deck - p.base_thickness_mm
        control_r = p.servo_pcd_mm / 2
        post_r = control_r + (p.servo_arm_mm + 6 if detailed else 7)
        base.solids.append(axial(floor, deck, outer + 9 if detailed else post_r + 5))
        base.cuts.append(axial(floor - 1, deck + 1, outer - 3))
        for i in range(3):
            angle = p.servo_phase_deg + 120 * i
            eye = radial(angle, control_r, eye_z)
            if detailed:
                # Separate case and output arm leave a visible joint at the spline.
                r = control_r + p.servo_arm_mm
                inner = outer + 2
                base.solids.append(Case(radial(angle, (inner + r + 10)/2, (floor + deck)/2),
                                        angle, (29, r + 10 - inner, p.base_thickness_mm)))
                for side in (-11, 11):
                    base.cuts.append(Cylinder(radial(angle, r, floor - 1, side),
                                              radial(angle, r, deck + 1, side), 1.05))
                case = part(f"Servo housing {i + 1}", "Servo bank")
                roof = deck + p.servo_height_mm
                case.solids.extend([
                    Case(radial(angle, r, (deck + roof)/2), angle, (19, 15, p.servo_height_mm)),
                    Case(radial(angle, r, roof - 3), angle, (26, 15.6, 2)),
                    Cylinder(radial(angle, r, roof - 1), radial(angle, r, roof + 2), 5),
                    Cylinder(radial(angle, r, roof + 1), radial(angle, r, roof + 4), 3.1)])
                for side in (-11, 11):
                    case.cuts.append(Cylinder(radial(angle, r, roof - 5, side),
                                              radial(angle, r, roof - 1, side), 1.05))
                arm = part(f"Servo arm {i + 1}", "Servo bank")
                arm.solids.extend([
                    Cylinder(radial(angle, r, roof + 4.1), radial(angle, r, eye_z + 1.8), 4.3),
                    Cylinder(radial(angle, r, eye_z + 1), radial(angle, r, eye_z + 2.7), 2.4),
                    Cylinder(radial(angle, r, eye_z), radial(angle, control_r + 4.8, eye_z), 1.8),
                    Cylinder(radial(angle, control_r + 5.4, eye_z), eye, 1.2), Ball(eye, ball)])
                arm.cuts.append(Cylinder(radial(angle, r, eye_z + 1.5), radial(angle, r, eye_z + 3), 1))
                continue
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
    if detailed and not project:
        # In the paired view the design's own hub, grips and posed horns take over.
        yoke = part("Rotor yoke and pitch horns", "Pitch drive")
        z = mast_top - 6
        if cyclic:
            cyclic_head.yoke_block(yoke, azimuth, z)
        else:
            yoke.solids.append(Case((0, 0, z), azimuth, (14, 38, 12)))
        yoke.cuts.append(axial(z - 7, z + 7, p.mast_mm / 2 + .15))
        for angle in (azimuth, azimuth + 180):
            pitch = angle + p.pitch_phase_deg
            elbow = radial(angle, 15, z - 11)
            tip = radial(pitch, pr, z - 11)
            corner = radial(pitch, pr - 6, z - 11)
            yoke.solids.extend([
                Cylinder(radial(angle, 16, z), radial(angle, 23, z), 5.6),
                Cylinder(radial(angle, 19, z), radial(angle, 32, z), 6.3),
                Cylinder(radial(angle, 31, z), radial(angle, 34, z), 5),
                Cylinder(radial(angle, 15, z), add(elbow, (0, 0, -2)), 2.3),
                Cylinder(add(corner, (0, 0, -2)), add(corner, (0, 0, 2)), 2.1),
                cyclic_head.horn_web(elbow, corner) if cyclic else Cylinder(elbow, corner, 1.5),
                Cylinder(corner, tip, 1.2), Ball(tip, ball)])
            yoke.cuts.append(Cylinder(radial(angle, 25, z), radial(angle, 35, z), 2.7))
    if cyclic:
        cyclic_head.retainer(part, lower, p, low, fixed_id)
        cyclic_head.mount_bolts(part, p, low)
    return parts


def build(gmsh, parts):
    occ = gmsh.model.occ

    def solid(item):
        if isinstance(item, Prism):
            points = [occ.addPoint(*v) for v in item.outline]
            lines = [occ.addLine(a, b) for a, b in zip(points, points[1:] + points[:1])]
            plane = occ.addPlaneSurface([occ.addCurveLoop(lines)])
            return next(shape for shape in occ.extrude([(2, plane)], *item.vector) if shape[0] == 3)
        if isinstance(item, Sleeve):
            length = item.top - item.bottom
            outer = occ.addCylinder(0, 0, item.bottom, 0, 0, length, item.outer)
            inner = occ.addCylinder(0, 0, item.bottom - 1, 0, 0, length + 2, item.inner)
            return occ.cut([(3, outer)], [(3, inner)])[0][0]
        if isinstance(item, Case):
            box = (3, occ.addBox(*sub(item.center, scale(item.size, .5)), *item.size))
            occ.rotate([box], *item.center, 0, 0, 1, math.radians(item.angle))
            return box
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

    def surface(axis, levels, n, cut=False, curved=False):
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
                if row in (0, len(levels) - 1) or (curved and row == len(levels) // 2):
                    edges.append((base+i, base+j))
                if row:
                    if not cut:
                        faces.append((base-n+i, base-n+j, base+j, base+i))
                    if i % (n // 4) == 0:
                        edges.append((base-n+i, base+i))
        if not cut:
            faces.append(tuple(reversed(range(start, start + n))))
            faces.append(tuple(range(base, base+n)))

    def extrusion(corners):
        base = len(vertices)
        vertices.extend(corners)
        n = len(corners) // 2
        for i in range(n):
            a, b = base+i, base+(i+1)%n
            edges.extend(((a,b), (a+n,b+n), (a,a+n)))
            faces.append((a,b,b+n,a+n))
        faces.extend((tuple(range(base+n-1, base-1, -1)), tuple(range(base+n, base+2*n))))

    def annulus(item):
        n = 64
        start = len(vertices)
        for z, r in ((item.bottom, item.outer), (item.top, item.outer),
                     (item.top, item.inner), (item.bottom, item.inner)):
            base = len(vertices)
            vertices.extend((r * math.cos(i*math.tau/n), r * math.sin(i*math.tau/n), z) for i in range(n))
            edges.extend((base+i, base+(i+1)%n) for i in range(n))
        for row in range(4):
            a, b = start + row*n, start + (row+1)%4*n
            for i in range(n):
                j = (i+1)%n
                faces.append((a+i, a+j, b+j, b+i))
            if row in (0, 2):
                edges.extend((a+i,b+i) for i in range(0, n, n//4))

    for part in parts:
        for item in part.solids:
            if isinstance(item, Prism):
                extrusion(item.outline + tuple(add(v, item.vector) for v in item.outline))
            elif isinstance(item, Sleeve):
                annulus(item)
            elif isinstance(item, Case):
                extrusion(item.corners())
            elif isinstance(item, Cylinder):
                # Short panels keep the mast visible through stacked annuli when
                # sorting shaded faces. Only the end rings appear in wireframe.
                axis = sub(item.end, item.start)
                steps = min(48, math.ceil(math.hypot(*axis) / 5)) if part.group == "Mast" else 1
                levels = [(add(item.start, scale(axis, i/steps)), item.radius) for i in range(steps+1)]
                surface(axis, levels, 72 if item.radius > 6 else 32)
            else:
                extent = math.asin(item.half_height / item.radius) if item.half_height else math.pi / 2
                levels = []
                for i in range(-6, 7):
                    angle = i * extent / 6
                    center = add(item.center, (0, 0, item.radius * math.sin(angle)))
                    levels.append((center, item.radius * math.cos(angle)))
                surface((0, 0, 1), levels, 48 if item.radius > 6 else 32, curved=True)
        for item in part.cuts:
            if isinstance(item, Prism):
                for loop in (item.outline, tuple(add(v, item.vector) for v in item.outline)):
                    start = len(vertices)
                    vertices.extend(loop)
                    edges.extend((start+i, start+(i+1)%len(loop)) for i in range(len(loop)))
            elif isinstance(item, Cylinder) and item.radius < 6:
                surface(sub(item.end, item.start), [(item.start, item.radius), (item.end, item.radius)], 32, True)
            elif isinstance(item, Ball) and item.radius < 4:
                x, y, _ = item.center
                axis = unit((x, y, 0))
                r = math.sqrt(item.radius**2 - 1.5**2)
                surface(axis, [(add(item.center, scale(axis, d)), r) for d in (-1.5, 1.5)], 32, True)
    return vertices, edges, faces
