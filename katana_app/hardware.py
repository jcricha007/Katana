"""Editable concept hub/fork/pin hardware; geometry, not structural sizing."""
from dataclasses import dataclass
import math


@dataclass(frozen=True)
class RotorHardware:
    shaft_bore_mm: float = 6
    grip_width_mm: float = 24
    grip_gap_mm: float = 8
    plate_thickness_mm: float = 3
    pin_end_margin_mm: float = 5
    pin_clearance_mm: float = .1
    travel_fit: bool = False
    stop_deg: float = 0

    def __post_init__(self):
        from .model import finite
        if type(self.travel_fit) is not bool:
            raise ValueError("Travel hardware must be on or off.")
        finite(self.stop_deg,"Spindle pitch stop",0,45)
        if self.stop_deg and (not self.travel_fit or self.stop_deg < 2):
            raise ValueError("Use articulated hardware and a stop from 2 to 45 degrees, or 0 to disable.")
        for key, lo, hi in (("shaft_bore_mm", .1, 500), ("grip_width_mm", 1, 1000),
                           ("grip_gap_mm", .1, 300), ("plate_thickness_mm", .1, 100),
                           ("pin_end_margin_mm", .1, 100), ("pin_clearance_mm", .001, 10)):
            finite(getattr(self,key), key, lo, hi)


def validate_hardware(project):
    h = project.hardware
    if h is None:
        return
    if not isinstance(h, RotorHardware) or project.family != "rc-heli-blade" or project.blade_count < 2:
        raise ValueError("Hub/grip hardware requires a helicopter assembly with at least two blades.")
    if h.travel_fit:
        from .swashplate import CyclicHead, TailSlider
        plate = getattr(project.swashplate,"plate",None)
        if not isinstance(plate,(TailSlider,CyclicHead)):
            raise ValueError("Travel hardware needs a mounted tail rotor or cyclic head.")
        if isinstance(plate,TailSlider):
            from .tail_spindle import validate
            validate(project)
        if h.stop_deg:
            from .spindle_service import sizes
            sizes(project)
    if h.shaft_bore_mm >= project.hub_radius_mm*1.5:
        raise ValueError("Shaft bore must leave at least one quarter of the hub radius as radial wall.")
    if project.root_offset_mm <= project.hub_radius_mm+1:
        raise ValueError("Hardware needs root offset greater than hub radius + 1 mm.")
    if h.pin_clearance_mm >= project.bore_diameter_mm:
        raise ValueError("Pin clearance must be smaller than the mounting bore.")
    if h.grip_width_mm <= 2*project.bore_diameter_mm or h.pin_end_margin_mm <= project.bore_diameter_mm/2:
        raise ValueError("Grip width and pin end margin must leave material around the mounting hole.")
    if project.root_bore_offset_mm+h.pin_end_margin_mm >= project.span_mm:
        raise ValueError("Grip must end before the blade tip.")


def has_spindle_grips(project):
    from .swashplate import CyclicHead
    return bool(project.hardware and (project.hardware.travel_fit or
                isinstance(getattr(project.swashplate,"plate",None),CyclicHead)))


def spindle_names(project):
    extra = [f"{label} {i+1}" for label in ("Journal bushing","Spindle stop","Pin keeper")
             for i in range(project.blade_count)] if project.hardware.stop_deg else []
    return (["Spindle yoke"]+[f"Blade grip {i+1}" for i in range(project.blade_count)]
            +[f"Retention pin {i+1}" for i in range(project.blade_count)]+extra)


def spindle_layout(project,collective):
    if project.hardware.stop_deg and abs(collective)>project.hardware.stop_deg+1.e-8:
        raise ValueError("Collective exceeds the spindle pitch stops.")
    from .tail_rotor import is_tail
    if is_tail(project):
        from .tail_spindle import layout
    else:
        from .cyclic_rotor import layout
    return layout(project,collective)


def root_fit(occ, project, solids):
    """Measure the assembled source solids before STEP reordering or tessellation.

    The conventional hub includes every fork. The cyclic yoke is followed by
    separate grips. Both builders return pins in the same order as the blades.
    """
    n = project.blade_count
    separate = has_spindle_grips(project)
    first_pin = n + 1 + (n if separate else 0)

    def gap(first, second):
        distance, *points = occ.getDistance(*first, *second)
        if (not math.isfinite(distance) or distance < 0 or len(points) != 6 or
                not all(math.isfinite(v) for v in points) or
                not math.isclose(distance, math.dist(points[:3], points[3:]), abs_tol=1.e-6)):
            raise ValueError("Could not measure the blade and hardware separation.")
        return float(distance)

    rows = []
    for i in range(n):
        grip = n + 1 + i if separate else n
        rows.append(dict(blade=i+1, grip_gap_mm=gap(solids[i], solids[grip]),
                         pin_gap_mm=gap(solids[i], solids[first_pin+i])))
    return dict(grip_body="individual grip" if separate else "hub with integrated forks",
                units="mm", blades=rows, method="Minimum source CAD distances at this pose")


def grip_boxes(project):
    h=project.hardware
    start=project.hub_radius_mm*.4-project.root_offset_mm
    end=project.root_bore_offset_mm+h.pin_end_margin_mm
    w,g,t=h.grip_width_mm,h.grip_gap_mm,h.plate_thickness_mm
    return ((-w/2,start,g/2,w,end-start,t), (-w/2,start,-g/2-t,w,end-start,t),
            (-w/2,start,-g/2-t,w,-.5-start,g+2*t))


def pin_cylinders(project):
    h=project.hardware
    top=h.grip_gap_mm/2+h.plate_thickness_mm
    radius=(project.bore_diameter_mm-h.pin_clearance_mm)/2
    return ((0,project.root_bore_offset_mm,-top-.1,2*top+.1,radius),
            (0,project.root_bore_offset_mm,top,h.plate_thickness_mm*.6,project.bore_diameter_mm))


def build_hardware(gmsh, project, collective_deg=0):
    if has_spindle_grips(project):
        from .linked_head import build
        return build(gmsh, spindle_layout(project, collective_deg))
    from .geometry import transform_blade_entities
    occ=gmsh.model.occ
    h=project.hardware
    frame=[(3,occ.addCylinder(0,0,-project.hub_thickness_mm/2,0,0,project.hub_thickness_mm,project.hub_radius_mm))]
    pins=[]
    for blade in range(project.blade_count):
        boxes=[(3,occ.addBox(*box)) for box in grip_boxes(project)]
        grip,_=occ.fuse(boxes[:1],boxes[1:])
        extent=h.grip_gap_mm+2*h.plate_thickness_mm+10
        bore=(3,occ.addCylinder(0,project.root_bore_offset_mm,-extent,0,0,2*extent,project.bore_diameter_mm/2))
        grip,_=occ.cut(grip,[bore])
        if len(grip)!=1:
            raise ValueError("Grip dimensions did not produce one connected fork.")
        transform_blade_entities(occ,project,grip,blade,collective_deg)
        frame.extend(grip)
        cylinders=[(3,occ.addCylinder(x,y,z,0,0,height,radius)) for x,y,z,height,radius in pin_cylinders(project)]
        pin,_=occ.fuse(cylinders[:1],cylinders[1:])
        if len(pin)!=1:
            raise ValueError("Pin dimensions did not produce one connected pin.")
        transform_blade_entities(occ,project,pin,blade,collective_deg)
        pins.extend(pin)
    frame,_=occ.fuse(frame[:1],frame[1:])
    if len(frame)!=1:
        raise ValueError("Grip stems do not join the hub; revise offset, precone or hub thickness.")
    extent=project.span_mm+project.root_offset_mm+100
    bore=(3,occ.addCylinder(0,0,-extent,0,0,2*extent,h.shaft_bore_mm/2))
    frame,_=occ.cut(frame,[bore])
    if len(frame)!=1:
        raise ValueError("Shaft bore split the hub frame.")
    return frame+pins


def preview_hardware(project, collective_deg=0):
    if has_spindle_grips(project):
        from .linked_head import preview
        return preview(spindle_layout(project, collective_deg))
    from .geometry import place_blade_point
    vertices,edges,faces=[],[],[]
    def add(points, panels, blade=None, *, outline=True):
        start=len(vertices)
        vertices.extend(place_blade_point(project,p,blade,collective_deg) if blade is not None else p for p in points)
        for panel in panels:
            face=tuple(start+i for i in panel); faces.append(face)
            if outline:
                edges.extend((a,b) for a,b in zip(face,face[1:]+face[:1]))
    def cylinder(x,y,z,height,radius,blade=None):
        n = 64 if radius > 5 else 32
        points = [(x+radius*math.cos(i*math.tau/n), y+radius*math.sin(i*math.tau/n), z+level*height)
                  for level in (0,1) for i in range(n)]
        panels = [(i,(i+1)%n,(i+1)%n+n,i+n) for i in range(n)]
        panels.extend((tuple(reversed(range(n))),tuple(range(n,2*n))))
        # Keep the round edges and four generators visible without drawing
        # every facet edge on the mast and pins.
        base = len(vertices)
        add(points,panels,blade,outline=False)
        for offset in (base,base+n):
            edges.extend((offset+i,offset+(i+1)%n) for i in range(n))
        edges.extend((base+i,base+i+n) for i in range(0,n,n//4))
    cylinder(0,0,-project.hub_thickness_mm/2,project.hub_thickness_mm,project.hub_radius_mm)
    for blade in range(project.blade_count):
        for x,y,z,dx,dy,dz in grip_boxes(project):
            points=[(x+a*dx,y+b*dy,z+c*dz) for c in (0,1) for b in (0,1) for a in (0,1)]
            add(points,((0,1,3,2),(4,6,7,5),(0,4,5,1),(2,3,7,6),(0,2,6,4),(1,5,7,3)),blade)
        for args in pin_cylinders(project): cylinder(*args,blade=blade)
    return vertices,edges,faces
