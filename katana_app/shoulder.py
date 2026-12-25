"""Plan-view cutter for an eased shoulder with straight endpoint tangents."""
import math


def control_points(x, side, slope, radius):
    # Define a quintic in a local frame. At each end, three equidistant
    # collinear poles give zero second derivative. Extend the nominal profile
    # beyond each boundary by 0.1 micron for a transverse Boolean intersection.
    norm = math.hypot(1, slope)
    length = radius/(norm-slope)
    reach = length/norm
    eps = .0001
    return ([(x+side*length*(1-t), -eps) for t in (0., .28, .56)] +
            [(x+side*(slope*y-eps), y) for y in (.44*reach, .72*reach, reach)])


def septic_points(x,side,slope,radius):
    """A degree-seven transition with zero second and third endpoint derivatives."""
    norm = math.hypot(1.,slope)
    length = radius/(norm-slope)
    reach = length/norm
    # Retain a transverse trim. Smaller overruns left unpaired STEP edges.
    # Four equally spaced controls match the straight boundary curvature rate.
    eps = .00005
    return ([(x+side*length*(1-i*.205),-eps) for i in range(4)]+
            [(x+side*(slope*y-eps),y) for y in (reach*(1-i*.205) for i in (3,2,1,0))])


def make_cutter(occ, x, side, slope, radius, extent,style="quintic"):
    points = (septic_points if style=="septic" else control_points)(x,side,slope,radius)
    ids = [occ.addPoint(u,v,-extent) for u,v in points]
    arc = occ.addBezier(ids)
    outside = x-side*(radius+1)
    loop = [ids[-1], occ.addPoint(outside, points[-1][1], -extent),
            occ.addPoint(outside, points[0][1], -extent), ids[0]]
    boundary = [arc] + [occ.addLine(a,b) for a,b in zip(loop, loop[1:])]
    face = occ.addPlaneSurface([occ.addCurveLoop(boundary)])
    bodies = [entity for entity in occ.extrude([(2,face)], 0, 0, 2*extent) if entity[0] == 3]
    if len(bodies) != 1:
        raise ValueError("Could not form the shoulder cutter.")
    return bodies
