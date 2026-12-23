"""Refine the reopened STEP shells for a fixed-axis withdrawal check."""
import numpy as np


MAX_TRIANGLES = 500_000
EDGE_MM = .00045
MIDPOINT_MM = .001


def _split(faces, mids):
    """Use the same new vertex on both sides of every marked edge."""
    count = (mids >= 0).sum(axis=1)
    parts = [faces[count == 0]]
    for number in (1, 2, 3):
        mask = count == number
        if not mask.any():
            continue
        rows, edges = faces[mask], mids[mask]
        # Rotate each triangle to put its split edges first, preserving winding.
        if number < 3:
            start = (edges >= 0).argmax(1) if number == 1 else (edges < 0).argmax(1)+1
            order = (start[:,None]+np.arange(3)) % 3
            rows = np.take_along_axis(rows, order, axis=1)
            edges = np.take_along_axis(edges, order, axis=1)
        a,b,c = rows.T
        ab,bc,ca = edges.T
        if number == 1:
            groups = [(a,ab,c), (ab,b,c)]
        elif number == 2:
            groups = [(ab,b,bc), (a,ab,bc), (a,bc,c)]
        else:
            groups = [(a,ab,ca), (ab,b,bc), (ca,bc,c), (ab,bc,ca)]
        parts.extend(np.column_stack(group) for group in groups)
    return np.concatenate(parts)


def _chord_errors(surface, uv, vertices, a, b, mid, points, target):
    """Measure spatial midpoint error even on nonuniformly parameterized faces.

    A UV midpoint can lie far along a nearly straight edge. Start there, then
    seek a closer surface point by local tangent-plane projection. Only an
    evaluated 3D point within the tolerance can accept a chord. Keep the UV
    subdivision itself unchanged to preserve connectivity across trims.
    """
    from OCP.gp import gp_Pnt, gp_Vec
    center = .5*(vertices[a]+vertices[b])
    errors = np.linalg.norm(points-center,axis=1)
    pending = np.flatnonzero(errors>target)
    if not len(pending):
        return errors
    p,du,dv = gp_Pnt(),gp_Vec(),gp_Vec()
    coords = mid.copy()
    low,high = np.minimum(uv[a],uv[b]),np.maximum(uv[a],uv[b])
    for _ in range(5):
        if not len(pending):
            break
        def sample(u,v):
            surface.D1(float(u),float(v),p,du,dv)
            return p.Coord(),du.Coord(),dv.Coord()
        positions,u,v = np.array([sample(*q) for q in coords[pending]]).transpose(1,0,2)
        delta = center[pending]-positions
        def dot(x,y):
            return np.einsum("ij,ij->i",x,y)
        A,B,C,D,E = dot(u,u),dot(u,v),dot(v,v),dot(delta,u),dot(delta,v)
        det = A*C-B*B
        valid = det>1.e-15*A*C
        det = np.where(valid,det,1.)
        step = np.column_stack(((C*D-B*E)/det,(A*E-B*D)/det))
        trial = np.clip(coords[pending]+step,low[pending],high[pending])
        new = np.array([surface.Value(float(x),float(y)).Coord() for x,y in trial])
        dist = np.linalg.norm(new-center[pending],axis=1)
        better = valid & (dist<errors[pending])
        coords[pending[better]] = trial[better]
        errors[pending[better]] = dist[better]
        pending = pending[better & (dist>target)]
    return errors


def _refine(surface, uv, vertices, faces, window, target, budget):
    """Check spatial midpoints of interior chords against their CAD surface."""
    lower, upper = window
    peak = 0.
    for depth in range(13):
        n = len(vertices)
        other = np.roll(faces, -1, axis=1)
        keys = np.minimum(faces, other)*n + np.maximum(faces, other)
        edges, inverse, counts = np.unique(keys.ravel(), return_inverse=True, return_counts=True)
        inverse = inverse.reshape(faces.shape)
        # Pure Z translation preserves XY. Refine all triangles whose boxes
        # reach the padded blade footprint. Keep the entire shell for SAT.
        xy = vertices[faces,:2]
        active = ((xy.max(1) >= lower) & (xy.min(1) <= upper)).all(axis=1)
        relevant = np.zeros(len(edges), dtype=bool)
        relevant[inverse[active]] = True
        # The kernel meshes shared trim edges once. Do not split one side
        # independently or move those vertices off the common 3D trim.
        inside = np.flatnonzero((counts == 2) & relevant)
        if not len(inside):
            return vertices, faces, peak, 0.
        a,b = divmod(edges[inside], n)
        mid = (uv[a]+uv[b])/2
        points = np.array([surface.Value(float(u),float(v)).Coord() for u,v in mid])
        errors = _chord_errors(surface,uv,vertices,a,b,mid,points,target)
        maximum = float(errors.max())
        if not np.isfinite(maximum):
            raise ValueError("Nonfinite CAD midpoint in withdrawal mesh.")
        peak = max(peak, maximum)
        if maximum <= target:
            return vertices, faces, peak, maximum
        if depth == 12:
            point = points[errors.argmax()]
            raise ValueError(f"Withdrawal mesh could not meet the interior chord tolerance. "
                             f"Residual {maximum:.5g} mm vs target {target:.5g} mm near XYZ "
                             + ", ".join(f"{x:.4f}" for x in point))
        split = errors > target
        if depth >= 3:
            # A new diagonal can repeatedly span the same high-curvature
            # patch. Subdivide its incident triangles together to shorten it.
            mark = np.zeros(len(edges), dtype=bool)
            mark[inside[split]] = True
            touched = mark[inverse].any(axis=1)
            mark[inverse[touched]] = True
            split = mark[inside]
        added = int(split.sum())
        if len(faces)+2*added > budget:
            raise ValueError("Reduce blade complexity before refining withdrawal surfaces.")
        ids = np.full(len(edges), -1)
        ids[inside[split]] = np.arange(n, n+added)
        faces = _split(faces, ids[inverse])
        uv = np.vstack([uv, mid[split]])
        vertices = np.vstack([vertices, points[split]])


def _check_shell(triangles):
    """Require finite, nondegenerate triangles and paired opposite edges."""
    if not np.isfinite(triangles).all():
        raise ValueError("Nonfinite withdrawal mesh.")
    a,b,c = triangles.transpose(1,0,2)
    if np.any(np.linalg.norm(np.cross(b-a,c-a), axis=1) <= 1.e-14):
        raise ValueError("Degenerate withdrawal triangle.")
    xyz, inverse = np.unique(triangles.reshape(-1,3), axis=0, return_inverse=True)
    start = inverse.reshape(-1,3)
    end = np.roll(start, -1, axis=1)
    edges = np.minimum(start,end)*len(xyz)+np.maximum(start,end)
    _, ids, counts = np.unique(edges.ravel(), return_inverse=True, return_counts=True)
    balance = np.bincount(ids.ravel(), weights=np.sign(start-end).ravel())
    if np.any(counts != 2) or np.any(balance):
        raise ValueError("Withdrawal mesh has an open, misoriented or nonmanifold seam.")


def triangles(solid, *, blade_bounds=None, evidence=None, target=MIDPOINT_MM):
    """Extract the absolute OCCT mesh directly, avoiding relative remeshing."""
    from OCP.BRep import BRep_Tool
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.BRepTools import BRepTools
    from OCP.IMeshTools import IMeshTools_Parameters
    from OCP.TopAbs import TopAbs_REVERSED
    from OCP.TopLoc import TopLoc_Location

    if not np.isfinite(target) or not 0 < target <= MIDPOINT_MM:
        raise ValueError("Invalid withdrawal mesh tolerance.")
    if blade_bounds is None:
        from .tooling import bounds
        blade_bounds = bounds(solid)
    window = (np.array(blade_bounds[:2])-1., np.array(blade_bounds[3:5])+1.)
    settings = IMeshTools_Parameters()
    settings.Relative = False
    settings.Deflection = min(EDGE_MM, target)
    settings.DeflectionInterior = .012
    settings.Angle = .09
    settings.AngleInterior = .22
    settings.MinSize = .0001
    settings.InParallel = True
    BRepTools.Clean_s(solid.wrapped)
    mesh = BRepMesh_IncrementalMesh(solid.wrapped, settings)
    if not mesh.IsDone():
        raise ValueError("Withdrawal tessellation failed.")

    pieces = []
    total = initial = 0
    peak = residual = 0.
    for face in solid.Faces():
        loc = TopLoc_Location()
        poly = BRep_Tool.Triangulation_s(face.wrapped, loc)
        if poly is None or not poly.NbTriangles() or total+poly.NbTriangles() > MAX_TRIANGLES:
            raise ValueError("Missing or oversized withdrawal mesh face.")
        tr = loc.Transformation()
        nodes = range(1,poly.NbNodes()+1)
        xyz = np.array([poly.Node(i).Transformed(tr).Coord() for i in nodes])
        faces = np.array([triangle.Get() for triangle in poly.Triangles()], dtype=np.int64)-1
        initial += len(faces)
        if face.geomType() != "PLANE":
            if not poly.HasUVNodes():
                raise ValueError("Missing withdrawal surface parameters.")
            uv = np.array([poly.UVNode(i).Coord() for i in nodes])
            xyz, faces, before, after = _refine(
                BRep_Tool.Surface_s(face.wrapped), uv, xyz, faces, window, target, MAX_TRIANGLES-total)
            peak, residual = max(peak, before), max(residual, after)
        if face.wrapped.Orientation() == TopAbs_REVERSED:
            faces = faces[:,::-1]
        pieces.append(xyz[faces])
        total += len(faces)
    if not pieces:
        raise ValueError("Empty withdrawal mesh.")
    result = np.concatenate(pieces)
    _check_shell(result)
    if evidence is not None:
        evidence.update(seed_triangles=initial, triangles=total, closed=True,
                        edge_deflection_mm=settings.Deflection, interior_target_mm=target,
                        peak_midpoint_error_mm=peak, final_midpoint_error_mm=residual)
    return result
