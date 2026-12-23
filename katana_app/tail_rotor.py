"""Static tail rotor control geometry, shared by the viewport and STEP builder."""
from dataclasses import replace
import math

from .linked_head import Ball, Case, Cylinder, Part, Sleeve, add, radial
from .swashplate import TailSlider


def is_tail(project):
    return bool(project.swashplate and isinstance(project.swashplate.plate, TailSlider))


def part_names(plate, paired):
    names = ["Tail shaft", "Rotating slider", "Slider bearing", "Stationary control collar"]
    if paired:
        for i in range(plate.pitch_count):
            names.extend((f"Tail pitch link {i+1}", f"Tail pitch horn {i+1}"))
    return tuple(names)


def layout(plate, drop=0, azimuth=0, project=None, collective=0):
    """Model the single input and one pitch pickup per blade about local +Z."""
    from .geometry import place_blade_point

    # The grip seats and slider pickups must rotate in the same frame, including
    # when inspecting an alternate azimuth without editing the saved project.
    if project is not None and project.azimuth_deg != azimuth:
        project = replace(project, azimuth_deg=azimuth)
    parts = [Part(name) for name in part_names(plate, project is not None)]
    shaft, slider, bearing, collar = parts[:4]
    shaft.group = "Mast"
    low, high = -drop - plate.height_mm / 2, -drop + plate.height_mm / 2
    sleeve, outside = plate.sleeve_od_mm / 2, plate.outer_mm / 2
    pickup_z = high + 3
    top = project.hub_thickness_mm / 2 + 2 if project else pickup_z + 5
    shaft.solids.append(Cylinder((0, 0, low-6), (0, 0, top), plate.shaft_mm / 2))
    slider.solids.append(Sleeve(low-1, pickup_z+1.5, sleeve, plate.bore_mm / 2))
    bearing.solids.append(Sleeve(low+.1, high-.1, sleeve+1.35, sleeve+.1))
    collar.solids.append(Sleeve(low, high, outside, sleeve+1.45))

    # The input eye stays fixed as the shaft, pickup pattern and blades turn.
    angle, radius = plate.input_phase_deg, plate.input_radius_mm
    eye = radial(angle, radius, -drop)
    collar.solids.extend([
        Case(radial(angle, (outside-1+radius)/2, -drop), angle, (4, radius-outside+1, 3)),
        Cylinder(add(eye, (0, 0, -2)), add(eye, (0, 0, 2)), 2.8)])
    collar.cuts.append(Cylinder(add(eye, (0, 0, -3)), add(eye, (0, 0, 3)), 1.2))

    r = plate.pitch_pcd_mm / 2
    for i in range(plate.pitch_count):
        pitch = azimuth + plate.pitch_phase_deg + i * 360 / plate.pitch_count

        def pin(start, end, z, size):
            return Cylinder(radial(pitch, start, z), radial(pitch, end, z), size)

        slider.solids.extend([pin(sleeve-.6, r-2, pickup_z, 1.4),
                              pin(r-2.5, r+1.6, pickup_z, .85)])
        if project is None:
            continue
        link, horn = parts[4+2*i:6+2*i]
        upper_z = pickup_z + plate.link_length(project, drop)
        swivel = project.hardware.travel_fit
        for z in (pickup_z, upper_z):
            link.solids.append(pin(r-1.2, r+1.2, z, 2.2))
            if swivel and z == upper_z:
                link.cuts.extend([pin(r-2,r+2,z,1.28),Ball(radial(pitch,r,z),1.56)])
            else:
                link.cuts.append(pin(r-2, r+2, z, 1))
        link.solids.append(Cylinder(radial(pitch, r, pickup_z+1.5),
                                    radial(pitch, r, upper_z-1.5), .95))

        # Adapt the post to the posed grip face. This is a layout, not a motion solve.
        h = project.hardware
        depth = h.grip_gap_mm / 2 + h.plate_thickness_mm
        y = -2.2 if swivel else (project.hub_radius_mm - project.root_offset_mm) / 2
        base = place_blade_point(project, (0, y, -depth), i, collective)
        foot = place_blade_point(project, (0, y, -depth-1.5), i, collective)
        if foot[2] < upper_z + 1:
            raise ValueError("Reduce precone or collective to clear the tail pitch horn.")
        elbow = (foot[0], foot[1], upper_z)
        # Keep the elbow inboard of the swept link socket at high blade counts.
        neck = 4.5 if swivel else 3.
        corner = radial(pitch, r-neck, upper_z)
        if math.dist(elbow, corner) < 1.5:
            raise ValueError("Change pitch phase or pitch circle diameter to leave room for the horn.")
        if swivel:
            horn.solids.append(Ball(radial(pitch,r,upper_z),1.42))
        horn.solids.extend([Cylinder(base, foot, 1.2),
                            Cylinder(add(foot, (0, 0, .4)), elbow, 1.1),
                            Cylinder(add(elbow, (0, 0, -1.3)), add(elbow, (0, 0, 1.3)), 1.4),
                            Cylinder(elbow, corner, 1.1),
                            pin(r-neck-.8, r-2, upper_z, 1.35),
                            pin(r-2.5, r+1.6, upper_z, .85)])
    return parts
