"""Articulated tail assembly. Each socket, blade and pin share a feather axis."""
import math
from .hardware import pin_cylinders, spindle_names
from .linked_head import Cylinder, Part, Prism, Sleeve, sub
from .pose import root_axis


def validate(project):
    h = project.hardware
    room = project.root_offset_mm-project.hub_radius_mm
    if room < 10 or h.grip_width_mm < 7 or h.grip_gap_mm/2+h.plate_thickness_mm < 3:
        raise ValueError("Tail spindles need 10 mm radial room, 7 mm grip width and 6 mm overall depth.")
    if min(project.hub_radius_mm,project.hub_thickness_mm) < 5:
        raise ValueError("Tail spindles need at least 5 mm hub radius and thickness.")
    spacing = (project.root_offset_mm-3.6)*math.sin(math.pi/project.blade_count)
    if h.grip_width_mm/2 >= spacing:
        raise ValueError("Narrow the tail grip or increase root offset to separate adjacent sockets.")


def layout(project,collective=0):
    from .geometry import place_blade_point
    h = project.hardware
    parts = [Part(name,group="Pitch drive") for name in spindle_names(project)]
    hub,half = project.hub_radius_mm,project.hub_thickness_mm/2
    yoke = parts[0]
    yoke.solids.append(Sleeve(-half,half,hub,h.shaft_bore_mm/2))
    root = project.root_offset_mm
    axis_x,axis_z = root_axis(project)
    half_width, gap = h.grip_width_mm/2,h.grip_gap_mm/2
    depth = gap+h.plate_thickness_mm
    end = project.root_bore_offset_mm+h.pin_end_margin_mm
    for i in range(project.blade_count):
        grip,pin = parts[1+i],parts[1+project.blade_count+i]

        def at(x,y,z):
            return place_blade_point(project,(x,y,z),i,collective)

        def shaft(start,stop,radius):
            return Cylinder(at(axis_x,start-root,axis_z),at(axis_x,stop-root,axis_z),radius)

        def extrusion(profile,z0,z1):
            return Prism(tuple(at(x,y,z0) for x,y in profile),sub(at(0,0,z1),at(0,0,z0)))

        # A short shoulder, running journal and a recessed axial stop.
        yoke.solids.append(shaft(hub-1.8,hub+.65,2.25))
        if h.stop_deg:
            from .spindle_service import install
            install(project,i,collective,yoke,grip,pin,parts)
        else:
            yoke.solids.extend([shaft(hub+.2,root-5.1,1.35),shaft(root-6.5,root-5.,1.8)])
            grip.cuts.extend([shaft(hub+.7,root-4.7,1.5),shaft(root-6.7,root-4.7,1.95)])
        grip.solids.append(shaft(hub+1.,root-2.,2.65))
        web = [(-2.,-4.6),(2.,-4.6),(half_width,-3.6),(half_width,-.5),
               (-half_width,-.5),(-half_width,-3.6)]
        grip.solids.append(extrusion(web,-depth,depth))
        tip = [(-half_width,-2.),(half_width,-2.),(half_width,end),(-half_width,end)]
        for z0,z1 in ((gap,depth),(-depth,-gap)):
            grip.solids.append(extrusion(tip,z0,z1))
        grip.cuts.append(Cylinder(at(0,project.root_bore_offset_mm,-depth-1),
                                  at(0,project.root_bore_offset_mm,depth+1),project.bore_diameter_mm/2))
        for x,y,z,length,radius in pin_cylinders(project):
            pin.solids.append(Cylinder(at(x,y,z),at(x,y,z+length),radius))
    return parts
