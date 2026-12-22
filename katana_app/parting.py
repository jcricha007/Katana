"""Experimental edge-guided tooling with a separate, relieved cavity master."""
import math

from .geometry import sample_sections, section_profiles
from .planform import effective_stations
from .tooling import kernel, single


def fitted_master(project, relief, left, right, bottom, top, *, root_clearance=0, cap_clearance=None):
    import numpy as np
    from scipy.optimize import minimize_scalar
    cq = kernel()
    stations = effective_stations(project)
    if (project.loft_mode != "ruled" or project.root_fillet_mm or project.shoulder_radius_mm
            or project.tip_shape or project.tip_rake_deg > 0 or len(stations) > 160
            or any(abs(s.twist_deg) > 25 for s in stations)):
        raise ValueError("Fit requires an untrimmed ruled blade, twist within ±25 degrees, flat or back-raked tip.")
    wires, nose, tail = [], [], []
    if cap_clearance is None:
        cap_clearance = relief*4/7
    start = project.stations[-2].radius_fraction
    for st, row, (profile,_) in zip(stations, sample_sections(project), section_profiles(project)):
        mid = len(row)//2
        if (len(row)%2 != 1 or abs(profile[mid][0]) > 1.e-7 or abs(profile[0][0]-1) > 1.e-7
                or any(abs(a[0]-b[0]) > 1.e-7 for a,b in zip(profile,reversed(profile)))):
            raise ValueError("Fit needs paired sections and a finite trailing edge.")
        # Negative twist moves the projected nose onto the upper surface.
        flank = row[mid::-1] if st.twist_deg < 0 else row[mid:]
        edge = cq.Edge.makeSpline([cq.Vector(*p) for p in flank])
        def point(t):
            return edge.positionAt(t, mode="parameter")
        fit = minimize_scalar(lambda t: point(t).x, bounds=(0,edge.paramAt(1.)*.08),method="bounded")
        if not fit.success:
            raise ValueError("Leading edge fit failed.")
        nose.append(min(row[mid], point(fit.x).toTuple()))
        if st.twist_deg == 0 and not project.tip_rake_deg:
            tail.append(tuple((x+y)/2 for x,y in zip(row[0],row[-1])))
        else:
            tail.append(max(row))
        rake = max(0,(st.radius_fraction-start)/(1-start)) if project.tip_rake_deg else 0.
        slope = math.tan(math.radians(st.twist_deg))
        points = []
        for (x,y,z),(px,_) in zip(row,profile):
            # Stretch along the chord, with additional room over the raked cap.
            dx = relief*(px-.32)
            height = z-row[mid][2]+(x-row[mid][0])*slope
            points.append(cq.Vector(x+dx,y+cap_clearance*rake*(1-px),
                                    z-dx*slope+.0018*height))
        wires.append(cq.Wire.assembleEdges([cq.Edge.makeSpline(points[:mid+1]),
                     cq.Edge.makeSpline(points[mid:]), cq.Edge.makeLine(points[-1],points[0])]))
    if root_clearance:
        wires.insert(0,wires[0].translate((0,-root_clearance,0)))
    if cap_clearance and not project.tip_rake_deg:
        wires.append(wires[-1].translate((0,cap_clearance,0)))
    master = single(cq.Solid.makeLoft(wires,ruled=True),"Relieved master")
    # Raked leading and trailing edges have different span coordinates.
    a,b = np.array(nose), np.array(tail)
    if any(np.any(np.diff(edge[:,1]) <= 0) for edge in (a,b)):
        raise ValueError("Projected edges must advance monotonically.")
    grid = np.unique(np.r_[a[:,1],b[:,1]])
    grid = grid[np.r_[np.diff(grid)>.02,True]]
    extra = [np.linspace(u,v,1+math.ceil((v-u)/5)) for u,v in zip(grid,grid[1:]) if v-u>10]
    ys = np.unique(np.concatenate([grid, (grid[1:]+grid[:-1])/2, *extra]))
    if len(ys) > 900 or min(np.diff(ys)) < 1.e-6:
        raise ValueError("Adjust the parting fit station spacing.")
    def line(arr,axis):
        return np.interp(ys,arr[:,1],arr[:,axis])
    x1,x2 = line(a,0),line(b,0)
    z1,z2 = line(a,2),line(b,2)
    if min(x2-x1) <= .1:
        raise ValueError("Projected chord is too short to fit.")
    # Keep the parting face slightly inside each silhouette to avoid tangent cuts.
    inset = .010
    if not project.tip_rake_deg:
        # Approach the mid-plane continuously when the silhouette changes sides.
        inset = .010*np.interp(ys,a[:,1],np.clip([s.twist_deg for s in stations],-1.,1.))
    gradient = (z2-z1-2*inset)/(x2-x1)
    end = np.searchsorted(ys,b[-1,1])
    gradient[end:] = gradient[end]
    rails = []
    for x in (left-2,right+2):
        h = z1+inset+gradient*(x-x1)
        par = np.r_[bottom-1,ys,top+1]
        rails.append(cq.Edge.makeSpline([cq.Vector(x,y,z) for y,z in zip(par,np.r_[h[0],h,h[-1]])],
                                        parameters=par.tolist()))
    return master, cq.Face.makeRuledSurface(*rails)
