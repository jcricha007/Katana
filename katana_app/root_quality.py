"""Sample the finished blade faces on each side of selected root seams."""
import math


def root_joints(model, blade, project, station_y):
    """Measure normal rotation and normal curvature across a shared CAD edge."""
    import numpy as np

    def side(face, edge, t, location, tangent):
        uv = model.reparametrizeOnSurface(1, edge, [t], face)
        xyz = model.getValue(2, face, uv)
        if math.dist(location, xyz) > .0001:
            raise ValueError("The trim does not correspond to the surface sample.")
        normal = np.asarray(model.getNormal(face, uv))
        normal /= np.linalg.norm(normal)
        # Resolve a unit direction across the seam in surface coordinates.
        across = np.cross(tangent, normal)
        across /= np.linalg.norm(across)
        jac = np.reshape(model.getDerivative(2, face, uv), (2,3)).T
        (u,v),_,rank,_ = np.linalg.lstsq(jac, across, rcond=None)
        if rank < 2:
            raise ValueError("Singular surface sample.")
        duu,dvv,duv = np.reshape(model.getSecondDerivative(2, face, uv), (3,3))
        curvature = normal @ (u*u*duu + 2*u*v*duv + v*v*dvv)
        if not np.isfinite(curvature):
            raise ValueError("Nonfinite surface curvature.")
        return normal, curvature

    adjacent = {}
    for _, face in model.getBoundary([blade], oriented=False):
        for _, edge in model.getBoundary([(2,face)], oriented=False):
            adjacent.setdefault(edge, set()).add(face)
    samples = {}
    if project.shoulder_radius_mm and project.loft_mode != "ruled":
        samples["root_strip"] = []
    if project.root_fillet_mm:
        samples["bore_rim"] = []
    samples.update(root_cap=[], tip_cap=[], span_edges=[])
    if project.shoulder_radius_mm:
        samples["shoulder_trim"] = []
    skipped = 0
    tip = project.span_mm - abs(math.tan(math.radians(project.tip_rake_deg)))*project.stations[-1].chord_mm
    tip = max(tip, project.stations[-2].radius_fraction*project.span_mm+.0001)
    for edge, faces in adjacent.items():
        if len(faces) != 2:
            continue
        a,b = model.getParametrizationBounds(1,edge)
        params = [float(a[0]+(b[0]-a[0])*w) for w in (.17,.39,.61,.83)]
        points = np.reshape(model.getValue(1,edge,params), (-1,3))
        if "root_strip" in samples and all(abs(y-station_y)<1.e-5 for _,y,_ in points):
            joint = "root_strip"
        elif "bore_rim" in samples and all(
                abs(math.hypot(x,y-project.root_bore_offset_mm)-project.bore_diameter_mm/2)
                <= project.root_fillet_mm*2+.001 for x,y,_ in points) and np.ptp(points[:,0])+np.ptp(points[:,1]) > 1.e-4:
            joint = "bore_rim"
        elif all(abs(y)<1.e-5 for y in points[:,1]):
            joint = "root_cap"
        elif project.shoulder_radius_mm and max(points[:,1]) <= project.shoulder_radius_mm + .001:
            joint = "shoulder_trim"
        elif min(points[:,1]) >= tip-.0001:
            joint = "tip_cap"
        elif np.ptp(points[:,1]) > .001:
            joint = "span_edges"
        else:
            continue
        for t, point in zip(params, points):
            try:
                tangent = model.getDerivative(1,edge,[t])
                (n,k),(m,h) = [side(f, edge, t, point, tangent) for f in sorted(faces)]
                dot = float(n@m)
                angle = math.degrees(math.atan2(np.linalg.norm(np.cross(n,m)), abs(dot)))
                jump = abs(float(k-h if dot>=0 else k+h))
                if not math.isfinite(angle+jump):
                    raise ValueError("Nonfinite surface measurement.")
                samples[joint].append(dict(local_point_mm=point.tolist(),
                    tangent_break_deg=angle, curvature_jump_per_mm=jump))
            except (ValueError, np.linalg.LinAlgError):
                skipped += 1
    report = dict(frame="Local blade before assembly placement", unresolved_samples=skipped)
    for name, rows in samples.items():
        report[name] = dict(samples=len(rows),
            worst_angle=max(rows,key=lambda r:r["tangent_break_deg"],default=None),
            worst_curvature=max(rows,key=lambda r:r["curvature_jump_per_mm"],default=None))
    if project.tip_shape:
        from .tip_quality import measure
        report["tip_skin"] = measure(model,blade,project)
    return report
