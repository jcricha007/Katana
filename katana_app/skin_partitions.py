"""Cut matched smooth STEP skins with shared B-spline interfaces."""
import math

from .layer_solids import depth_factors, fraction
from .tooling import kernel, single


def panels(part, span, cuts):
    """Match upper and lower loft strips by span, never STEP order."""
    from OCP.BRep import BRep_Tool
    from OCP.Geom import Geom_BSplineSurface
    groups = {}
    for face in part.Faces():
        s = BRep_Tool.Surface_s(face.wrapped)
        if not isinstance(s, Geom_BSplineSurface) or s.UDegree() != 3 or s.NbUPoles() < 5:
            continue
        u = s.NbUPoles()
        dx = s.Pole(1, 1).X() - s.Pole(u, 1).X()
        if abs(dx) < 1 or s.IsURational() or s.IsVRational():
            continue
        te = 1 if dx > 0 else u
        # Rake retracts either the leading or the trailing edge.
        key = tuple(round(max(s.Pole(1,j).Y(),s.Pole(u,j).Y())/span,10)
                    for j in (1,s.NbVPoles()))
        group = groups.setdefault(key, {})
        if te in group:
            raise ValueError("Ambiguous finished skin strip.")
        group[te] = s.Copy()
    end = 0.
    for (a, b), group in sorted(groups.items()):
        if abs(a-end) > 1.e-8 or b <= a or len(group) != 2 or 1 not in group:
            raise ValueError("Unpaired or discontinuous finished loft panels.")
        top, bottom = (group[k] for k in sorted(group))
        end = b
        if (top.NbUPoles() != bottom.NbUPoles() or top.VDegree() != bottom.VDegree()
                or top.Bounds() != bottom.Bounds() or top.Bounds()[:2] != (0., float(top.NbUPoles()-3))):
            raise ValueError("Use a matched C1 or C2 loft for detailed layers.")
        v0, v1 = top.Bounds()[2:]
        for r in cuts:
            if a+1.e-9 < r < b-1.e-9:
                for s in (top, bottom):
                    s.InsertVKnot(v0+(r-a)*(v1-v0)/(b-a), s.VDegree(), 1.e-10, False)
        def knots(s):
            return [s.VKnot(i) for i in range(1, s.NbVKnots()+1) for _ in range(s.VMultiplicity(i))]
        if knots(top) != knots(bottom):
            raise ValueError("Upper and lower knot sequences differ.")
        # Greville positions reproduce linear ramps exactly on an unclipped strip.
        seq, degree = knots(top), top.VDegree()
        radii = [a+(b-a)*(sum(seq[j:j+degree])/degree-v0)/(v1-v0)
                 for j in range(1, top.NbVPoles()+1)]
        yield top, bottom, radii
    if abs(end-1.) > 1.e-8:
        raise ValueError("Incomplete finished loft. Use paired C1 or C2 skins.")


def partition(part, project, options, intervals, normal, stats, limits, *, edge_fill=None):
    """Split the remaining solid at each cumulative interface, retaining actual trims."""
    import numpy as np
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakeEdge
    from OCP.gp import gp_Pnt
    cq = kernel()
    taper = options.drop_length_mm/project.span_mm
    cuts, tools, closeouts = set(), {}, []
    depth = dict(upper=0., lower=0.)
    for ply in project.layers:
        if ((ply.start > 0)+(ply.end < 1))*taper >= ply.end-ply.start:
            raise ValueError("Shorten the taper to fit inside the ply span.")
        if ply.start > 0:
            cuts.update((ply.start, ply.start+taper))
        if ply.end < 1:
            cuts.update((ply.end-taper, ply.end))
        for side in depth:
            if ply.side in ("both", side):
                depth[side] += ply.thickness_mm

    seam = None
    witnesses = {}
    sections = []
    for upper, lower, rs in panels(part, project.span_mm, sorted(cuts)):
        n = upper.NbUPoles()
        def poles(surface, indices):
            return np.asarray([[surface.Pole(i,j).Coord() for i in indices]
                               for j in range(1, len(rs)+1)])
        outside = [poles(upper, range(1,n+1)), poles(lower, range(n,0,-1))]
        gap = outside[1]-outside[0]
        length = np.linalg.norm(gap,axis=2)
        if np.max(length[:,-1]) > 1.e-6:
            raise ValueError("Unmatched leading-edge poles.")
        factors = np.asarray([depth_factors(s,gap) if normal else np.ones_like(length) for s in outside])
        # The root strip and smooth panel must use the very same seam.
        if seam is not None:
            factors[:,0] = seam
        seam = factors[:,-1].copy()
        if normal:
            stats["normal_samples"] += factors.size
            stats["fallback_samples"] += int(np.count_nonzero(factors >= 2.))
            if edge_fill is not None:
                for k,j,i in zip(*np.where(factors >= 2.)):
                    limits.append((rs[j],("upper","lower")[k],"",int(i),"pole fallback","",*outside[k][j,i,:2]))
        total = np.zeros_like(length)
        layers = []
        for index, ply in enumerate(project.layers,1):
            h = np.asarray([ply.thickness_mm*fraction(ply,r,taper,0.) for r in rs])[:,None]
            for k, side in enumerate(depth):
                if ply.side not in ("both", side):
                    continue
                amount = h*factors[k]
                total += amount
                layers.append((f"ply-{index:02}-{side}", ply, k, amount))
        if np.any(np.max(.85*length-total,axis=1) <= 0):
            raise ValueError("No clearance for a core in the finished loft.")
        scale = np.minimum(1., .85*length/np.maximum(total,1.e-12))
        for j,i in zip(*np.where((scale < 1.) & (length > 1.e-7) & (total > 1.e-9))):
            x,y,_ = outside[0][j,i]
            limits.append((rs[j],"both","",int(i),"pole compression",float(scale[j,i]),x,y))
        disp = gap*(scale/np.maximum(length,1.e-10))[:,:,None]
        current = [s.copy() for s in outside]
        skin = [upper,lower]
        for name, ply, k, amount in layers:
            lo, hi = max(rs[0],ply.start), min(rs[-1],ply.end)
            if hi-lo < 1.e-9:
                continue
            current[k] += (1-2*k)*disp*amount[:,:,None]
            tool = (lower if k else upper).Copy()
            for j,row in enumerate(current[k],1):
                for i,xyz in enumerate(row):
                    tool.SetPole(n-i if k else i+1,j,gp_Pnt(*xyz))
            skin[k] = tool
            u0,u1,v0,v1 = tool.Bounds()
            def parameter(r):
                return v0+(v1-v0)*(r-rs[0])/(rs[-1]-rs[0])
            # Plain station lofts can use a single trimmed face. Avoid adding
            # artificial section seams to the independent line checks.
            if project.planform_interpolation != "smooth":
                builder = BRepBuilderAPI_MakeFace(tool,u0,u1,parameter(lo),parameter(hi),1.e-7)
                tools.setdefault(name,[]).append(cq.Face(builder.Face()))
                continue
            # Smooth planforms add interpolated stations. Restrict the dense
            # net at each taper knot to avoid intersecting trim wires.
            grid = [lo]+[r for r in sorted(cuts) if lo+1.e-9 < r < hi-1.e-9]+[hi]
            for start,stop in zip(grid,grid[1:]):
                piece = tool.Copy()
                piece.Segment(u0,u1,parameter(start),parameter(stop))
                builder = BRepBuilderAPI_MakeFace(piece,1.e-7)
                tools.setdefault(name,[]).append(cq.Face(builder.Face()))
        sections.append((upper,lower,rs,skin))

    if edge_fill is not None:
        from .edge_fill import plan
        plan(project,intervals,limits,edge_fill)
    for upper,lower,rs,skin in sections:
        n = upper.NbUPoles()
        # Choose material by an interior point in the final core. A thick
        # asymmetric ply can be larger than the remainder. Never sort by mass.
        for label, (u0,u1) in (intervals or {"core":(0,n-3)}).items():
            if label in witnesses or rs[-1] < .45:
                continue
            v0,v1 = upper.Bounds()[2:]
            u = (u0+u1)/2
            v = (v0+v1)/2
            a,b = skin[0].Value(u,v), skin[1].Value(n-3-u,v)
            point = tuple((x+y)/2 for x,y in zip(a.Coord(),b.Coord()))
            if part.isInside(point):
                witnesses[label] = point
        if intervals:
            faces = (upper,lower) if edge_fill is not None else skin
            for u in intervals["core"]:
                edges = [cq.Edge(BRepBuilderAPI_MakeEdge(s.UIso(t)).Edge())
                         for s,t in ((faces[0],u),(faces[1],n-3-u))]
                closeouts.append(cq.Face.makeRuledSurface(*edges))

    def find_region(bodies,label):
        point = witnesses.get(label)
        found = [body for body in bodies if point is not None and body.isInside(point)]
        if len(found) != 1:
            raise ValueError(f"Cannot identify {label} inside the finished skin.")
        bodies.remove(found[0])
        return single(found[0],label)

    def separate_bands(current):
        bodies = current.split(*closeouts).Solids()
        if len(bodies) != 3:
            raise ValueError("Closeouts cross a trim or do not split the core into three solids.")
        for label in ("closeout-leading", "closeout-trailing"):
            pieces[label] = find_region(bodies,label)
        return find_region(bodies, "core")

    pieces = {}
    current = separate_bands(part) if edge_fill is not None else part
    for name, faces in sorted(tools.items(),key=lambda item: (int(item[0].split("-")[1]),item[0].endswith("lower"))):
        bodies = current.split(*faces).Solids()
        if len(bodies) != 2:
            raise ValueError(f"{name} does not form a contiguous tapered ply ({len(bodies)} regions).")
        current = find_region(bodies, "core")
        pieces[name] = single(bodies[0],name)
    if closeouts and edge_fill is None:
        current = separate_bands(current)
    pieces["core"] = single(current,"Core")
    if not math.isclose(sum(b.Volume(1.e-8) for b in pieces.values()),part.Volume(1.e-8),rel_tol=1.e-5):
        raise ValueError("Finished skin cuts did not conserve volume.")
    return pieces, depth, cuts
