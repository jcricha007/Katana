"""Kinematic fabric distortion and spanwise termination geometry on sampled skins."""
from dataclasses import replace
import math

from .geometry import sample_sections
from .layer_audit import table
from .planform import effective_stations


def stagger(project,spacing_mm):
    """Keep outer plies longest. Move only conflicting interior skin ends inboard."""
    from .model import finite
    finite(spacing_mm,"Ply end spacing",.001,project.span_mm)
    root = project.stations[0].radius_fraction
    delta = spacing_mm/project.span_mm
    layers = list(project.layers)
    for field,sign in (("start",1),("end",-1)):
        previous = {}
        for index,ply in sorted(enumerate(layers),key=lambda x: sign*getattr(x[1],field)):
            value = sign*getattr(ply,field)
            if ply.kind!="skin" or (field=="start" and ply.start==root) or (field=="end" and ply.end==1):
                continue
            sides = ("upper","lower") if ply.side=="both" else (ply.side,)
            shifted = max([value]+[previous[s]+delta for s in sides if s in previous])
            if shifted>value+1.e-10:
                if shifted*sign <= root or shifted*sign>=1 or (field=="start" and shifted>=ply.end) or (
                        field=="end" and -shifted<=ply.start):
                    raise ValueError(f"Ply {index+1} cannot accommodate this spacing.")
                layers[index] = replace(ply,**{field:shifted*sign})
            for side in sides:
                previous[side] = shifted
    return replace(project,layers=tuple(layers))


def deformation(along,across,angle):
    """Push orthogonal blank yarns through a local surface Jacobian."""
    import numpy as np
    a = math.radians(angle)
    first = math.cos(a)*along+math.sin(a)*across
    second = -math.sin(a)*along+math.cos(a)*across
    l,m = np.linalg.norm(first),np.linalg.norm(second)
    if min(l,m)<1.e-9 or not math.isfinite(l*m) or np.linalg.norm(np.cross(first,second))<1.e-9:
        raise ValueError("Degenerate fabric map.")
    shear = math.degrees(math.asin(max(-1.,min(1.,float(first@second)/(l*m)))))
    return float(l),float(m),shear,first/l


def survey(stage,project,edge,taper):
    """Map a flat blank aligned to span and signed skin arc from the middle trace."""
    import numpy as np
    from bisect import bisect_left
    radii = [s.radius_fraction for s in effective_stations(project)]
    rows = np.asarray(sample_sections(project))
    lo,hi = edge["trailing_index"],edge["leading_index"]
    values,ends = [],[]
    for i,p in enumerate(project.layers,1):
        if p.kind!="skin":
            continue
        for side in (("upper","lower") if p.side=="both" else (p.side,)):
            # Chord coordinate increases toward the trailing edge on both skins.
            grid = {r for r in radii if p.start<r<p.end}
            grid.update((p.start,p.end))
            for end,r,sign in (("start",p.start,1),("end",p.end,-1)):
                if r in (radii[0],1.):
                    continue
                run=taper/project.span_mm
                grid.update((r+sign*run/2,r+sign*run))
                ends.append(dict(ply=i,side=side,edge=end,span_fraction=r,
                    tip_mm=r*project.span_mm,full_depth_mm=r*project.span_mm+sign*taper,
                    taper_mm=taper,run_to_thickness=taper/p.thickness_mm))
            def section(r):
                k = min(len(rows)-1,max(1,bisect_left(radii,r)))
                w = (r-radii[k-1])/(radii[k]-radii[k-1])
                line = (1-w)*rows[k-1]+w*rows[k]
                if side=="lower":
                    line = line[::-1]
                return line[lo:hi+1][::-1]
            stations = sorted(grid)
            for left,right in zip(stations,stations[1:]):
                if right-left < 1.e-10:
                    continue
                first,last = section(left),section(right)
                middle = (first+last)/2
                def arc(points):
                    s = np.r_[0.,np.cumsum(np.linalg.norm(np.diff(points,axis=0),axis=1))]
                    return s-s[len(points)//2]
                s,t = arc(first),arc(last)
                for j in range(len(middle)-1):
                    dx = middle[j+1]-middle[j]
                    length = np.linalg.norm(dx)
                    if not math.isfinite(length) or length<=1.e-8:
                        raise ValueError("Invalid fabric section at an edge.")
                    chord = dx/length
                    span = ((last[j]+last[j+1]-first[j]-first[j+1])/2
                            -chord*((t[j]+t[j+1]-s[j]-s[j+1])/2))/((right-left)*project.span_mm)
                    warp,weft,shear,direction = deformation(span,chord,p.angle_deg)
                    xyz = (middle[j]+middle[j+1])/2
                    values.append(dict(ply=i,side=side,angle_deg=p.angle_deg,span_fraction=(left+right)/2,
                        from_index=hi-j,to_index=hi-j-1,x_mm=xyz[0],y_mm=xyz[1],z_mm=xyz[2],
                        fiber_x=direction[0],fiber_y=direction[1],fiber_z=direction[2],
                        warp_ratio=warp,weft_ratio=weft,shear_deg=shear))
    if not values:
        raise ValueError("Define a structural skin for a fabric study.")
    for row in ends:
        sep = [abs(row["tip_mm"]-other["tip_mm"]) for other in ends
               if row["side"]==other["side"] and row["ply"]!=other["ply"]]
        row["nearest_end_mm"] = min(sep,default=None)
    table(stage/"fiber-map.csv",values)
    if ends:
        table(stage/"ply-ends.csv",ends)
    worst = max(values,key=lambda row:abs(row["shear_deg"]))
    return dict(cells=len(values),worst_shear=worst,ends=ends,
                largest_length_change=max(abs(v[k]-1.) for v in values for k in ("warp_ratio","weft_ratio")),
                scope="Geometric distortion on the sampled outer skins. Blank datum is the middle trace. "
                      "Assumes no slip. No compaction, forming-limit or load prediction.")
