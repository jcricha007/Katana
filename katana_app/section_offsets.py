"""Solve section-normal offsets on an interpolating curve before lofting."""
import numpy as np
from scipy.interpolate import CubicSpline


def offsets(surface, inward, amounts, evidence, diagnostics=None, radius=None, side=None):
    v = inward[0]/np.linalg.norm(inward[0])
    u = surface[0]-surface[-1]
    u -= v*np.dot(u,v)
    u /= np.linalg.norm(u)
    coords = surface[::-1] @ np.column_stack([u,v])
    t = np.arange(len(coords), dtype=float)
    curve = CubicSpline(t, coords)
    target = coords[:,0]
    previous = np.zeros(len(t))
    distance = 0.
    out = []
    for ply, amount in enumerate(amounts, 1):
        if not amount:
            out.append(np.zeros(len(t)))
            continue
        distance += amount
        # Solve x(t) - h*z'(t)/|p'(t)| = x_target for the foot of the normal.
        q = t.copy()
        for _ in range(10):
            dx,dz = curve(q,1).T
            ax,az = curve(q,2).T
            speed = np.maximum(np.hypot(dx,dz), 1.e-12)
            error = curve(q)[:,0]-distance*dz/speed-target
            derivative = dx*(1-distance*(dx*az-dz*ax)/speed**3)
            step = np.divide(error, derivative, out=np.zeros_like(q), where=np.abs(derivative)>1.e-10)
            q = np.clip(q-np.clip(step,-2,2), 0, t[-1])
        dx,dz = curve(q,1).T
        speed = np.maximum(np.hypot(dx,dz), 1.e-12)
        x,z = curve(q).T
        depth = z+distance*dx/speed-coords[:,1]
        good = ((np.abs(x-distance*dz/speed-target) < 1.e-7) &
                (depth-previous >= .95*amount) & (depth-previous <= 2*amount) & (dx>0))
        evidence["normal_samples"] += int(good.sum())
        evidence["fallback_samples"] += int((~good).sum())
        if diagnostics is not None:
            for j in np.flatnonzero(~good[::-1]):
                diagnostics.append((radius, side, ply, int(j), "normal fallback", ""))
        du,dv = curve(t,1).T
        delta = np.where(good, depth-previous, amount/np.clip(du/np.maximum(np.hypot(du,dv),1.e-12),.5,1.))
        previous += delta
        out.append(delta[::-1])
    return out
