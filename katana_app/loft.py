"""Spanwise Hermite control nets with common section parameters."""
from .planform import _slopes, effective_stations


def _chord_poles(points):
    # Cubic uniform spline interpolating every station sample. Solve the
    # tridiagonal (1,4,1) system with linear end extrapolation.
    if len(points) == 2:
        return points
    rows = []
    prev, weight = points[0], 0.
    for point in points[1:-1]:
        weight = 1/(4-weight)
        prev = tuple((6*x-p)*weight for x,p in zip(point,prev))
        rows.append((prev, weight))
    result = [points[-1]]
    for point, weight in reversed(rows):
        result.append(tuple(x-weight*y for x,y in zip(point,result[-1])))
    result.append(points[0])
    result.reverse()
    return [result[0], tuple((2*x+y)/3 for x,y in zip(result[0],result[1])),
            *result[1:-1], tuple((2*x+y)/3 for x,y in zip(result[-1],result[-2])), result[-1]]


def _rail(r, values, degree, scales=None):
    slopes = _slopes(r, values)
    for i in range(len(r)-1):
        limit = 2*abs(values[i+1]-values[i])/(r[i+1]-r[i])
        for j in (i, i+1):
            slopes[j] = max(-limit, min(limit, slopes[j]))
    poles = [values[0]]
    for i, (a,b) in enumerate(zip(values,values[1:])):
        h = (r[i+1]-r[i])/degree
        u, v = h*slopes[i], h*slopes[i+1]
        if scales is not None:
            u *= scales[i]
            v *= scales[i+1]
        # Quintic end triples have zero second derivative on both sides.
        poles.extend([a+u, a+2*u, b-2*v, b-v, b] if degree == 5 else [a+u, b-v, b])
    return poles


def build(occ, project, sections, leading, finite_te):
    if len(sections)*len(sections[0]) > 60000:
        raise ValueError("Reduce loft samples or profile points for a smooth surface.")
    r = [s.radius_fraction for s in effective_stations(project)]
    authored = {s.radius_fraction for s in project.stations}
    scales = [project.tangent_scale if radius in authored else 1. for radius in r]
    # A trimmed shoulder fixes the first strip and its shared derivative.
    # Adjust the next free knot without disturbing the matched seam.
    if project.shoulder_radius_mm and len(r)<4 and project.root_tangent!=1.:
        raise ValueError("Add a fourth section to adjust tangency beyond a trimmed root.")
    scales[2 if project.shoulder_radius_mm and len(r)>3 else 0] *= project.root_tangent
    scales[-1] *= project.tip_tangent
    degree = {"C1":3, "C2":5}[project.loft_mode]
    caps = [[], []]
    faces = []
    profiles = [[s[:leading+1] for s in sections],
                [s[leading:] if finite_te else s[leading:]+s[:1] for s in sections]]
    if finite_te:
        profiles.append([(s[-1], s[0]) for s in sections])
    for profile in profiles:
        rows = [_chord_poles(s) for s in profile]
        width = len(rows[0])
        du = 1 if width == 2 else 3
        ku = list(range(width-du+1))
        mu = [du+1]+[1]*(len(ku)-2)+[du+1]
        # Leave the span parameter regular even with flattened X/Z tangency.
        columns = [list(zip(*(_rail(r, v, degree, None if axis == 1 else scales)
                              for axis, v in enumerate(zip(*column)))))
                   for column in zip(*rows)]
        tags = [occ.addPoint(*p) for row in zip(*columns) for p in row]
        if project.shoulder_radius_mm:
            # Isolate the root strip so that the shoulder cutters trim a local
            # ruled face. Match its spanwise derivative at the first smooth knot.
            end = degree*width
            faces.append(occ.addBSplineSurface(tags[:width]+tags[end:end+width], width, degreeU=du, degreeV=1,
                knotsU=ku, multiplicitiesU=mu))
            skin = tags[end:]
            if len(r) > 2:
                for i,(a,b) in enumerate(zip(rows[0],rows[1])):
                    for j in range(1, 3 if degree == 5 else 2):
                        t = j*(r[2]-r[1])/(degree*(r[1]-r[0]))
                        skin[j*width+i] = occ.addPoint(*(v+t*(v-u) for u,v in zip(a,b)))
                faces.append(occ.addBSplineSurface(skin, width, degreeU=du, degreeV=degree,
                    knotsU=ku, multiplicitiesU=mu, knotsV=r[1:],
                    multiplicitiesV=[degree+1]+[degree]*(len(r)-3)+[degree+1]))
        else:
            faces.append(occ.addBSplineSurface(tags, width, degreeU=du, degreeV=degree,
                knotsU=ku, multiplicitiesU=mu, knotsV=r,
                multiplicitiesV=[degree+1]+[degree]*(len(r)-2)+[degree+1]))
        for cap, edge in zip(caps, (tags[:width],tags[-width:])):
            cap.append(occ.addBSpline(edge, degree=du, knots=ku, multiplicities=mu))
    for cap in caps:
        faces.append(occ.addPlaneSurface([occ.addWire(cap, checkClosed=True)]))
    return [(3,occ.addVolume([occ.addSurfaceLoop(faces, sewing=True)]))]
