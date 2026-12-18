"""Removable drill guide and carrier for a rectangular stock setup."""
from itertools import combinations

from .tooling import bounds, checked_step, kernel, single, volume


def make_fixture(stage, part, options, record, plane, project):
    cq = kernel()
    # Stock is defined by the same axial supports as the faceted blank.
    m = options.raw_margin_mm + options.allowance_mm
    x,y,z,X,Y,Z = bounds(part)
    x,y,z,X,Y,Z = x-m,y-m,z-m,X+m,Y+m,Z+m
    w,l,h = X-x,Y-y,Z-z
    plate = options.wall_mm
    radius = (options.pin_mm+options.fit_mm)/2
    ear = max(8.,4*radius)
    offset = project.root_bore_offset_mm
    guide = (project.bore_diameter_mm + options.fit_mm)/2
    if min(-x,X,offset-y,Y-offset) <= guide+1:
        raise ValueError("The guide needs more stock around the bore.")
    # Two sacrificial ears extend outside the raw-stock footprint. They
    # register the carrier and the bridge against the same pair of dowels.
    pins = [(x-ear/2,offset),(X+ear/2,offset)]
    span = max(2*ear, 2*guide+6)
    left, right = x-ear-3, X+ear+3
    lower, upper = min(y,offset-span/2)-3, max(Y,offset+span/2)+3
    base = cq.Solid.makeBox(right-left,upper-lower,plate,(left,lower,z-plate))
    bridge = cq.Solid.makeBox(right-left,span,plate,(left,offset-span/2,Z))
    carrier = cq.Solid.makeBox(w,l,h,(x,y,z))
    for a,b in pins:
        lug = cq.Solid.makeBox(ear,span,h,(a-ear/2,b-span/2,z))
        carrier = carrier.fuse(lug).clean()
        cut = cq.Solid.makeCylinder(radius,2*plate+h+2,(a,b,z-plate-1))
        base, carrier, bridge = (s.cut(cut) for s in (base,carrier,bridge))
    bridge = bridge.cut(cq.Solid.makeCylinder(guide,plate+2,(0,offset,Z-1)))
    base = base.cut(cq.Solid.makeCylinder(guide+1,plate+2,(0,offset,z-plate-1)))
    bodies = []
    for name, solid in (("fixture-base",base),("tabbed-carrier",carrier),("drill-guide",bridge)):
        shape = checked_step(stage,name,solid.transformShape(plane.rG),record)
        bodies.append(shape.transformShape(plane.fG))
    if any(volume(a.intersect(b)) > 1e-5 for a,b in combinations(bodies,2)):
        raise ValueError("Fixture bodies interfere.")
    if volume(part.cut(bodies[1])) > 1e-5:
        raise ValueError("The tabbed carrier does not contain the finished blade.")
    tool = cq.Solid.makeCylinder(project.bore_diameter_mm/2,h+2*plate+2,(0,offset,z-plate-1))
    if any(volume(s.intersect(tool)) > 1e-5 for s in (bodies[0],bodies[2])):
        raise ValueError("The guide obstructs the bore axis.")
    record["fixture"] = dict(datum_A_z_mm=z, datum_BC_xy_mm=pins,
        guide_center_xy_mm=[0,offset], guide_diameter_mm=2*guide,
        locating_hole_diameter_mm=2*radius, pin_mm=options.pin_mm,
        carrier_stock_mm=[w+2*ear,upper-lower-6,h],
        note="Use oversized tabbed carrier stock instead of the plain stock. Remove guide and trim ears after use. External clamps and pin fits require review.")
