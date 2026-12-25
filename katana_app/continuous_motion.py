"""Bound the CAD gap on relative screw motions between solved poses."""
import math


def trajectory(start,end,corners):
    """Return a constant-twist relative path and an upper bound on point speed."""
    import numpy as np
    from scipy.spatial.transform import Rotation
    delta = np.linalg.inv(start)@end
    shift = delta[:3,3]
    spin = Rotation.from_matrix(delta[:3,:3]).as_rotvec()
    angle = np.linalg.norm(spin)
    if angle < 1.e-10:
        center,advance = np.zeros(3),shift
    else:
        axis = spin/angle
        advance = axis*(axis@shift)
        center = np.linalg.solve(np.eye(3)-delta[:3,:3]+np.outer(axis,axis),shift-advance)
    # Every point is inside the box. A convex norm attains its maximum
    # over the box at a corner. Rigid rotation preserves that speed.
    speed = float(np.linalg.norm(np.cross(spin,corners-center)+advance,axis=1).max())

    def at(t):
        if t==0: return start
        if t==1: return end
        step = np.eye(4)
        step[:3,:3] = Rotation.from_rotvec(spin*t).as_matrix()
        step[:3,3] = (np.eye(3)-step[:3,:3])@center+advance*t
        return start@step
    return at,speed


def interval(distance,speed,required,depth=9):
    """Use the endpoint Lipschitz cones. An exhausted budget is never a pass."""
    best = [float("inf"),0.]
    def sample(t):
        value = float(distance(t))
        if not math.isfinite(value) or value<0:
            raise ValueError("Invalid CAD distance")
        if value<best[0]:
            best[:] = value,t
        return value

    def check(a,b,da,db,remaining):
        if min(da,db)<=required+1.e-6:
            return "contact",0.
        lower = max(0.,(da+db-speed*(b-a))/2-1.e-6)
        if lower>required:
            return "clear",lower
        if not remaining:
            return "unresolved",0.
        mid = (a+b)/2
        distance_mid = sample(mid)
        if distance_mid<=required+1.e-6:
            return "contact",0.
        left,x = check(a,mid,da,distance_mid,remaining-1)
        if left=="contact": return left,0.
        right,y = check(mid,b,distance_mid,db,remaining-1)
        return (right if right!="clear" else left),min(x,y)

    status,lower = check(0.,1.,sample(0.),sample(1.),depth)
    return dict(status=status,lower_bound_mm=lower,closest_sample_mm=best[0],parameter=best[1])


def inspect(project,rows,meshes,pair,required,budget=1600):
    """Test all signed input intervals and azimuth intervals including wraparound."""
    import numpy as np
    from itertools import product
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    from OCP.gp import gp_Trsf
    from .tooling import kernel,bounds
    from .motion_pose import transforms
    if len(pair)!=2 or pair[0]==pair[1] or any(k not in meshes for k in pair):
        raise ValueError("Choose two distinct moving component IDs.")
    a,b = (meshes[name].solid for name in pair)
    box = bounds(b)
    corners = np.array(list(product(*zip(box[:3],box[3:]))))
    cache,paths,poses = {},[],{}
    def relative(i):
        if i not in poses:
            if rows[i]["status"]=="unreachable" or rows[i].get("solid_status")=="unresolved":
                raise ValueError("Unresolved endpoint")
            parts = transforms(project,rows[i])
            poses[i] = np.linalg.inv(parts[pair[0]])@parts[pair[1]]
        return poses[i]

    def gap(matrix):
        key = tuple(matrix[:3].round(11).ravel())
        if key not in cache:
            if len(cache)>=budget:
                raise ValueError("Distance budget exhausted")
            move = gp_Trsf()
            move.SetValues(*matrix[:3].ravel())
            placed = b.moved(kernel().Location(move))
            query = BRepExtrema_DistShapeShape(a.wrapped,placed.wrapped)
            if not query.IsDone():
                raise ValueError("No closest points")
            cache[key] = float(query.Value())
        return cache[key]

    def add(i,j,kind):
        try:
            at,speed = trajectory(relative(i),relative(j),corners)
            result = interval(lambda t:gap(at(t)),speed,required)
        except (RuntimeError,ValueError,np.linalg.LinAlgError) as exc:
            result = dict(status="unresolved",reason=str(exc))
        paths.append(dict(start_row=i,end_row=j,axis=kind,**result))

    levels = (-1.,-.5,0.,.5,1.)
    grid = {(row["fraction"],row["azimuth_deg"]):i for i,row in enumerate(rows) if "azimuth_deg" in row}
    angles = sorted({a for _,a in grid})
    for k,az in enumerate(angles):
        for j,level in enumerate(levels):
            i = grid.get((level,az))
            if i is None:
                continue
            following = grid.get((level,angles[(k+1)%len(angles)]))
            if following is not None:
                add(i,following,"azimuth")
            if j and (levels[j-1],az) in grid:
                add(grid[levels[j-1],az],i,"input")
    missing = 9*len(angles)-len(paths)
    blocked = sum(p["status"]=="contact" for p in paths)
    unknown = missing+sum(p["status"]=="unresolved" for p in paths)
    return dict(pair=list(pair),required_mm=required,intervals=paths,queries=len(cache),
                breaches=blocked,unresolved=unknown,missing_intervals=missing,
                status="HOLD" if blocked or unknown or not paths else "clear",
                minimum_bound_mm=min((p.get("lower_bound_mm",0.) for p in paths),default=None) if not missing else None,
                scope="Chosen pair only. Piecewise relative screw motion along the input and azimuth grid. "
                      "The physical linkage can depart from these interpolants.")
