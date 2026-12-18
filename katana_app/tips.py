"""Finite, loftable rounded and custom tip terminations."""
import csv
from dataclasses import dataclass, replace
import math
from pathlib import Path


@dataclass(frozen=True)
class TipShape:
    mode: str = "rounded"
    length_mm: float = 10
    end_scale: float = .02
    samples: int = 12
    custom_points: tuple[tuple[float, float, float], ...] = ()

    def __post_init__(self):
        from .model import finite
        if self.mode not in ("rounded", "custom", "smooth"):
            raise ValueError("Tip mode must be rounded, smooth or custom.")
        finite(self.length_mm, "Tip length", .01, 1000)
        finite(self.end_scale, "Closing chord scale", .005, .5)
        if type(self.samples) is not int or not 4 <= self.samples <= 32:
            raise ValueError("Tip samples must be an integer from 4 to 32.")
        points = tuple(tuple(p) for p in self.custom_points)
        if self.mode != "custom" and points:
            raise ValueError("Only custom tips use custom rows.")
        if self.mode == "custom":
            if not 2 <= len(points) <= 32 or any(len(p)!=3 for p in points):
                raise ValueError("Custom tips require 2–32 rows: fraction, chord_scale, sweep_mm.")
            for u, scale, offset in points:
                finite(u, "Tip fraction", 0, 1)
                finite(scale, "Custom chord scale", .005, 1.5)
                finite(offset, "Custom tip sweep", -1000, 1000)
            if points[0] != (0, 1, 0) or points[-1][0] != 1 or any(b[0]<=a[0] for a,b in zip(points,points[1:])):
                raise ValueError("Custom tip starts with 0,1,0 and ends at fraction 1 with increasing fractions.")
        object.__setattr__(self, "custom_points", points)

    def rows(self):
        if self.mode == "custom":
            return self.custom_points
        if self.mode == "smooth":
            # Quintic taper has zero first and second derivatives at both ends.
            return tuple((u, 1-(1-self.end_scale)*u**3*(10-15*u+6*u*u), 0)
                         for u in (i/self.samples for i in range(self.samples+1)))
        angle = math.acos(self.end_scale)
        return tuple((math.sin(angle*i/self.samples)/math.sin(angle), math.cos(angle*i/self.samples), 0)
                     for i in range(self.samples+1))


def import_tip(path):
    path = Path(path)
    if path.stat().st_size > 32*1024:
        raise ValueError("Custom tip CSV exceeds 32 KiB.")
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != ["fraction", "chord_scale", "sweep_mm"]:
            raise ValueError("CSV header must be fraction,chord_scale,sweep_mm (sweep is always mm).")
        points = tuple(tuple(float(row[k]) for k in reader.fieldnames) for row in reader)
    return TipShape(mode="custom", custom_points=points).custom_points


def validate_tip(project):
    tip = project.tip_shape
    if tip is None:
        return
    if not isinstance(tip, TipShape):
        raise ValueError("Invalid tip shape.")
    if project.tip_rake_deg:
        raise ValueError("Set tip rake to zero before using a rounded/custom termination.")
    if tip.length_mm >= (1-project.stations[-2].radius_fraction)*project.span_mm*.9:
        raise ValueError("Tip length must fit within the outer control interval; move the preceding station inward.")
    for _, scale, offset in tip.rows():
        chord = project.stations[-1].chord_mm*scale
        if not .1 <= chord <= 2000:
            raise ValueError("Tip closing chord must remain between 0.1 and 2000 mm; increase closing scale.")


def apply_tip(project, source):
    tip = getattr(project, "tip_shape", None)
    if tip is None:
        return source
    start = project.stations[-2].radius_fraction
    base_radius = 1-tip.length_mm/project.span_mm
    factor = (base_radius-start)/(1-start)
    result = [replace(s, radius_fraction=start+(s.radius_fraction-start)*factor) if s.radius_fraction>start else s for s in source]
    base = result[-1]
    for u, scale, offset in tip.rows()[1:]:
        chord = base.chord_mm*scale
        result.append(replace(base, radius_fraction=base_radius+(1-base_radius)*u, chord_mm=chord,
                              sweep_mm=base.sweep_mm+.25*(base.chord_mm-chord)+offset))
    return tuple(result)
