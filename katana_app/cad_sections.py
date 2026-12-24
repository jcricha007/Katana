"""Line sections of reopened solids in millimeters, shared by tooling and propellers."""
import math


class LineSection:
    def __init__(self, solid):
        from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector
        self.solid = solid
        self.recovered = 0
        self.query = IntCurvesFace_ShapeIntersector()
        self.query.Load(solid.wrapped, 1.e-7)

    def intervals(self, origin, direction, extent):
        """Return pairs of distances on a line fully spanning a closed solid."""
        from OCP.gp import gp_Dir, gp_Lin, gp_Pnt
        from OCP.IntCurveSurface import IntCurveSurface_Tangent
        q = self.query
        q.Perform(gp_Lin(gp_Pnt(*origin), gp_Dir(*direction)), -extent, extent)
        if not q.IsDone():
            raise ValueError("Could not intersect the CAD section.")
        hits = []
        for i in range(1, q.NbPnt()+1):
            t = q.WParameter(i)
            if not math.isfinite(t) or q.Transition(i) == IntCurveSurface_Tangent:
                raise ValueError("Ambiguous CAD section at a tangent.")
            hits.append(t)
        # Shared trims can return the same intersection from both faces.
        points = []
        for t in sorted(hits):
            if not points or t-points[-1] > 1.e-7:
                points.append(t)
        if len(points) % 2:
            return self._recover(origin, direction, extent, points)
        return list(zip(points[::2], points[1::2]))

    def solid_intervals(self, origin, direction, extent):
        """Cut the whole solid on the original line, including legitimate empty cuts."""
        return self._recover(origin,direction,extent,None)

    def _recover(self, origin, direction, extent, hits):
        """Recheck an odd crossing count with a solid Boolean on the same line."""
        from .tooling import kernel
        cq = kernel()
        start = cq.Vector(*origin)
        unit = cq.Vector(*direction).normalized()
        line = cq.Edge.makeLine(start-unit*extent,start+unit*extent)
        section = line.intersect(self.solid)
        if not section.isValid():
            raise ValueError("Invalid solid intersection on CAD section.")
        intervals = []
        for edge in section.Edges():
            a,b = sorted((point-start).dot(unit) for point in (edge.startPoint(),edge.endPoint()))
            if not (-extent < a < b < extent) or not math.isclose(b-a,edge.Length(),abs_tol=1.e-7):
                raise ValueError("Invalid or truncated section interval.")
            intervals.append((a,b))
        intervals.sort()
        if ((hits is not None and not intervals) or any(a[1] > b[0] for a,b in zip(intervals,intervals[1:]))
                or any(not any(abs(t-x) <= 1.e-5 for pair in intervals for x in pair) for t in (hits or ()))):
            raise ValueError("Conflicting CAD section intersections.")
        self.recovered += 1
        return intervals
