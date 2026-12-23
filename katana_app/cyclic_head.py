"""Shared neutral geometry for the three cyclic servos and their hardware.

Local coordinates use +Y radially outwards, +X along a tangent and +Z up
the mast. Servo spindles point radially. The horn lever is tangential at
neutral, so its ball has vertical travel about that spindle.
"""
import math

from .linked_head import Ball, Case, Cylinder, Prism, Sleeve, radial, sub


def _pad(angle, x, r, bottom, top, width, depth, bevel):
    """An eight-sided mounting footprint with clipped corners."""
    w, d, b = width / 2, depth / 2, bevel
    corners = ((-w+b, -d), (w-b, -d), (w, -d+b), (w, d-b),
               (w-b, d), (-w+b, d), (-w, d-b), (-w, -d+b))
    return Prism(tuple(radial(angle, r+dr, bottom, x+dx) for dx, dr in corners),
                 (0, 0, top-bottom))


def _vertical(angle, x, r, start, end, radius):
    return Cylinder(radial(angle, r, start, x), radial(angle, r, end, x), radius)


def _hex(angle, x, r, start, end, radius):
    return Prism(tuple(radial(angle, r + radius*math.sin(i*math.pi/3), start,
                              x + radius*math.cos(i*math.pi/3)) for i in range(6)),
                 (0, 0, end-start))


def pickup(body, angle, outer, radius, z, ball):
    # Broad root ears taper down to the turned ball stud.
    neck = radius - 5
    outline = ((-4.4, outer-2), (4.4, outer-2), (2.6, neck-1),
               (1.5, neck), (-1.5, neck), (-2.6, neck-1))
    body.solids.extend([
        Prism(tuple(radial(angle, r, z-1.8, x) for x, r in outline), (0, 0, 3.6)),
        Cylinder(radial(angle, neck-.6, z), radial(angle, neck+.7, z), 1.9),
        Cylinder(radial(angle, neck, z), radial(angle, radius, z), 1.15),
        Ball(radial(angle, radius, z), ball)])


def pitch_link(link, angle, r, bottom, top):
    """Slotted pitch straps join the two socket bosses in their tangent plane."""
    for side in (-1, 1):
        # Leave a narrow web at both ends of the opening.
        outline = [(side*x, z) for x, z in (
            (2.85, bottom+2), (2.85, top-2), (0, top-2), (0, top-4.5),
            (1.15, top-5.7), (1.15, bottom+5.7), (0, bottom+4.5), (0, bottom+2))]
        link.solids.append(Prism(tuple(radial(angle, r-1.2, z, x) for x, z in outline),
                                 sub(radial(angle, 2.4, 0), radial(angle, 0, 0))))


def horn_web(start, end):
    """Swept, tapered arm from the grip post to the pickup stud."""
    dx, dy, _ = sub(end, start)
    length = math.hypot(dx, dy)
    if length < 3.5:
        raise ValueError("Adjust pitch phase or pickup circle to leave room for the pitch arm.")
    def point(center, width):
        x, y, z = center
        return x - width*dy/length, y + width*dx/length, z-1.5
    return Prism((point(start, -2.8), point(end, -1.75), point(end, 1.75), point(start, 2.8)),
                 (0, 0, 3))


def turnbuckle(link, angle, r, z0, z1, ball, diameter):
    bottom, top = sorted((z0, z1))
    mid = (bottom + top) / 2
    link.solids.extend([
        _vertical(angle, 0, r, bottom+6, top-6, diameter/2),
        _hex(angle, 0, r, mid-2.3, mid+2.3, diameter/2+.65)])
    for level, sign in ((bottom, 1), (top, -1)):
        link.solids.extend([
            _vertical(angle, 0, r, level + sign*(ball+.5), level + sign*8, 1.85),
            _vertical(angle, 0, r, level + sign*6.7, level + sign*8.4, 2.12)])


def scissor(link, angle, point, knee, lane):
    """A pair of flat ribs terminating inside round pivot bosses."""
    dr, dz = knee[0] - point[0], knee[1] - point[1]
    length = math.hypot(dr, dz)
    def edge(at, offset):
        return radial(angle, at[0] - offset*dz/length, at[1] + offset*dr/length, lane-1.1)
    thickness = sub(radial(angle, 0, 0, 2.2), radial(angle, 0, 0))
    for side in (-1, 1):
        a, b = side * 1.05, side * 2.45
        link.solids.append(Prism((edge(point, a), edge(point, b), edge(knee, b), edge(knee, a)),
                                 thickness))


def yoke_block(yoke, angle, z):
    yoke.solids.append(_pad(angle, 0, 0, z-6, z+6, 15, 38, 2.5))
    for sign in (-1, 1):
        # Shallow recessed pivot heads on each cheek, clear of the mast bore.
        def across(start, end, radius):
            return Cylinder(radial(angle, 0, z, sign*start),
                            radial(angle, 0, z, sign*end), radius)
        yoke.solids.extend([across(7, 8.2, 4.3), across(8, 8.9, 3.2)])
        yoke.cuts.append(across(7.7, 9.5, 1.6))


def retainer(part, lower, p, low, fixed_id):
    """Separate bearing keeper with three recessed seats and captive screws."""
    seat = low + 6.9
    od_radius = p.outer_mm / 2 + .5
    bolt_circle = (fixed_id + od_radius) / 2
    ring = part("Bearing retainer")
    ring.solids.append(Sleeve(seat, seat + 1.5, od_radius, fixed_id - .2))
    for i in range(3):
        angle = p.servo_phase_deg + 60 + i*120
        lower.cuts.append(_vertical(angle, 0, bolt_circle, seat-3, seat+.5, .78))
        ring.cuts.extend([_vertical(angle, 0, bolt_circle, seat-.5, seat+2, .8),
                          _vertical(angle, 0, bolt_circle, seat+1, seat+2, 1.32)])
        screw = part(f"Retainer screw {i+1}")
        screw.solids.extend([_vertical(angle, 0, bolt_circle, seat-2.8, seat+1.2, .68),
                             _vertical(angle, 0, bolt_circle, seat+1, seat+2.1, 1.18)])
        screw.cuts.append(_hex(angle, 0, bolt_circle, seat+1.5, seat+2.4, .61))


def _mount(p, low):
    # The output spindle sits 8 mm below the case roof.
    eye_z = low - p.lower_link_mm
    front = p.servo_pcd_mm/2 + 13
    deck = eye_z + 8 - p.servo_height_mm
    return eye_z, front, deck


def _bolt_positions(p, angle, front):
    for side in (-1, 1):
        yield angle, p.servo_arm_mm + side*(p.servo_width_mm/2 + 2.6), front + p.servo_depth_mm / 2


def mount_bolts(part, p, low):
    _, front, deck = _mount(p, low)
    holes = (hole for i in range(p.servo_count)
             for hole in _bolt_positions(p, p.servo_phase_deg + i*120, front))
    for i, (angle, x, r) in enumerate(holes, 1):
        bolt = part(f"Servo mounting bolt {i}", "Servo bank")
        bolt.solids.extend([_vertical(angle, x, r, deck-p.base_thickness_mm+.3, deck+2.7, 1),
                            _vertical(angle, x, r, deck+2.4, deck+4.2, 1.85)])
        bolt.cuts.append(_hex(angle, x, r, deck+3.3, deck+4.6, .94))


def _servo(case, arm, p, angle, eye_z, front, deck):
    x, w, d = p.servo_arm_mm, p.servo_width_mm, p.servo_depth_mm
    r = p.servo_pcd_mm / 2
    mid = front + d/2
    roof = eye_z + 8

    def shaft(offset, start, end, radius):
        return Cylinder(radial(angle, r + start, eye_z, offset),
                        radial(angle, r + end, eye_z, offset), radius)

    # Deck flange, chamfered electronics case, gear cover, stepped bearing boss.
    case.solids.extend([
        _pad(angle, x, mid, deck, deck+2.4, w+10, d, 3),
        _pad(angle, x, mid, deck+2, eye_z-6, w, d, 1.6),
        _pad(angle, x, mid, eye_z-6.5, roof, w+.8, d+.8, 2.2),
        _pad(angle, x, mid, roof-.5, roof+.8, w-2, d-2, 1.7),
        shaft(x, 11, 14, 5.7), shaft(x, 9.5, 12, 3.7), shaft(x, 5, 10, 1.9)])
    for dx in (-1, 1):
        for dr in (-1, 1):
            case.solids.append(_vertical(angle, x+dx*(w/2-3), mid+dr*(d/2-3),
                                         roof+.4, roof+1.35, 1.15))

    # The lever sweeps in the tangent/Z plane. Its inboard ball shares
    # the lower control eye center. The shaft stays clear of the lever bore.
    outline = ((0, -2.3), (x, -3.1), (x, 3.1), (0, 2.3))
    arm.solids.extend([
        Prism(tuple(radial(angle, r+5, eye_z+dz, u) for u, dz in outline),
              sub(radial(angle, 3, 0), radial(angle, 0, 0))),
        shaft(x, 4.5, 9.3, 4.5), shaft(x, 3.8, 5.1, 3.1),
        shaft(0, 4.6, 8.4, 2.65), shaft(0, 0, 5.3, 1.2),
        Ball(radial(angle, r, eye_z), p.ball_mm/2)])
    arm.cuts.extend([shaft(x, 3.4, 9.6, 2), shaft(x*.48, 4, 9, 1.05)])


GUIDE_TOP_MM = 5.
GUIDE_FLOOR_MM = -11.
GUIDE_HALF_DEPTH_MM = 3.
GUIDE_BEVEL_MM = .65


def servos(part, p, low, *, travel=False):
    """Stationary deck with three outriggers and a boxed anti-rotation fork."""
    base = part("Control base and anti-rotation guide", "Servo bank")
    eye_z, front, deck = _mount(p, low)
    floor = deck - p.base_thickness_mm
    outer = p.outer_mm / 2
    # The bearing envelope and support boss share the stationary centerline.
    race = p.mast_mm/2 + 4
    base.solids.extend([Sleeve(floor, deck, outer+9, race+.1),
                        Sleeve(deck-.5, deck+4.5, race+3, race+.1)])
    part("Mast support bearing", "Servo bank").solids.append(Sleeve(deck-.5, deck+5, race, p.bore_mm/2))
    x, w, d = p.servo_arm_mm, p.servo_width_mm, p.servo_depth_mm
    for i in range(3):
        angle = p.servo_phase_deg + i*120
        # Taper the arms of the carrier into the annular mast support.
        profile = ((-6, outer+1), (7, outer+1), (x+w/2+3, front+3), (x-w/2-3, front+3))
        base.solids.extend([
            Prism(tuple(radial(angle, r, floor, u) for u, r in profile), (0, 0, deck-floor)),
            _pad(angle, x, front+d/2, floor, deck, w+12, d+3, 3)])
        case = part(f"Servo housing {i+1}", "Servo bank")
        arm = part(f"Servo arm {i+1}", "Servo bank")
        _servo(case, arm, p, angle, eye_z, front, deck)
        for a, u, r in _bolt_positions(p, angle, front):
            bore = _vertical(a, u, r, floor-1, deck+3, 1.15)
            base.cuts.append(bore)
            case.cuts.append(bore)

    stop, radius = p.servo_phase_deg + 180, outer + 5
    gap = 3 + p.guide_gap_mm + (.65 if travel else 0.)
    # The articulated guide is open at the scissor end. The ball center
    # must remain between the two rails throughout the commanded travel.
    for side in (-1, 1):
        base.solids.append(_pad(stop, side*(gap+1.5), radius, deck-1, low+GUIDE_TOP_MM,
                                3, 2*GUIDE_HALF_DEPTH_MM, GUIDE_BEVEL_MM))
    levels = (deck+4,low+GUIDE_FLOOR_MM) if travel else (deck+4,low+GUIDE_FLOOR_MM,low+4)
    for level in levels:
        base.solids.append(Case(radial(stop, radius, level), stop, (2*gap+4, 4, 1.6)))
