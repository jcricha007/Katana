"""Posed, separate two-blade grips and a shared spindle yoke for CyclicHead."""
import math

from .linked_head import Cylinder, Part, Prism, Sleeve, radial, sub
from .pose import root_axis


NAMES = ("Spindle yoke", "Blade grip 1", "Blade grip 2", "Retention pin 1", "Retention pin 2")


def horn_station(project):
    """Center of the flat horn seat outboard of the grip bearing shoulder."""
    return project.hub_radius_mm + 11


def validate(project):
    h = project.hardware
    if project.root_offset_mm < project.hub_radius_mm + 22:
        raise ValueError("Increase root offset to leave 22 mm for each cyclic grip and spindle.")
    if min(h.grip_width_mm, h.grip_gap_mm + 2*h.plate_thickness_mm) < 8:
        raise ValueError("Each cyclic grip needs at least 8 mm width and 8 mm overall depth.")
    if h.pin_end_margin_mm <= project.bore_diameter_mm:
        raise ValueError("Increase pin end margin beyond the bore diameter to seat the retention head.")


def layout(project, collective=0):
    """The blade, pin and fork share one transform. Both spindles stay on the pitch axes."""
    from .geometry import place_blade_point
    h = project.hardware
    hub, half = project.hub_radius_mm, project.hub_thickness_mm/2
    width, gap = h.grip_width_mm/2, h.grip_gap_mm/2
    depth = gap + h.plate_thickness_mm
    radius = min(width, depth)
    shaft = .36 * radius
    bearing = .82 * radius
    pin_at = project.root_offset_mm + project.root_bore_offset_mm
    pin_radius = project.bore_diameter_mm/2
    from .hardware import spindle_names
    parts = [Part(name, group="Pitch drive") for name in spindle_names(project)]
    yoke = parts[0]
    yoke.solids.append(Sleeve(-half, half, hub, h.shaft_bore_mm/2))
    # Recessed cheek fasteners and a raised shoulder around the mast.
    yoke.solids.append(Sleeve(half-.4, half+1.1, .87*hub, h.shaft_bore_mm/2))
    for angle in (project.azimuth_deg+90, project.azimuth_deg-90):
        def cheek(r1, r2, size):
            return Cylinder(radial(angle, r1, 0), radial(angle, r2, 0), size)
        yoke.solids.extend([cheek(.65*hub, hub+.5, .53*hub),
                            cheek(hub+.35, hub+1.2, .37*hub)])
        yoke.cuts.append(cheek(hub+.2, hub+1.5, .20*hub))
    # Bore the spindles with the yoke after fusing their inboard shoulders.
    yoke.cuts.append(Cylinder((0, 0, -half-2*depth), (0, 0, half+2*depth), h.shaft_bore_mm/2))
    ax, az = root_axis(project)
    for index in range(2):
        grip, pin = parts[1+index], parts[3+index]

        def point(x, r, z):
            return place_blade_point(project, (x, r-project.root_offset_mm, z), index, collective)

        def stock(profile, z0, z1):
            return Prism(tuple(point(x, r, z0) for x, r in profile),
                         sub(point(0, 0, z1), point(0, 0, z0)))

        def spindle(start, end, size):
            return Cylinder(point(ax, start, az), point(ax, end, az), size)

        def vertical(z0, z1, size):
            return Cylinder(point(0, pin_at, z0), point(0, pin_at, z1), size)

        # A short shoulder, exposed shaft and blind socket inside the sleeve.
        yoke.solids.append(spindle(.4*hub, hub+1.25, bearing*.87))
        if h.stop_deg:
            from .spindle_service import install
            install(project,index,collective,yoke,grip,pin,parts)
        else:
            yoke.solids.append(spindle(hub+1, hub+13, shaft))
            grip.cuts.append(spindle(hub+1.6, hub+13.3, shaft+.12))
        grip.solids.extend([spindle(hub+2, hub+16, bearing),
                            spindle(hub+2, hub+4, bearing*1.12),
                            spindle(hub+5, hub+6, bearing*1.07)])
        # Flare into two fork plates with a round end concentric with the pin.
        neck, flare = hub+7, hub+16
        back = project.root_offset_mm - .5
        end = min(width, h.pin_end_margin_mm)
        side = [(radius*.72, neck), (width*.82, flare), (width, back)]
        web = [(-x, r) for x, r in reversed(side)] + side
        grip.solids.append(stock(web, -depth, depth))
        tip = [(-end, pin_at), (-width, back), (-width*.82, flare),
               (width*.82, flare), (width, back), (end, pin_at)]
        for z0, z1 in ((-depth, -gap), (gap, depth)):
            grip.solids.extend([stock(tip, z0, z1), vertical(z0, z1, end)])
        grip.cuts.append(vertical(-depth-1, depth+1, pin_radius))

        # Mill a shallow, chamfer-ended relief in the solid web behind the fork.
        run = back - flare
        pocket = [(width*x, flare+run*f) for x, f in (
            (-.33, .16), (.33, .16), (.53, .28), (.53, .72),
            (.33, .84), (-.33, .84), (-.53, .72), (-.53, .28))]
        grip.cuts.append(stock(pocket, depth-.4*h.plate_thickness_mm, depth+1))

        # Shank clearance, integral washer and a recessed hex drive.
        height = .6*h.plate_thickness_mm
        pin.solids.extend([vertical(-depth-.1, depth+.2*height, pin_radius-h.pin_clearance_mm/2),
                           vertical(depth, depth+.25*height, 2*pin_radius),
                           vertical(depth+.2*height, depth+height, 1.65*pin_radius)])
        socket = [(pin_radius*.85*math.cos(i*math.pi/3),
                   pin_at+pin_radius*.85*math.sin(i*math.pi/3)) for i in range(6)]
        pin.cuts.append(stock(socket, depth+.5*height, depth+height+1))
    return parts
