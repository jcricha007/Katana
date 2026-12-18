"""Ordered blade skins. Material data describes a cured ply, in mm and kg/m³."""
from dataclasses import dataclass, asdict
import math

PROPERTIES = ("source", "revision", "e1_gpa", "e2_gpa", "g12_gpa", "nu12")


@dataclass(frozen=True)
class Ply:
    material: str
    density_kg_m3: float
    thickness_mm: float
    angle_deg: float = 0
    start: float = 0
    end: float = 1
    side: str = "both"
    source: str = ""
    revision: str = ""
    e1_gpa: float | None = None
    e2_gpa: float | None = None
    g12_gpa: float | None = None
    nu12: float | None = None

    kind: str = "skin"

    def record(self):
        data = asdict(self)
        if self.kind == "skin":
            data.pop("kind")
        if not self.source:
            for key in PROPERTIES:
                data.pop(key)
        return data

    def __post_init__(self):
        if self.kind not in ("skin", "adhesive"):
            raise ValueError("Choose skin or adhesive for the layer role.")
        from .model import finite
        if (not isinstance(self.material, str) or not self.material.isprintable() or
                not self.material.strip() or len(self.material) > 80 or
                self.material.lstrip()[0] in "=+-@"):
            raise ValueError("Use a printable material name or grade of up to 80 characters.")
        finite(self.density_kg_m3, "Cured density", 1, 30000)
        finite(self.thickness_mm, "Ply thickness", .001, 100)
        finite(self.angle_deg, "Fiber angle", -90, 90)
        finite(self.start, "Inboard fraction", 0, 1)
        finite(self.end, "Outboard fraction", 0, 1)
        if self.end <= self.start or self.side not in ("both", "upper", "lower"):
            raise ValueError("Select a skin and a positive span interval.")
        for text in (self.source, self.revision):
            if not isinstance(text,str) or (text and (not text.strip() or not text.isprintable()
                    or text.lstrip()[0] in "=+-@" or len(text)>160)):
                raise ValueError("Use printable source and revision identifiers.")
        if bool(self.source) != bool(self.revision):
            raise ValueError("Enter source and revision together.")
        if any(getattr(self,k) is not None for k in PROPERTIES[2:]):
            if not self.source:
                raise ValueError("Record a source and revision for elastic properties.")
            for key in PROPERTIES[2:5]:
                finite(getattr(self,key), key, .000001, 10000.)
            finite(self.nu12,"Major Poisson ratio", -1., 1.)
            if self.nu12**2*self.e2_gpa >= self.e1_gpa:
                raise ValueError("Inconsistent in-plane elastic constants.")


def validate(project):
    from .planform import effective_stations
    from .model import finite
    name = project.fill_material
    if not isinstance(name, str) or (name and (not name.strip() or not name.isprintable()
            or len(name) > 80 or name.lstrip()[0] in "=+-@")):
        raise ValueError("Enter a valid bulk material or core name.")
    finite(project.fill_density_kg_m3, "Bulk density", 1 if name else 0, 30000 if name else 0)
    if len(project.layers) > 64 or not all(isinstance(p, Ply) for p in project.layers):
        raise ValueError("Use at most 64 blade layers.")
    if not project.layers:
        return
    stations = effective_stations(project)
    edges = sorted({r for p in project.layers for r in (p.start, p.end)})
    if edges[0] < stations[0].radius_fraction:
        raise ValueError(f"Start layers at or beyond the first station ({stations[0].radius_fraction:.8g} R).")
    for start, end in zip(edges, edges[1:]):
        stack = sum(p.thickness_mm*(2 if p.side == "both" else 1)
                    for p in project.layers if p.start < end and p.end > start)
        for a, b in zip(stations, stations[1:]):
            left, right = max(start, a.radius_fraction), min(end, b.radius_fraction)
            if right <= left:
                continue
            for r in (left, right):
                t = (r-a.radius_fraction)/(b.radius_fraction-a.radius_fraction)
                height = (1-t)*a.chord_mm*a.thickness_ratio + t*b.chord_mm*b.thickness_ratio
                if stack >= height:
                    raise ValueError(f"Stack of {stack:.3g} mm consumes the section at {r:.4g} R.")


def _triangle(a, b, c):
    x, y, z = (j-i for i,j in zip(a,b))
    u, v, w = (j-i for i,j in zip(a,c))
    return .5*math.hypot(y*w-z*v, z*u-x*w, x*v-y*u)


def schedule(project, *, net_volume=None, preview_index=None):
    """Clip each ruled surface strip to ply drop boundaries, per blade."""
    if project.loop_spacing_mm:
        raise ValueError("Layer schedules are unavailable for closed loops.")
    from .geometry import sample_sections, section_profiles
    from .planform import effective_stations
    stations = effective_stations(project)
    sections = sample_sections(project)
    profile = section_profiles(project)[0][0]
    split = min(range(len(profile)), key=lambda i: profile[i][0])
    if abs(profile[0][0]-profile[-1][0]) >= 1.e-8:
        sections = tuple(row+row[:1] for row in sections)
    rows = []
    vertices, faces, edges = [], [], []
    for index, ply in enumerate(project.layers, 1):
        area = 0.
        for i, (a, b) in enumerate(zip(stations, stations[1:])):
            start, end = max(a.radius_fraction, ply.start), min(b.radius_fraction, ply.end)
            if start >= end:
                continue
            def cut(r):
                t = (r-a.radius_fraction)/(b.radius_fraction-a.radius_fraction)
                return [tuple(x+t*(y-x) for x,y in zip(p,q)) for p,q in zip(sections[i], sections[i+1])]
            inner, outer = cut(start), cut(end)
            for j in range(len(inner)-1):
                if ply.side != "both" and ply.side != ("upper" if j < split else "lower"):
                    continue
                area += _triangle(inner[j], inner[j+1], outer[j+1])
                area += _triangle(inner[j], outer[j+1], outer[j])
                if index-1 == preview_index:
                    k = len(vertices)
                    vertices.extend([inner[j], inner[j+1], outer[j+1], outer[j]])
                    faces.append((k, k+1, k+2, k+3))
                    edges.extend(((k, k+1), (k+2, k+3)))
                    if j % 5 == 0 or j == split:
                        edges.append((k, k+3))
        rows.append(dict(order=index, **asdict(ply), area_mm2=area,
                         mass_g=area*ply.thickness_mm*ply.density_kg_m3*1.e-6))
    if preview_index is not None:
        return vertices, edges, faces
    total = sum(r["mass_g"] for r in rows)
    # Integrate section polygons with the actual station spacings.
    areas = [abs(sum(a[0]*b[2]-b[0]*a[2] for a,b in zip(row, row[1:]+row[:1])))/2
             for row in sections]
    gross = sum((b.radius_fraction-a.radius_fraction)*project.span_mm*(areas[i]+areas[i+1])/2
                for i,(a,b) in enumerate(zip(stations, stations[1:])))
    volume = gross if net_volume is None else net_volume
    remaining = volume - sum(r["area_mm2"]*r["thickness_mm"] for r in rows)
    if remaining < 0:
        raise ValueError("Estimated skin volume exceeds the blade envelope.")
    fill_g = remaining*project.fill_density_kg_m3*1.e-6
    return dict(layers=rows, layup_hash=project.material_hash(),
                mass_per_blade_g=total, all_skins_g=total*project.blade_count,
                fill_material=project.fill_material, fill_density_kg_m3=project.fill_density_kg_m3,
                fill_mass_g=fill_g, blade_mass_g=total+fill_g, all_blades_g=(total+fill_g)*project.blade_count,
                volume_basis="section estimate" if net_volume is None else "finished STEP",
                basis="Outer to inner. Angles from span. Gross ruled skin area, before trimming. "
                      "Fill occupies estimated remaining volume. No hub, overlap, edge closure or adhesive.")


def write_schedule(stage, project, volume):
    import csv
    report = schedule(project, net_volume=volume)
    with (stage/"layers.csv").open("w", encoding="utf8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=["order", *Ply.__dataclass_fields__, "area_mm2", "mass_g"])
        writer.writeheader()
        writer.writerows(report["layers"])
        if project.fill_material:
            writer.writerow(dict(order="fill", material=project.fill_material,
                                 density_kg_m3=project.fill_density_kg_m3, mass_g=report["fill_mass_g"]))
    return report
