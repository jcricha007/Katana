"""Bushed grip with a removable thrust stop, register dogs and a keeper nut."""
import math

from .linked_head import Cylinder, Prism, Part, sub
from .pose import root_axis


def sizes(project):
    from .tail_rotor import is_tail
    tail = is_tail(project)
    h = project.hardware
    hub = project.hub_radius_mm
    radius = min(h.grip_width_mm/2,h.grip_gap_mm/2+h.plate_thickness_mm)
    journal = 1.35 if tail else .36*radius
    seat = hub+(1 if tail else 2)
    end = project.root_offset_mm-5 if tail else hub+13
    outer = journal+.65
    if (2.65 if tail else .82*radius)-outer < .4 or end-seat < 3.95:
        raise ValueError("Increase material around the spindle bushing or lengthen the seat.")
    return journal,seat,end,outer


def allowance(project, tolerance=0.):
    """Independent inward/outward deviations on both surfaces, in mm."""
    journal,seat,end,outer = sizes(project)
    h = project.hardware
    delta = 2*tolerance
    limit = h.stop_deg
    dog_radius = .17
    r = journal+.30
    first = math.asin(dog_radius/r)
    worst = math.asin(min(1.,(dog_radius+tolerance)/r))
    available = limit-math.degrees(2*(worst-first))
    gaps = dict(journal=.06,seat=.035,blade_pin=h.pin_clearance_mm/2,
                pin_keeper=.04,thrust=.20,dog_to_face=.15)
    return dict(journal_diameter_mm=2*journal,bushing_length_mm=end-seat-1.65,
                bushing_wall_mm=outer-journal-.06,stop_deg=limit,
                surface_tolerance_mm=tolerance,nominal_gaps_mm=gaps,
                lower_gaps_mm={k:v-delta for k,v in gaps.items()},
                minimum_stop_deg=available,stop_dog_overlap_mm=.25-delta,
                retaining_land_mm=.47-delta,keeper_extension_mm=1.5,
                scope="Radial face errors and dog size only. Thread forms, clocking error, load and wear excluded.")


def install(project,index,collective,yoke,grip,pin,parts):
    """Journal enters a flanged sleeve. Retainer is fitted before the grip slides over it."""
    from .geometry import place_blade_point
    h = project.hardware
    journal,seat,end,outer = sizes(project)
    depth = h.grip_gap_mm/2+h.plate_thickness_mm
    ax,az = root_axis(project)
    n = project.blade_count
    sleeve,stop,nut = [parts[1+k*n+index] for k in (2,3,4)]

    def xyz(x,y,z,angle=collective):
        return place_blade_point(project,(x,y,z),index,angle)

    def coax(a,b,radius,offset=0.,phi=0.,fixed=False):
        def at(s):
            return xyz(ax+offset*math.cos(phi),s-project.root_offset_mm,az+offset*math.sin(phi),
                       0 if fixed else collective)
        return Cylinder(at(a),at(b),radius)

    # Simplified fastener envelopes. Use a recessed shank and flat thrust face.
    thrust = end-.85
    stem = journal*.54
    yoke.solids.append(coax(seat-.9,thrust-.04,journal))
    yoke.cuts.append(coax(thrust-1.65,end,stem+.04))
    grip.cuts.append(coax(seat-.2,end+.2,outer+.035))
    sleeve.solids.append(coax(seat+.25,thrust-.55,outer))
    sleeve.cuts.append(coax(seat,thrust,journal+.06))
    stop.solids.extend([coax(thrust-1.55,thrust+.2,stem),coax(thrust,end,journal+.53)])
    stop.cuts.append(coax(end-.32,end+.1,stem*.75))
    # Two stationary dogs straddle a single dog on the rotating sleeve.
    # At the design angle their circular faces are exactly tangent.
    r,post = journal+.30,.17
    angle = math.radians(h.stop_deg)+2*math.asin(post/r)
    for phi in (-angle,angle):
        stop.solids.append(coax(thrust-.4,thrust+.1,post,r,phi,True))
    sleeve.solids.append(coax(thrust-.65,thrust-.15,post,r))
    # Extend the pin beyond the lower fork and fit a separate hex keeper.
    pr = (project.bore_diameter_mm-h.pin_clearance_mm)/2
    at = project.root_bore_offset_mm
    pin.solids.append(Cylinder(xyz(0,at,-depth-1.5),xyz(0,at,-depth+.1),pr))
    base = -depth-1.35
    outline = tuple(xyz(pr*1.65*math.cos(i*math.pi/3),at+pr*1.65*math.sin(i*math.pi/3),base)
                    for i in range(6))
    nut.solids.append(Prism(outline,sub(xyz(0,at,base+1.3),xyz(0,at,base))))
    nut.cuts.append(Cylinder(xyz(0,at,base-.1),xyz(0,at,-depth+.1),pr+.04))
