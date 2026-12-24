"""Sample each closing profile on the local CAD skins, including imported tips."""
import math


def measure(model,blade,project):
    import numpy as np
    from .geometry import sample_sections
    tip = project.tip_shape
    count = len(tip.rows())
    lines = sample_sections(project)[-count:]
    candidates = []
    for _,face in model.getBoundary([blade],oriented=False):
        box = model.getBoundingBox(2,face)
        if box[4]-box[1]>.0001 and box[4]>=project.span_mm-tip.length_mm-.001:
            candidates.append((face,box))

    def at(point,j,mid,side,seed=False):
        fits = []
        for face,box in candidates:
            if any(x<lo-.002 or x>hi+.002 for x,lo,hi in zip(point,box,box[3:])):
                continue
            try:
                lo,hi = model.getParametrizationBounds(2,face)
                if seed:
                    # Steep custom panels can have multiple stationary projections.
                    # Recover the authored spline knot in its native parameter frame.
                    from .planform import effective_stations
                    start = effective_stations(project)[1].radius_fraction if project.shoulder_radius_mm else 0.
                    f = (point[1]/project.span_mm-start)/(1-start)
                    u = j/mid if side=="upper" else 1.-j/mid
                    uv = lo+(hi-lo)*np.array([u,f])
                else:
                    xyz,uv = model.getClosestPoint(2,face,point)
                    if math.dist(xyz,point)>.002:
                        continue
                # Confirm the parameter belongs to the bounded skin, not an extension.
                if any(u<a-1.e-6 or u>b+1.e-6 for u,a,b in zip(uv,lo,hi)):
                    continue
                xyz = model.getValue(2,face,uv)
                error = math.dist(xyz,point)
                if not math.isfinite(error) or error>.002:
                    continue
                n = np.asarray(model.getNormal(face,uv))
                if not np.isfinite(n).all() or np.linalg.norm(n)<1.e-9:
                    continue
                k1,k2,_,_ = model.getPrincipalCurvatures(face,uv)
                curves = sorted([abs(float(k1[0])),abs(float(k2[0]))])
                if not all(map(math.isfinite,curves)):
                    continue
                # At ruled knots choose the inboard face on both imports.
                fits.append((round(error,6),box[1],dict(knot_recovery=seed,point_mm=xyz.tolist(),normal=(n/np.linalg.norm(n)).tolist(),
                                  principal_abs_per_mm=curves,profile_error_mm=error)))
            except (ValueError,RuntimeError,IndexError,ArithmeticError):
                continue
        return min(fits,key=lambda t:t[:2])[2] if fits else None

    rows = []
    for i,(line,(u,scale,offset)) in enumerate(zip(lines,tip.rows())):
        mid = len(line)//2
        for side in ("upper","lower"):
            for j in sorted({max(1,min(mid-1,round(mid*x))) for x in (.15,.35,.5,.65,.85)}):
                point = line[j if side=="upper" else -1-j]
                value = at(point,j,mid,side)
                if value is None and project.loft_mode!="ruled":
                    value = at(point,j,mid,side,True)
                rows.append(dict(row=i,tip_fraction=u,chord_scale=scale,sweep_mm=offset,
                                 side=side,index=j,design_mm=list(point),measurement=value))
    return dict(mode=tip.mode,stations=count,samples=rows,
                unresolved=sum(r["measurement"] is None for r in rows))


def compare(before,after):
    import numpy as np
    def mapped(data):
        return {(s["row"],s["side"],s["index"]):s["measurement"] for s in data["samples"]}
    a,b = mapped(before),mapped(after)
    samples = []
    faults = 0
    for key in sorted(a.keys()|b.keys()):
        p,q = a.get(key),b.get(key)
        if p is None or q is None:
            faults += 1
            continue
        n,m = p["normal"],q["normal"]
        angle = math.degrees(math.atan2(float(np.linalg.norm(np.cross(n,m))),abs(float(np.dot(n,m)))))
        samples.append(dict(row=key[0],side=key[1],index=key[2],local_point_mm=q["point_mm"],
            move_mm=math.dist(p["point_mm"],q["point_mm"]),normal_change_deg=angle,
            profile_error_mm=max(p["profile_error_mm"],q["profile_error_mm"]),
            curvature_change_per_mm=max(abs(i-j) for i,j in zip(p["principal_abs_per_mm"],q["principal_abs_per_mm"])),
            peak_per_mm=max(q["principal_abs_per_mm"])))
    limits = dict(move_mm=.001,normal_change_deg=.1,profile_error_mm=.001,curvature_change_per_mm=.005)
    worst = {k:max(samples,key=lambda r:r[k],default=None) for k in (*limits,"peak_per_mm")}
    flags = [k for k,v in limits.items() if not samples or worst[k][k]>v]
    if faults:
        flags.append("unresolved")
    return dict(status="HOLD" if flags else "review",matched=len(samples),unresolved=faults,
                checks=limits,flags=flags,worst=worst)
