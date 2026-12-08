"""Consistent spanwise section topology and explicit camber/thickness blending."""
import math


def parametric_airfoil(camber=.02, camber_position=.4, trailing_edge=.0025):
    """Vertical thickness about a parabolic camber line; not a measured polar."""
    from .model import Airfoil, finite
    finite(camber, "Maximum camber / chord", -.09, .09)
    finite(camber_position, "Camber position / chord", .05, .95)
    finite(trailing_edge, "Reference trailing-edge thickness / chord", .0001, .02)
    upper, lower = [], []
    for i in range(41):
        x = (1+math.cos(math.pi*i/40))/2
        # A 12%-class reference thickness law with specified finite TE closure.
        half = .6*(.2969*math.sqrt(x)-.126*x-.3516*x*x+.2843*x**3-.1036*x**4) + trailing_edge*x/2
        p = camber_position
        yc = camber/p**2*(2*p*x-x*x) if x < p else camber/(1-p)**2*(1-2*p+2*p*x-x*x)
        upper.append((x, yc+half))
        lower.append((x, yc-half))
    return Airfoil(f"Parametric camber {camber:g} at {camber_position:g}; TE {trailing_edge:g}",
                   tuple(upper+list(reversed(lower[:-1]))))


def surfaces(airfoil):
    """Return increasing-X upper/lower polylines; reject ambiguous outlines."""
    points = airfoil.coordinates
    if airfoil.kind != "coordinates":
        raise ValueError("Spanwise blending requires coordinate airfoils.")
    start = max(range(len(points)), key=lambda i: (points[i][0], points[i][1]))
    points = points[start:]+points[:start]
    if points[1][1] < points[-1][1]:
        points = (points[0],)+tuple(reversed(points[1:]))
    leading = min(range(len(points)), key=lambda i: points[i][0])
    upper, lower = tuple(reversed(points[:leading+1])), points[leading:]
    for side in (upper, lower):
        if len(side) < 3 or abs(side[0][0]) > 1e-8 or abs(side[-1][0]-1) > 1e-8:
            raise ValueError("Blended airfoils must have both surfaces spanning x/c=0 to 1.")
        if any(b[0] <= a[0] for a, b in zip(side, side[1:])):
            raise ValueError("Blended airfoil surfaces must increase monotonically in x/c.")
    if upper[-1][1]-lower[-1][1] <= 1e-6:
        raise ValueError("Spanwise blending requires a finite trailing edge on every airfoil.")
    return upper, lower


def _ordinate(side, x):
    for a, b in zip(side, side[1:]):
        if x <= b[0]:
            t = (x-a[0])/(b[0]-a[0])
            return a[1]+t*(b[1]-a[1])
    return side[-1][1]


def sampled_surfaces(airfoil):
    upper, lower = surfaces(airfoil)
    x = [(1+math.cos(math.pi*i/40))/2 for i in range(41)]
    pairs = [(_ordinate(upper, xi), _ordinate(lower, xi)) for xi in x]
    if any(up < low-1e-12 for up, low in pairs):
        raise ValueError("The upper and lower airfoil surfaces cross.")
    return x, pairs


def blended_profiles(project, stations):
    """Linear keyframe blending with independent camber and local t/c scaling.

    Airfoils are clamped outside their first/last keyframes. Every sampled
    section has matching upper/lower curves and a finite trailing-edge seam.
    """
    frames = project.airfoil_sections
    samples = [sampled_surfaces(frame.airfoil)[1] for frame in frames]
    x, _ = sampled_surfaces(frames[0].airfoil)
    profiles = []
    for station in stations:
        r = station.radius_fraction
        if r <= frames[0].radius_fraction:
            pairs = samples[0]
        elif r >= frames[-1].radius_fraction:
            pairs = samples[-1]
        else:
            i = next(i for i in range(len(frames)-1) if frames[i+1].radius_fraction >= r)
            t = (r-frames[i].radius_fraction)/(frames[i+1].radius_fraction-frames[i].radius_fraction)
            pairs = [tuple(a+t*(b-a) for a,b in zip(pa,pb)) for pa,pb in zip(samples[i],samples[i+1])]
        thickness = max(up-low for up, low in pairs)
        if thickness <= 1e-6:
            raise ValueError("Blended airfoil has no usable thickness.")
        scale = station.thickness_ratio/thickness
        upper = [(xi, (up+low)/2+(up-low)/2*scale) for xi,(up,low) in zip(x,pairs)]
        lower = [(xi, (up+low)/2-(up-low)/2*scale) for xi,(up,low) in zip(x,pairs)]
        profiles.append(tuple(upper+list(reversed(lower[:-1]))))
    return tuple(profiles)
