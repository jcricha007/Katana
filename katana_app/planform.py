"""One station definition shared by planform editing, CAD and blade analysis."""
from dataclasses import replace
import math


def edge_positions(station):
    """Untwisted LE/TE X coordinates, in mm, about the quarter-chord datum."""
    return station.sweep_mm - .25 * station.chord_mm, station.sweep_mm + .75 * station.chord_mm


def with_edges(station, leading_mm, trailing_mm):
    from .model import finite
    finite(leading_mm, "Leading edge", -3000, 3000)
    finite(trailing_mm, "Trailing edge", -3000, 3000)
    chord = trailing_mm - leading_mm
    if chord <= 0:
        raise ValueError("Trailing edge must be greater than leading edge in the +X chord direction.")
    return replace(station, chord_mm=chord, sweep_mm=leading_mm + .25 * chord)


def _slopes(x, y):
    """Shape-preserving cubic slopes; zero at reversals, no overshoot."""
    h = [b-a for a, b in zip(x, x[1:])]
    d = [(b-a)/step for a, b, step in zip(y, y[1:], h)]
    if len(d) == 1:
        return [d[0], d[0]]
    result = [0.] * len(x)
    for i in range(1, len(x)-1):
        if d[i-1]*d[i] > 0:
            w1, w2 = 2*h[i]+h[i-1], h[i]+2*h[i-1]
            result[i] = (w1+w2)/(w1/d[i-1]+w2/d[i])
    def endpoint(h0, h1, d0, d1):
        slope = ((2*h0+h1)*d0-h0*d1)/(h0+h1)
        if slope*d0 <= 0:
            return 0.
        if d0*d1 < 0 and abs(slope) > abs(3*d0):
            return 3*d0
        return slope
    result[0] = endpoint(h[0], h[1], d[0], d[1])
    result[-1] = endpoint(h[-1], h[-2], d[-1], d[-2])
    return result


def _planform_stations(project):
    """Sample smooth station laws. Linear mode retains the original CAD exactly.

    Smooth refers to the input distributions. The CAD is a ruled loft through
    these samples, not a claim of curvature-continuous B-rep surfaces.
    """
    if getattr(project, "planform_interpolation", "linear") == "linear":
        return project.stations
    from .model import Station
    source = project.stations
    x = [s.radius_fraction for s in source]
    names = ("chord_mm", "thickness_ratio", "twist_deg", "sweep_mm", "dihedral_mm")
    data = {name: [getattr(s, name) for s in source] for name in names}
    slopes = {name: _slopes(x, values) for name, values in data.items()}
    result = []
    for i, (a, b) in enumerate(zip(source, source[1:])):
        result.append(a)
        h = x[i+1]-x[i]
        for k in range(1, project.curve_subdivisions):
            t = k/project.curve_subdivisions
            values = {}
            for name in names:
                y, m = data[name], slopes[name]
                values[name] = ((2*t**3-3*t*t+1)*y[i] + (t**3-2*t*t+t)*h*m[i]
                                + (-2*t**3+3*t*t)*y[i+1] + (t**3-t*t)*h*m[i+1])
            result.append(Station(x[i]+t*h, **values))
    result.append(source[-1])
    return tuple(result)


def tip_radial_offset(project, radius_fraction, chord_fraction):
    """Shear the outer interval into an angled cap without exceeding span."""
    start = project.stations[-2].radius_fraction
    blend = max(0., (radius_fraction-start)/(1-start))
    rake = math.tan(math.radians(project.tip_rake_deg)) * project.stations[-1].chord_mm
    return blend * (rake*(chord_fraction-.5) - abs(rake)*.5)


def effective_stations(project):
    source = _planform_stations(project)
    extra = {f.radius_fraction for f in getattr(project, "airfoil_sections", ())}
    extra = sorted(r for r in extra if source[0].radius_fraction < r < 1 and not any(abs(r-s.radius_fraction)<1e-12 for s in source))
    result = list(source)
    for r in extra:
        a, b = next((a,b) for a,b in zip(source,source[1:]) if a.radius_fraction < r < b.radius_fraction)
        t = (r-a.radius_fraction)/(b.radius_fraction-a.radius_fraction)
        values = {key: getattr(a,key)+t*(getattr(b,key)-getattr(a,key)) for key in ("chord_mm", "thickness_ratio", "twist_deg", "sweep_mm", "dihedral_mm")}
        result.append(replace(a, radius_fraction=r, **values))
    from .tips import apply_tip
    return apply_tip(project, tuple(sorted(result, key=lambda s: s.radius_fraction)))
