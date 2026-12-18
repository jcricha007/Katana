"""Nonplanar mold review meshes in the projected blade frame.

Both working faces share a triangulation. The upper and lower Z envelopes
therefore cannot cross inside a triangle, even between sampled stations.
"""
import math
import struct

from .tooling import bounds, checked_step, kernel


def _envelopes(xy, triangles):
    import numpy as np
    from scipy.spatial import cKDTree
    low, high = np.full(len(xy), np.inf), np.full(len(xy), -np.inf)
    # Scale the long span axis before searching triangle neighbourhoods.
    scale = np.maximum(np.ptp(xy, axis=0), 1.)
    tree = cKDTree(xy / scale)
    for a, b, c in triangles:
        u, v = b-a, c-a
        det = u[0]*v[1] - u[1]*v[0]
        if abs(det) < 1.e-12:
            continue
        center = (a[:2]+b[:2]+c[:2])/3
        delta = np.array([a[:2], b[:2], c[:2]])-center
        radius = np.linalg.norm(delta/scale, axis=1).max()
        ids = np.asarray(tree.query_ball_point(center/scale, radius+1.e-9), dtype=int)
        dx, dy = (xy[ids]-a[:2]).T
        s, t = (dx*v[1]-dy*v[0])/det, (dy*u[0]-dx*u[1])/det
        keep = (s >= -1.e-7) & (t >= -1.e-7) & (s+t <= 1.0000001)
        z = (a[2]+s*u[2]+t*v[2])[keep]
        ids = ids[keep]
        low[ids] = np.minimum(low[ids], z)
        high[ids] = np.maximum(high[ids], z)
    return low, high


def _write_mesh(path, points, faces):
    """Read the binary STL back and check oriented edge pairing and volume."""
    import numpy as np
    dtype = np.dtype([("normal", "<f4", 3), ("xyz", "<f4", (3, 3)), ("attr", "<u2")])
    data = np.zeros(len(faces), dtype=dtype)
    data["xyz"] = points[faces]
    a, b, c = data["xyz"].astype(float).transpose(1, 0, 2)
    normals = np.cross(b-a, c-a)
    lengths = np.linalg.norm(normals, axis=1)
    if not np.all(np.isfinite(lengths)) or min(lengths) <= 1.e-12:
        raise ValueError("Degenerate mold triangles at STL precision.")
    data["normal"] = normals/lengths[:, None]
    with path.open("wb") as out:
        out.write(struct.pack("<80sI", b"KATANA static mold review / mm", len(faces)))
        data.tofile(out)
    saved = np.fromfile(path, dtype=dtype, offset=84)
    if not np.array_equal(saved, data):
        raise ValueError("STL readback changed the mold.")
    _, ids = np.unique(saved["xyz"].reshape(-1, 3), axis=0, return_inverse=True)
    f = ids.reshape(-1, 3).astype(np.int64)
    n = int(f.max()) + 1
    edges = (f*n + np.roll(f, -1, axis=1)).ravel()
    if (len(np.unique(edges)) != len(edges) or
            not np.array_equal(np.sort(edges), np.sort((edges % n)*n + edges//n))):
        raise ValueError("Mold mesh has an open or non-manifold edge.")
    volume = float(np.einsum("ij,ij->", a, normals)/6)
    if volume <= 0:
        raise ValueError("Inverted mold mesh.")
    return dict(triangles=len(faces), volume_mm3=volume, closed=True)


def make_conformal(stage, part, options, record, plane, project):
    import numpy as np
    from scipy.spatial import Delaunay, cKDTree
    cq = kernel()
    x, y, z, X, Y, Z = bounds(part)
    f, wall = options.flange_mm, options.wall_mm
    drill = (options.pin_mm + options.fit_mm)/2
    if f < 3*drill:
        raise ValueError("Widen the flange for the selected alignment pins.")
    pins = [(x-f/2, y-f/2), (X+f/2, y-f/2), (x-f/2, Y+f/2)]
    core = (0, project.root_bore_offset_mm, project.bore_diameter_mm/2)
    holes = [(*p, drill) for p in pins] + [core]
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    BRepMesh_IncrementalMesh(part.wrapped, .012, False, .08)
    verts, faces = part.tessellate(.1, .08)
    verts = np.array([v.toTuple() for v in verts])
    tri = verts[np.array(faces)]
    if len(tri) > 120000:
        raise ValueError("Reduce blade complexity for the nonplanar mold.")
    # Supplement silhouette samples with cell centers, a background grid and
    # close exterior neighbours to bound the transition at the root and tip.
    pitch = max(.55, (X-x)/110, (Y-y)/650)
    grid = np.mgrid[x:X:pitch, y:Y:pitch].reshape(2, -1).T
    surface = np.unique(np.round(verts[:, :2], 5), axis=0)
    seeds = [surface, grid]
    normals = np.cross(tri[:, 1]-tri[:, 0], tri[:, 2]-tri[:, 0])
    steep = abs(normals[:, 2]) < .45*np.linalg.norm(normals, axis=1)
    fringe = np.unique(np.round(tri[steep, :, :2].reshape(-1, 2), 5), axis=0)
    for offset in ((.04, 0), (-.04, 0), (0, .04), (0, -.04)):
        seeds.append(fringe + offset)
    cloud = np.vstack(seeds)
    # Bin near-coincident XY samples before single-precision mesh export.
    _, keep = np.unique(np.round(cloud, 3), axis=0, return_index=True)
    cloud = np.round(cloud[keep], 4)
    rings = []
    angle = np.arange(96)*math.tau/96
    for a, b, radius in holes:
        r = radius/math.cos(math.pi/96)
        cloud = cloud[np.linalg.norm(cloud-[a, b], axis=1) > r+.02]
        rings.append(np.column_stack((a+r*np.cos(angle), b+r*np.sin(angle))))
    corners = [[x-f, y-f], [X+f, y-f], [X+f, Y+f], [x-f, Y+f]]
    xy = np.vstack([cloud, corners, *rings])
    if len(xy) > 300000:
        raise ValueError("Reduce projected samples for this mold.")
    mesh = Delaunay(xy)
    cells = mesh.simplices
    center = xy[cells].mean(axis=1)
    valid = np.ones(len(cells), dtype=bool)
    for a, b, radius in holes:
        valid &= np.linalg.norm(center-[a, b], axis=1) > radius
    cells = cells[valid]
    # Each through hole must be a full, separate 96-sided loop.
    edges = np.vstack([cells[:, [i, (i+1)%3]] for i in range(3)])
    _, at, count = np.unique(np.sort(edges, axis=1), axis=0, return_index=True, return_counts=True)
    rim = edges[at[count == 1]]
    start = len(cloud)
    expected = [np.arange(start, start+4)]
    expected.extend(np.arange(start+4+i*96, start+4+(i+1)*96) for i in range(4))
    pairs = np.vstack([np.column_stack((r, np.roll(r, 1))) for r in expected])
    if set(map(tuple, np.sort(rim, axis=1))) != set(map(tuple, np.sort(pairs, axis=1))):
        raise ValueError("Mold registration or bore is not a complete loop.")
    low, high = _envelopes(xy, tri)
    active = np.isfinite(low)
    if not active.any():
        raise ValueError("Missing blade projection.")
    # The two flanges coincide outside the projected blade. Extend the local
    # silhouette height to the flange, then level the outer four corners.
    middle = (low[active]+high[active])/2
    distance, near = cKDTree(xy[active]).query(xy[~active], k=8)
    weights = 1/np.maximum(distance, .001)**2
    low[~active] = high[~active] = (middle[near]*weights).sum(axis=1)/weights.sum(axis=1)
    low[start:start+4] = high[start:start+4] = (z+Z)/2
    if np.any(high < low):
        raise ValueError("Mold surfaces cross.")
    u, v, w = xy[cells].transpose(1, 0, 2)
    area = ((v-u)[:, 0]*(w-u)[:, 1] - (v-u)[:, 1]*(w-u)[:, 0])/2
    cavity = float(area @ (high-low)[cells].mean(axis=1))
    drift = abs(cavity/part.Volume()-1)
    if not math.isfinite(drift) or drift > .005:
        raise ValueError(f"Projected cavity volume differs from STEP by {drift:.2%}. Review the blade.")
    n = len(xy)
    i, j = rim.T
    sides = np.vstack([np.column_stack((i, i+n, j+n)), np.column_stack((i, j+n, j))])
    indices = np.vstack([cells, cells[:, ::-1]+n, sides])
    matrix = np.array([getattr(plane, key).toTuple() for key in ("xDir", "yDir", "zDir")])
    halves = {}
    for side, heights, back in (("lower", low, z-wall), ("upper", high, Z+wall)):
        points = np.vstack([np.column_stack((xy, heights)), np.column_stack((xy, np.full(n, back)))])
        posed = points @ matrix + plane.origin.toTuple()
        halves[side] = _write_mesh(stage/f"mold-{side}.stl", posed,
                                   indices if side == "lower" else indices[:, ::-1])
    pin = cq.Solid.makeCylinder(core[2], Z-z+2*wall, (0, core[1], z-wall))
    checked_step(stage, "bore-core", pin.transformShape(plane.rG), record)
    record["mold"] = dict(method="nonplanar projected mesh", halves=halves, alignment_xy_mm=pins,
        guide_diameter_mm=2*drill, core_diameter_mm=2*core[2], cavity_volume_mm3=cavity,
        relative_volume_error=drift, maximum_relative_volume_error=.005,
        pull_axis="setup +/-Z, withdraw nominal core first",
        limitations="Faceted review only. Volume agreement does not establish local fit or draft. "
                    "No process compensation. Inspect edge transitions, core and registration before use.")
