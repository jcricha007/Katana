"""Continuous axis-aligned translation checks on the reopened STEP tessellations."""
import numpy as np
from scipy.spatial import cKDTree

from .withdrawal_mesh import triangles


def hierarchy(tri, size):
    # Sorting only affects traversal cost. Every triangle has one leaf.
    ids = cKDTree(tri.mean(axis=1),leafsize=4).indices
    lower = np.full((size,3),np.inf)
    upper = np.full((size,3),-np.inf)
    lower[:len(ids)] = tri[ids].min(axis=1)
    upper[:len(ids)] = tri[ids].max(axis=1)
    levels = [(lower,upper)]
    while len(lower)>1:
        lower = np.minimum(lower[::2],lower[1::2])
        upper = np.maximum(upper[::2],upper[1::2])
        levels.append((lower,upper))
    return ids,levels[::-1]


def candidates(fixed, moving, travel, gap):
    size = 1 << (max(len(fixed),len(moving))-1).bit_length()
    ai,a = hierarchy(fixed,size)
    bi,b = hierarchy(moving,size)
    def visit(i,j,level):
        f,g = a[level]
        h,k = b[level]
        valid = ((f[i,0] <= k[j,0]) & (g[i,0] >= h[j,0]) &
                 (f[i,1] <= k[j,1]) & (g[i,1] >= h[j,1]) &
                 (f[i,2] <= k[j,2]+travel) & (g[i,2]+gap >= h[j,2]))
        i,j = i[valid],j[valid]
        for start in range(0,len(i),32768):
            p,q = i[start:start+32768],j[start:start+32768]
            if level == len(a)-1:
                yield ai[p],bi[q]
            else:
                yield from visit((2*p[:,None]+[0,0,1,1]).ravel(),
                                 (2*q[:,None]+[0,1,0,1]).ravel(),level+1)
    yield from visit(np.zeros(1,dtype=int),np.zeros(1,dtype=int),0)


def contact_interval(a,b,travel,gap):
    """Intersect time intervals on all separating axes. B moves along +Z.

    Include negative travel down to -gap for a requested axial clearance.
    Extra in-plane axes cover coplanar and edge-on triangles.
    """
    ea,eb = np.roll(a,-1,axis=1)-a,np.roll(b,-1,axis=1)-b
    na,nb = np.cross(ea[:,0],ea[:,1]),np.cross(eb[:,0],eb[:,1])
    low,high = np.full(len(a),-float(gap)),np.full(len(a),float(travel))
    def clip(axis):
        x = np.einsum("nij,nj->ni",a,axis)
        y = np.einsum("nij,nj->ni",b,axis)
        lo = x.min(axis=1)-y.max(axis=1)
        hi = x.max(axis=1)-y.min(axis=1)
        speed = axis[:,2]
        flat = speed==0
        high[flat & ((lo>0)|(hi<0))] = -np.inf
        divisor = np.where(flat,1.,speed)
        u,v = lo/divisor,hi/divisor
        np.maximum(low,np.minimum(u,v),out=low,where=~flat)
        np.minimum(high,np.maximum(u,v),out=high,where=~flat)
    clip(na)
    clip(nb)
    for i in range(3):
        clip(np.cross(na,ea[:,i]))
        clip(np.cross(nb,eb[:,i]))
        for j in range(3):
            clip(np.cross(ea[:,i],eb[:,j]))
    return low,high


def sweep(fixed,moving,sign,travel,gap=0.):
    if sign not in (-1,1) or not np.isfinite([travel,gap]).all() or travel<=0 or gap<0:
        raise ValueError("Invalid withdrawal direction, travel or clearance.")
    for mesh in (fixed,moving):
        if mesh.ndim!=3 or mesh.shape[1:]!=(3,3) or not len(mesh) or not np.isfinite(mesh).all():
            raise ValueError("Invalid withdrawal mesh.")
    fixed,moving = (tri*[1.,1.,float(sign)] for tri in (fixed,moving))
    count = hits = 0
    # Probe a short reverse stroke even when no minimum gap is requested.
    # Retain the requested interval separately so this never turns a clear
    # withdrawal into a HOLD. Work in positive travel for either half.
    probe = max(.1, float(gap))
    last = -float(gap)
    first = region = earliest = closest = None
    for i,j in candidates(fixed,moving,travel,probe):
        count += len(i)
        if count > 12000000:
            raise ValueError("Too many candidate pairs for withdrawal. Simplify the blade.")
        low,high = contact_interval(fixed[i],moving[j],travel,probe)
        valid = high >= low
        closing = valid & (low <= 0.)
        if closing.any():
            distance = max(0., -float(high[closing].max()))
            if closest is None or distance < closest:
                closest = distance
        forward = valid & (high > 1.e-7)
        if forward.any():
            k = np.argmin(np.where(forward, np.maximum(0.,low), np.inf))
            start = max(0., float(low[k]))
            if earliest is None or start < earliest["travel_mm"]:
                axes = [1.,1.,float(sign)]
                earliest = dict(travel_mm=start, setup_z_mm=sign*start,
                                blade_triangle_mm=(fixed[i[k]]*axes).tolist(),
                                half_triangle_mm=(moving[j[k]]*axes).tolist())
        mask = valid & (high>1.e-7-gap)
        hits += int(mask.sum())
        if mask.any():
            index = np.argmax(np.where(mask,high,-np.inf))
            if high[index]>last:
                last = float(high[index])
                first = max(-float(gap), float(low[index]))
                region = fixed[i[index]]*[1.,1.,float(sign)]
    return dict(direction_z=sign,travel_mm=travel,axial_clearance_mm=gap,
                blade_triangles=len(fixed),half_triangles=len(moving),candidate_pairs=count,
                first_pull_contact=earliest, closing_probe_mm=probe, closing_contact_mm=closest,
                clearance_shortfall_mm=0. if closest is None else max(0., float(gap)-closest),
                flagged_pairs=hits,last_contact_mm=last if hits else None,witness_start_mm=first,
                blade_triangle_mm=region.tolist() if region is not None else None)
