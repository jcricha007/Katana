"""Design distinct full-depth resin bands outside the usable chordwise stack."""
import math

from .geometry import section_profiles
from .layer_audit import compare_intervals, table
from .cad_sections import LineSection


def plan(project, intervals, limits, report):
    """Keep the full requested stack inside a common chord band across all stations."""
    profile = section_profiles(project)[0][0]
    mid = len(profile)//2
    lo,hi = intervals["core"]
    lo,hi = math.ceil(lo),math.floor(hi)
    for row in limits:
        if row[4] not in ("compression","normal fallback","pole compression","pole fallback"):
            raise ValueError("An unresolved layer limit cannot be replaced with edge fill.")
        index = row[3]
        # A cubic pole j contributes on the interval [j-3,j+1].
        # Ruled sections use a station index with one sample of margin.
        pole = row[4].startswith("pole")
        if index <= mid/2:
            lo = max(lo,index+(1 if pole else 2))
        else:
            hi = min(hi,index-(3 if pole else 2))
    if lo >= hi or hi-lo < 3 or profile[hi][0] >= .4 or profile[lo][0] <= .6:
        raise ValueError("Too little uncompressed chord for edge fill. Reduce the stack or increase blade depth.")
    if any(lo <= row[3] <= hi for row in limits):
        raise ValueError("An unresolved layer limit is inside the retained stack.")
    leading, trailing = profile[hi][0],1-profile[lo][0]
    root = project.stations[0]
    # Keep the bore and fillet inside the structural stack at its root.
    margin = (project.bore_diameter_mm/2+project.root_fillet_mm)/root.chord_mm
    if (leading+margin >= project.twist_axis_fraction or
            trailing+margin >= 1.-project.twist_axis_fraction):
        raise ValueError("Edge fill would reach the root bore. Reduce the layup or adjust the root.")
    intervals.update({"core":(lo,hi),"closeout-leading":(hi,mid),"closeout-trailing":(0,lo)})
    report.update(leading_fraction=leading,trailing_fraction=trailing,
                  root_leading_mm=leading*root.chord_mm,root_trailing_mm=trailing*root.chord_mm,
                  retained_chord_fraction=1.-leading-trailing,
                  trailing_index=lo,leading_index=hi,
                  original_compression_samples=sum("compression" in row[4] for row in limits),
                  original_fallback_samples=sum("fallback" in row[4] for row in limits))
    return lo,hi


def classify_limits(part, pieces, rows):
    """An edge termination is intentional only if a reopened resin band fills the line."""
    envelope = LineSection(part)
    bands = [LineSection(pieces["closeout-"+side]) for side in ("leading","trailing")]
    if "trailing-insert" in pieces:
        bands.append(LineSection(pieces["trailing-insert"]))
    extent = part.BoundingBox().DiagonalLength*2
    unresolved = []
    covered = 0
    for row in rows:
        if row[4] != "edge termination":
            unresolved.append(row)
            continue
        point = row[6],row[7],0.
        def spans(shape):
            return shape.intervals(point,(0,0,1),extent)
        try:
            outer = spans(envelope)
            if outer and max(compare_intervals(outer,{str(i):spans(s) for i,s in enumerate(bands)})) <= .001:
                covered += 1
                continue
        except (ValueError,RuntimeError):
            pass
        unresolved.append(row)
    return covered,unresolved


def write_design(stage, project, report, limits, solids):
    rows = []
    for r,side,ply,j,condition,fraction,*_ in limits:
        rows.append(dict(span_fraction=r,side=side,ply=ply,index=j,original_condition=condition,
                         original_fraction=fraction,edge="trailing" if j <= report["trailing_index"] else "leading"))
    if rows:
        table(stage/"edge-replaced.csv",rows)
    leading,trailing = report["leading_fraction"],report["trailing_fraction"]
    report["resin_mass_g"] = sum(solids[f"closeout-{s}.step"]["mass_g"] for s in ("leading","trailing"))
    table(stage/"edge-fill.csv",[
        dict(span_fraction=s.radius_fraction,chord_mm=s.chord_mm,
             nominal_leading_mm=s.chord_mm*leading,nominal_trailing_mm=s.chord_mm*trailing,
             nominal_stack_width_mm=s.chord_mm*(1.-leading-trailing),
             fill_material=project.layers[-1].material) for s in project.stations])


def _paths(project, report, taper):
    """Interrogate each span strip just inside both trims and at mid-chord."""
    import numpy as np
    from .geometry import sample_sections
    from .planform import effective_stations
    from bisect import bisect_left
    lo,hi = report["trailing_index"],report["leading_index"]
    radii = [s.radius_fraction for s in effective_stations(project)]
    grid = set(radii)
    for p in project.layers:
        if p.start>0: grid.update((p.start,p.start+taper))
        if p.end<1: grid.update((p.end,p.end-taper))
    stations = sorted(grid)
    rows = np.asarray(sample_sections(project))
    for left,right in zip(stations,stations[1:]):
        r = (left+right)/2
        i = max(1,bisect_left(radii,r))
        t = (r-radii[i-1])/(radii[i]-radii[i-1])
        row = (1-t)*rows[i-1]+t*rows[i]
        for j in (lo+1,(lo+hi)//2,hi-1):
            a,b = row[j],row[-1-j]
            length = np.linalg.norm(a-b)
            if not math.isfinite(length) or length < 1.e-8:
                raise ValueError("A retained ply has no usable section depth.")
            yield r,j,(a+b)/2,(a-b)/length


def depth_audit(stage, project, report, pieces, taper):
    """Check retained ply depth on actual STEP lines, including ramp interiors."""
    from .layer_solids import fraction
    lines = {k:LineSection(s) for k,s in pieces.items() if k.startswith("ply-")}
    rows = []
    extent = 2*pieces["core"].BoundingBox().DiagonalLength
    measured = set()
    for r,j,center,axis in _paths(project,report,taper):
        for key,line in lines.items():
            ply = project.layers[int(key.split("-")[1])-1]
            nominal = ply.thickness_mm*fraction(ply,r,taper,0.)
            if nominal <= 1.e-8:
                continue
            status,depth = "measured",None
            try:
                values = line.intervals(center,axis,extent)
                if len(values)!=1:
                    values = line.solid_intervals(center,axis,extent)
                if len(values)!=1:
                    raise ValueError("Expected one retained ply interval.")
                depth = values[0][1]-values[0][0]
                if not math.isfinite(depth) or depth <= 0:
                    raise ValueError("Invalid depth in retained ply.")
                measured.add(key)
                if depth + .001 < nominal:
                    status = "thin"
            except (ValueError,RuntimeError):
                status = "unresolved"
            rows.append(dict(ply=key,span_fraction=r,index_from_trailing_edge=j,
                             x_mm=center[0],y_mm=center[1],z_mm=center[2],
                             dx=axis[0],dy=axis[1],dz=axis[2],
                             scheduled_mm=nominal,measured_mm=depth,status=status))
    if not rows:
        raise ValueError("No retained ply checks are available.")
    table(stage/"ply-depth.csv",rows)
    return dict(lines=len(rows),unresolved=sum(row["status"]=="unresolved" for row in rows),
                unmeasured_plies=sorted(set(lines)-measured),thin=sum(row["status"]=="thin" for row in rows),
                review_limit_mm=.001,
                minimum_ratio=min((row["measured_mm"]/row["scheduled_mm"] for row in rows
                                   if row["status"]!="unresolved"),default=None))
