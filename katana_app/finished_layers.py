"""Partition the finished STEP by translated copies in the local thickness direction."""
from contextvars import ContextVar
import itertools
import math
from .cad_sections import LineSection
from .tooling import bounds, single

# Installed only by an isolated desktop export worker.
volume_progress = ContextVar("volume_progress",default=None)


def split_layers(part, project):
    """Peel full-span skins from the actual fillets and trims, outside in.

    Every interface is an intersection with the original positioned envelope.
    A very thin edge may run out before the lower skin or core is reached.
    The audit reports those lines explicitly and requires design review.
    """
    current = part
    result = {}
    depth = dict(upper=0., lower=0.)
    for index, ply in enumerate(project.layers,1):
        if ply.start or ply.end != 1:
            raise ValueError("Finished-surface ply cuts need full-span layers.")
        for side, sign in (("upper",-1), ("lower",1)):
            if ply.side not in ("both",side):
                continue
            depth[side] += ply.thickness_mm
            cutter = part.translate((0,0,sign*depth[side]))
            name = f"ply-{index:02}-{side}"
            result[name] = single(current.cut(cutter),name)
            current = single(current.intersect(cutter),"Remaining stack")
    result["core"] = current
    return result, depth


def probes_for(part, project, depth, *, cuts=(), taper=None):
    query = LineSection(part)
    extent = 2*part.BoundingBox().DiagonalLength
    stations = [s.radius_fraction*project.span_mm for s in project.stations]
    bore = project.root_bore_offset_mm
    span = project.span_mm
    radius = project.bore_diameter_mm/2
    ys = set(stations[1:-1])
    ys.update((x+y)/2 for x,y in zip(stations,stations[1:]))
    ys.update((.002*span,.998*span,bore))
    for r in cuts:
        ys.update((r*span-.015,r*span+.015))
    for sign in (-1,1):
        for dr in (-.05,.05,project.root_fillet_mm+.1):
            ys.add(bore+sign*(radius+dr))
    rows,limits = [],[]
    for y in sorted(v for v in ys if 0<v<span):
        required = sum(depth.values())
        if taper is not None:
            from .layer_solids import fraction
            required = sum((2 if ply.side == "both" else 1)*ply.thickness_mm*fraction(ply,y/span,taper,0.)
                           for ply in project.layers)
        # Locate the real mid-depth chord, including both sides of the bore.
        i = next(i for i,t in enumerate(stations[1:]) if t >= y)
        a,b = project.stations[i:i+2]
        t = (y-stations[i])/(stations[i+1]-stations[i])
        z = (1-t)*a.dihedral_mm+t*b.dihedral_mm
        rows.append((y/span, "chord", (0,y,z), (1,0,0)))
        intervals = query.intervals((0,y,z),(1,0,0),extent)
        for lo,hi in intervals:
            for f in (.002,.025,.25,.5,.75,.975,.998):
                x = lo+(hi-lo)*f
                label = "bore" if abs(y-bore)<radius+.5 else "depth"
                rows.append((y/span,label,(x,y,z),(0,0,1)))
                try:
                    spans = query.intervals((x,y,z),(0,0,1),extent)
                except ValueError:
                    limits.append((y/span,"both","","","unresolved","",x,y))
                    continue
                available = sum(b-a for a,b in spans)
                if available < required:
                    limits.append((y/span,"both","","","edge termination",
                                   available/required,x,y))
    return rows,limits


def volume_check(part, pieces, *, sequential=False):
    """Independent intersection of reopened 3D bodies in the setup frame."""
    def measure(shape):
        if not shape.isValid():
            raise ValueError("Invalid Boolean during finished-stack audit.")
        value = math.fsum(abs(s.Volume(1.e-8)) for s in shape.Solids())
        if not math.isfinite(value):
            raise ValueError("Invalid intersection volume.")
        return value
    audit = {}
    if sequential:
        notify = volume_progress.get()
        total = len(pieces)*(len(pieces)+3)//2
        completed = 0

        def advance(phase):
            nonlocal completed
            completed += 1
            if notify is not None:
                notify(completed,total,phase)

        from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Common
        from OCP.TopTools import TopTools_ListOfShape
        from .tooling import kernel

        def independent(body,piece,common=False):
            # Preserve input geometry for the separate pair and excess checks.
            op = BRepAlgoAPI_Common() if common else BRepAlgoAPI_Cut()
            op.SetNonDestructive(True)
            op.SetRunParallel(True)
            objects, tools = TopTools_ListOfShape(), TopTools_ListOfShape()
            objects.Append(body.wrapped)
            tools.Append(piece.wrapped)
            op.SetArguments(objects)
            op.SetTools(tools)
            op.Build()
            if not op.IsDone():
                raise ValueError("Unresolved edge-fill Boolean.")
            return kernel().Shape.cast(op.Shape())

        # A single many-way Boolean can lose coincident trims where the ply
        # ends meet full-depth resin. Check every intermediate remainder.
        remainder, before, steps = part, measure(part), []
        for name in sorted(pieces,key=lambda n:(n=="core",n)):
            item = pieces[name]
            remainder = independent(remainder,item)
            after = measure(remainder)
            expected = measure(item)
            removed = before-after
            if not math.isclose(removed,expected,rel_tol=1.e-5,abs_tol=1.e-5):
                raise ValueError(f"Unresolved removed volume for {name}: {removed:g} vs {expected:g} mm3.")
            steps.append(dict(component=name,removed_mm3=removed,reference_mm3=expected,remainder_mm3=after))
            before = after
            advance("Removal")
        missing = before
        audit["subtractions"] = steps
    overlap = 0.
    worst = None
    for (na,a),(nb,b) in itertools.combinations(pieces.items(),2):
        value = measure(independent(a,b,True) if sequential else a.intersect(b))
        if worst is None or value > worst["volume_mm3"]:
            worst = dict(pair=[na,nb],volume_mm3=value)
        overlap += value
        if sequential:
            advance("Overlap")
    excess = 0.
    for piece in pieces.values():
        excess += measure(independent(piece,part) if sequential else piece.cut(part))
        if sequential:
            advance("Excess")
    if not sequential:
        missing = measure(part.cut(*pieces.values()))
    return dict(overlap_mm3=overlap, excess_mm3=excess, missing_mm3=missing,
                worst_pair=worst, review_limit_mm3=1.e-5,**audit)
