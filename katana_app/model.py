"""Canonical, immutable engineering inputs. All CAD lengths are millimeters."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field, replace
import hashlib
import json
import math
from pathlib import Path
from .reference import ReferenceImage
from .tips import TipShape
from .hardware import RotorHardware
from .layup import Ply
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .swashplate import SwashplateMount
from .polars import PolarTable

FAMILIES = ("rc-heli-blade", "fpv-tri-blade")
PRESET_LABELS = {"Helicopter blade": "rc-heli-blade", "FPV tri-blade": "fpv-tri-blade",
                 "Curved swept blade": "curved-swept-blade", "Two-blade propeller": "prop-twin",
                 "Swept quad propeller": "prop-quad"}
PRESETS = tuple(PRESET_LABELS.values())
# Complete assemblies have multiple STEP bodies and are outside the single-solid presets.
PROJECT_PRESETS = {**PRESET_LABELS, "Tail rotor": "tail-rotor"}
GEOMETRY_REVISION = 1


def finite(value, label, low, high):
    if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
        raise ValueError(f"{label} must be a finite number from {low:g} to {high:g}.")
    return float(value)


LOOP_PROFILE_FIELDS = ("return_chord_mm", "outbound_tip_mm", "return_tip_mm",
                       "outbound_ratio", "return_ratio", "loop_flare_mm")


def loop_chords(project, options):
    outbound = options.loop_chord_mm
    returning = project.return_chord_mm or outbound
    return outbound, returning, project.outbound_tip_mm or outbound, project.return_tip_mm or returning


def loop_dimensions(project, options):
    outbound, returning, tip_a, tip_b = loop_chords(project, options)
    gap = options.loop_spacing_mm/2
    half = max(outbound+project.loop_flare_mm, returning+project.loop_flare_mm, tip_a, tip_b)/2
    root = .64*project.hub_radius_mm
    reach = project.loop_bend_mm or gap
    if gap <= 0 or min(gap*gap/reach, reach*reach/gap) <= max(tip_a,tip_b)/2:
        raise ValueError("Adjust bend reach or spacing to keep the arm inside the bend curvature.")
    bend = project.span_mm-reach-max(tip_a, tip_b)/2
    if (half >= gap*.85 or bend <= project.hub_radius_mm or
            math.hypot(root,gap+half) >= project.hub_radius_mm or root <= project.bore_diameter_mm/2 or
            gap+half >= project.hub_radius_mm*math.sin(math.pi/project.blade_count)):
        raise ValueError("Reduce arm spacing or chord, or enlarge the hub to clear adjacent loops.")
    return gap,half,root,bend


def fingerprint(value):
    """Normalize numeric representation so 1 and 1.0 have the same identity."""
    def canonical(item):
        if isinstance(item, dict):
            return {key: canonical(v) for key, v in item.items()}
        if isinstance(item, (tuple, list)):
            return [canonical(v) for v in item]
        if type(item) in (int, float):
            if not math.isfinite(item):
                raise ValueError("Cannot fingerprint a nonfinite number.")
            return float(item) if item != 0 else 0.0
        return item
    return hashlib.sha256(json.dumps(canonical(value), sort_keys=True, separators=(",", ":"),
                                     allow_nan=False).encode()).hexdigest()


@dataclass(frozen=True)
class Airfoil:
    name: str
    coordinates: tuple[tuple[float, float], ...]
    kind: str = "coordinates"

    def __post_init__(self):
        if self.kind not in ("coordinates", "legacy-ellipse"):
            raise ValueError("Unsupported airfoil construction kind.")
        if not isinstance(self.name, str) or not self.name.strip() or len(self.name) > 120:
            raise ValueError("Airfoil name must contain 1 to 120 characters.")
        try:
            points = tuple(tuple(p) for p in self.coordinates)
        except TypeError as exc:
            raise ValueError("Airfoil must contain coordinate pairs.") from exc
        if not 8 <= len(points) <= 512 or any(len(p) != 2 for p in points):
            raise ValueError("Airfoil must contain 8 to 512 coordinate pairs.")
        if points[0] == points[-1]:
            points = points[:-1]
        for x, y in points:
            finite(x, "Airfoil x/chord", 0, 1)
            finite(y, "Airfoil y/chord", -1, 1)
        if max(x for x, _ in points) - min(x for x, _ in points) < .99:
            raise ValueError("Airfoil coordinates must span a normalized unit chord.")
        if max(y for _, y in points) - min(y for _, y in points) < .001:
            raise ValueError("Airfoil must have nonzero thickness.")
        if len(set(points)) != len(points):
            raise ValueError("Airfoil contains repeated vertices.")
        # Reject crossings before they reach the CAD kernel; adjacent edges share vertices.
        def cross(a, b, c):
            return (b[0]-a[0])*(c[1]-a[1]) - (b[1]-a[1])*(c[0]-a[0])
        n = len(points)
        for i in range(n):
            a, b = points[i], points[(i+1) % n]
            for j in range(i+2, n):
                if i == 0 and j == n-1:
                    continue
                c, d = points[j], points[(j+1) % n]
                if cross(a,b,c)*cross(a,b,d) < -1e-18 and cross(c,d,a)*cross(c,d,b) < -1e-18:
                    raise ValueError("Airfoil outline crosses itself.")
        object.__setattr__(self, "coordinates", tuple((float(x), float(y)) for x,y in points))
        if self.kind == "legacy-ellipse":
            expected=tuple((.5+.5*math.cos(2*math.pi*i/80),.5*math.sin(2*math.pi*i/80)) for i in range(80))
            if len(points)!=80 or any(abs(a-b)>1e-12 for point,ref in zip(points,expected) for a,b in zip(point,ref)):
                raise ValueError("Legacy ellipse coordinates must match the original analytic section.")

    @classmethod
    def symmetric(cls):
        # NACA 0012 sampled with cosine spacing and a finite trailing edge.
        upper = []
        for i in range(41):
            x = (1 + math.cos(math.pi*i/40))/2
            y = .6*(.2969*math.sqrt(x)-.126*x-.3516*x*x+.2843*x**3-.1015*x**4)
            upper.append((x, y))
        return cls("NACA 0012 reference", tuple(upper + [(x,-y) for x,y in reversed(upper[:-1])]))

    def to_dict(self):
        return {"name": self.name, "coordinates": [list(p) for p in self.coordinates], "kind": self.kind}


def import_airfoil(path):
    """Import a Selig-order DAT outline, keeping data inside the project."""
    path = Path(path)
    if path.stat().st_size > 128*1024:
        raise ValueError("Airfoil file exceeds 128 KiB.")
    rows = path.read_text(encoding="utf-8-sig").splitlines()
    points, name = [], path.stem
    for index, line in enumerate(rows):
        line = line.strip()
        if not line or line.startswith(("#", "!")):
            continue
        columns = line.replace(",", " ").split()
        try:
            if len(columns) != 2:
                raise ValueError()
            point = tuple(float(v) for v in columns)
        except ValueError as exc:
            if not points and index == 0:
                name = line[:120]
                continue
            raise ValueError(f"Airfoil line {index+1}: expected x/chord and y/chord in Selig order.") from exc
        points.append(point)
    return Airfoil(name, tuple(points))


@dataclass(frozen=True)
class Station:
    radius_fraction: float
    chord_mm: float
    thickness_ratio: float
    twist_deg: float = 0
    sweep_mm: float = 0
    dihedral_mm: float = 0

    def __post_init__(self):
        for key, low, high in (("radius_fraction",0,1),("chord_mm",.1,2000),
                               ("thickness_ratio",.005,.5),("twist_deg",-80,80),
                               ("sweep_mm",-2000,2000),("dihedral_mm",-2000,2000)):
            finite(getattr(self,key), key.replace("_", " "), low, high)

    def to_dict(self):
        return asdict(self)


@dataclass(frozen=True)
class AirfoilSection:
    radius_fraction: float
    airfoil: Airfoil

    def __post_init__(self):
        finite(self.radius_fraction, "Airfoil keyframe r/R", 0, 1)
        if not isinstance(self.airfoil, Airfoil):
            raise ValueError("Invalid spanwise airfoil.")
        from .airfoils import sampled_surfaces
        sampled_surfaces(self.airfoil)


@dataclass(frozen=True)
class OperatingPoint:
    rpm: float = 3000
    collective_deg: float = 0
    density_kg_m3: float = 1.225
    axial_velocity_m_s: float = 0

    def __post_init__(self):
        for key, low, high in (("rpm",1,100000),("collective_deg",-60,60),
                               ("density_kg_m3",.01,20),("axial_velocity_m_s",-300,300)):
            finite(getattr(self,key), key.replace("_", " "), low, high)

    def to_dict(self):
        return asdict(self)


@dataclass(frozen=True)
class Project:
    name: str = "Helicopter blade"
    family: str = "rc-heli-blade"
    span_mm: float = 325
    blade_count: int = 1
    hub_radius_mm: float = 8
    hub_thickness_mm: float = 6
    bore_diameter_mm: float = 3
    root_bore_offset_mm: float = 8
    display_units: str = "mm"
    stations: tuple[Station, ...] = field(default_factory=lambda: (
        Station(0,16,4.7/16), Station(16/325,20.8,4.7/20.8), Station(42/325,32,4.7/32),
        Station(.89,29.12,3.76/29.12), Station(1,6.4,1.786/6.4)))
    airfoil: Airfoil = field(default_factory=Airfoil.symmetric)
    planform_interpolation: str = "linear"
    curve_subdivisions: int = 4
    tip_rake_deg: float = 0
    airfoil_sections: tuple[AirfoilSection, ...] = ()
    twist_axis_fraction: float = .25
    root_offset_mm: float = 0
    precone_deg: float = 0
    azimuth_deg: float = 0
    reference_image: ReferenceImage | None = None
    tip_shape: TipShape | None = None
    hardware: RotorHardware | None = None
    polar_data: PolarTable | None = None
    loft_mode: str = "ruled"
    swashplate: SwashplateMount | None = None
    layers: tuple[Ply, ...] = ()
    fill_material: str = ""
    fill_density_kg_m3: float = 0
    root_fillet_mm: float = 0
    tangent_scale: float = 1
    boss_radius_mm: float = 0
    boss_height_mm: float = 0
    bolt_count: int = 0
    bolt_pcd_mm: float = 0
    bolt_diameter_mm: float = 0
    bolt_phase_deg: float = 0
    shoulder_radius_mm: float = 0
    shoulder_style: str = "circular"
    prop_hand: str = "right"
    loop_spacing_mm: float = 0
    loop_chord_mm: float = 0
    return_twist_deg: float = 0
    return_chord_mm: float = 0
    outbound_tip_mm: float = 0
    return_tip_mm: float = 0
    outbound_ratio: float = 0
    return_ratio: float = 0
    loop_flare_mm: float = 0
    loop_bend_mm: float = 0
    loop_profile: str = "ellipse"
    loop_blend_mm: float = 0
    root_tangent: float = 1
    tip_tangent: float = 1

    def __post_init__(self):
        if not isinstance(self.name,str) or not self.name.strip() or len(self.name)>160:
            raise ValueError("Project name must contain 1 to 160 characters.")
        if self.family not in FAMILIES:
            raise ValueError("Unknown blade family.")
        if self.prop_hand not in ("right", "left") or (self.family != "fpv-tri-blade" and self.prop_hand != "right"):
            raise ValueError("Handedness is available for propellers only.")
        if self.display_units not in ("mm","in"):
            raise ValueError("Display units must be mm or in.")
        if type(self.blade_count) is not int or not 1 <= self.blade_count <= 8:
            raise ValueError("Blade count must be an integer from 1 to 8.")
        for key, low, high in (("span_mm",10,3000),("hub_radius_mm",1,500),
                               ("hub_thickness_mm",.5,500),("bore_diameter_mm",.1,500),
                               ("root_bore_offset_mm",.1,500)):
            finite(getattr(self,key),key.replace("_"," "),low,high)
        if self.loft_mode not in ("ruled", "C1", "C2"):
            raise ValueError("Choose ruled, C1 or C2 loft continuity.")
        finite(self.tangent_scale, "Loft tangent scale", 0, 1)
        finite(self.root_tangent, "Local root tangent multiplier", 0, 1)
        finite(self.tip_tangent, "Local tip tangent multiplier", 0, 1)
        if self.loop_profile not in ("ellipse", "airfoil"):
            raise ValueError("Choose ellipse or airfoil for loop sections.")
        finite(self.loop_blend_mm, "Loop hub fillet", 0, 2)
        finite(self.root_fillet_mm, "Root fillet", 0, 20)
        finite(self.shoulder_radius_mm, "Shoulder radius", 0, 100)
        if self.shoulder_style not in ("circular", "quintic", "septic"):
            raise ValueError("Select circular, quintic or septic shoulders.")
        if self.shoulder_radius_mm:
            if self.family != "rc-heli-blade":
                raise ValueError("Shoulder rounds require helicopter blades.")
            if self.shoulder_radius_mm >= self.root_bore_offset_mm-self.bore_diameter_mm/2:
                raise ValueError("Shoulder rounds must stay inboard of the bore.")
        for key in ("boss_radius_mm", "boss_height_mm", "bolt_pcd_mm", "bolt_diameter_mm"):
            finite(getattr(self, key), key, 0, 500)
        finite(self.bolt_phase_deg, "Bolt phase", -360, 360)
        if type(self.bolt_count) is not int or self.bolt_count not in (0, *range(2, 13)):
            raise ValueError("Choose zero or 2 to 12 hub holes.")
        if self.family != "fpv-tri-blade" and any((self.boss_radius_mm, self.boss_height_mm,
                self.bolt_count, self.bolt_pcd_mm, self.bolt_diameter_mm, self.bolt_phase_deg)):
            raise ValueError("Hub boss and bolt pattern apply to propellers only.")
        if self.boss_height_mm or self.boss_radius_mm:
            if not self.bore_diameter_mm/2 < self.boss_radius_mm <= self.hub_radius_mm or not self.boss_height_mm:
                raise ValueError("Give the boss a height and a radius between bore and hub.")
        if self.bolt_count:
            d, pcd = self.bolt_diameter_mm, self.bolt_pcd_mm
            if (d <= 0 or pcd-d <= max(self.bore_diameter_mm, 2*self.boss_radius_mm)
                    or pcd+d >= 2*self.hub_radius_mm or pcd*math.sin(math.pi/self.bolt_count) <= d):
                raise ValueError("Bolt holes must clear the bore, boss, hub rim and each other.")
        elif self.bolt_pcd_mm or self.bolt_diameter_mm or self.bolt_phase_deg:
            raise ValueError("Set a bolt count or clear all bolt dimensions.")
        if self.planform_interpolation not in ("linear", "smooth"):
            raise ValueError("Planform interpolation must be linear or smooth.")
        if type(self.curve_subdivisions) is not int or not 2 <= self.curve_subdivisions <= 8:
            raise ValueError("Curve subdivisions must be an integer from 2 to 8.")
        finite(self.tip_rake_deg, "Tip rake angle", -60, 60)
        finite(self.twist_axis_fraction, "Section twist axis / chord", 0, 1)
        finite(self.root_offset_mm, "Blade root offset", 0, 1000)
        finite(self.precone_deg, "Precone", -30, 30)
        finite(self.azimuth_deg, "Azimuth", -360, 360)
        if self.reference_image is not None and not isinstance(self.reference_image, ReferenceImage):
            raise ValueError("Invalid reference image.")
        if self.polar_data is not None and not isinstance(self.polar_data, PolarTable):
            raise ValueError("Invalid polar table.")
        stations = tuple(self.stations)
        if not 2 <= len(stations) <= 64 or not all(isinstance(s,Station) for s in stations):
            raise ValueError("Use 2 to 64 blade stations.")
        if any(b.radius_fraction <= a.radius_fraction for a,b in zip(stations,stations[1:])):
            raise ValueError("Stations must have increasing radial positions.")
        if not math.isclose(stations[-1].radius_fraction,1,abs_tol=1e-10):
            raise ValueError("The final blade station must be at r/R = 1.")
        tip_setback = abs(math.tan(math.radians(self.tip_rake_deg))) * stations[-1].chord_mm
        if tip_setback >= (1-stations[-2].radius_fraction)*self.span_mm*.9:
            raise ValueError("Tip rake overlaps the preceding control station; reduce rake or move that station inward.")
        if not isinstance(self.airfoil,Airfoil):
            raise ValueError("Project airfoil is invalid.")
        if self.airfoil.kind == "legacy-ellipse" and not self.airfoil_sections and self.tip_rake_deg != 0:
            raise ValueError("Import a coordinate airfoil before adding tip rake to a legacy ellipse.")
        if self.family == "fpv-tri-blade":
            if self.root_offset_mm or self.precone_deg:
                raise ValueError("Root offset and precone currently apply to helicopter blade assemblies only.")
            if self.blade_count < 2:
                raise ValueError("A propeller assembly requires at least two blades.")
            if self.bore_diameter_mm >= 2*self.hub_radius_mm:
                raise ValueError("Hub bore must be smaller than the hub diameter.")
            if self.hub_radius_mm >= self.span_mm:
                raise ValueError("Hub radius must be smaller than the blade tip radius.")
            if stations[0].radius_fraction*self.span_mm >= self.hub_radius_mm:
                raise ValueError("The first blade station must overlap the hub.")
            if abs(stations[0].dihedral_mm) >= self.hub_thickness_mm/2:
                raise ValueError("The blade root must overlap the hub thickness.")
        else:
            if self.blade_count > 1 and self.root_offset_mm < self.hub_radius_mm:
                raise ValueError("Repeated helicopter blades need a root offset at least equal to the hub reference radius.")
            if stations[0].radius_fraction != 0:
                raise ValueError("A helicopter blade must start at r/R = 0.")
            if self.root_bore_offset_mm + self.bore_diameter_mm/2 >= self.span_mm:
                raise ValueError("The root mounting bore must lie inside the blade span.")
        frames = tuple(self.airfoil_sections)
        if len(frames) > 16 or not all(isinstance(f, AirfoilSection) for f in frames):
            raise ValueError("Use at most 16 spanwise airfoil keyframes.")
        if any(b.radius_fraction <= a.radius_fraction for a, b in zip(frames, frames[1:])):
            raise ValueError("Airfoil keyframes must have increasing, unique r/R positions.")
        object.__setattr__(self, "airfoil_sections", frames)
        object.__setattr__(self,"stations",stations)
        from .tips import validate_tip
        validate_tip(self)
        from .hardware import validate_hardware
        validate_hardware(self)
        if self.swashplate is not None:
            from .swashplate import SwashplateMount
            if not isinstance(self.swashplate, SwashplateMount):
                raise ValueError("Invalid swashplate mount.")
            self.swashplate.validate(self)
        from .layup import validate
        if not isinstance(self.layers, (tuple, list)):
            raise ValueError("Layers must be an ordered sequence.")
        object.__setattr__(self, "layers", tuple(self.layers))
        validate(self)
        finite(self.loop_spacing_mm,"Loop arm spacing",0,200)
        finite(self.loop_chord_mm,"Loop chord",0,100)
        finite(self.return_twist_deg,"Return arm twist",-45,45)
        for key in ("return_chord_mm", "outbound_tip_mm", "return_tip_mm"):
            value = finite(getattr(self, key), key.replace("_", " "), 0, 100)
            if 0 < value < .5:
                raise ValueError("Arm chords must be at least 0.5 mm or zero to inherit.")
        for key in ("outbound_ratio", "return_ratio"):
            value = finite(getattr(self, key), key.replace("_", " "), 0, .5)
            if 0 < value < .005:
                raise ValueError("Use a thickness ratio of 0.005 to 0.5 or zero to inherit.")
        finite(self.loop_flare_mm, "Extra chord at the hub", 0, 50)
        finite(self.loop_bend_mm, "Loop bend reach", 0, 200)
        if (self.loop_profile != "ellipse" or self.loop_blend_mm or self.loop_spacing_mm or self.loop_chord_mm or self.return_twist_deg or self.loop_bend_mm or
                any(getattr(self, key) for key in LOOP_PROFILE_FIELDS)):
            if (self.family != "fpv-tri-blade" or self.boss_height_mm or self.bolt_count or
                    self.root_fillet_mm or self.layers or self.fill_material):
                raise ValueError("Loops require a propeller with a plain hub and no material assignments.")
            if self.loop_spacing_mm < 1 or self.loop_chord_mm < .5:
                raise ValueError("Use at least 1 mm spacing and 0.5 mm chord.")
            loop_dimensions(self,self)

    def local_blade(self):
        """One unmounted blade in its root frame. Collective stays in OperatingPoint."""
        if self.family != "rc-heli-blade":
            raise ValueError("Single-blade export requires a helicopter blade or rotor.")
        return replace(self, blade_count=1, hardware=None, swashplate=None,
                       root_offset_mm=0, azimuth_deg=0, precone_deg=0)

    def bolt_centers(self):
        return tuple((-self.bolt_pcd_mm/2*math.sin(a), self.bolt_pcd_mm/2*math.cos(a))
                     for a in (math.radians(self.bolt_phase_deg + i*360/self.bolt_count)
                               for i in range(self.bolt_count)))

    def material_hash(self):
        return fingerprint(dict(layers=[p.record() for p in self.layers],
                                fill=self.fill_material, density_kg_m3=self.fill_density_kg_m3))

    @classmethod
    def default(cls,preset="rc-heli-blade"):
        if preset == "rc-heli-blade":
            return cls()
        if preset == "tail-rotor":
            from .hardware import RotorHardware
            from .swashplate import SwashplateMount, TailSlider
            return cls(name="Tail rotor", span_mm=95, blade_count=2, root_offset_mm=18,
                       hub_radius_mm=7, hub_thickness_mm=8, root_bore_offset_mm=5,
                       hardware=RotorHardware(shaft_bore_mm=5.3, grip_width_mm=10,
                                              grip_gap_mm=4, plate_thickness_mm=2, pin_end_margin_mm=3),
                       swashplate=SwashplateMount(TailSlider(), 30),
                       stations=(Station(0, 11, .26), Station(.10, 12, .24), Station(.24, 22, .13),
                                 Station(.78, 21, .12, -2), Station(.94, 18, .12, -3, 1),
                                 Station(1, 11, .14, -3, 3)))
        if preset == "curved-swept-blade":
            from .airfoils import parametric_airfoil
            # The existing swept-tip study's blade, without assembly placement.
            # Generic dimensions: the reference photograph was not calibrated.
            return cls(name="Curved swept blade", planform_interpolation="smooth",
                       curve_subdivisions=6, tip_rake_deg=-25,
                       stations=(Station(0,16,.24), Station(.05,21,.2),
                                 Station(.13,32,.15,8), Station(.7,31,.13,6),
                                 Station(.88,29,.12,4,4), Station(.96,22,.11,3,15),
                                 Station(1,16,.1,2,27)),
                       airfoil_sections=(AirfoilSection(0,parametric_airfoil(0)),
                                         AirfoilSection(.3,parametric_airfoil(.015)),
                                         AirfoilSection(1,parametric_airfoil(0))))
        if preset in ("prop-twin", "prop-quad"):
            twin = preset == "prop-twin"
            return cls(name="Two-blade propeller" if twin else "Swept quad propeller",
                       family="fpv-tri-blade", blade_count=2 if twin else 4, span_mm=90 if twin else 70,
                       bore_diameter_mm=5, hub_radius_mm=9, hub_thickness_mm=7,
                       stations=(Station(.06, 7, .26), Station(.2, 10, .19, 14),
                                 Station(.5, 14 if twin else 11, .13, 12, 0 if twin else 1.5),
                                 Station(.82, 10, .11, 8, 1 if twin else 4),
                                 Station(1, 4, .12, 4, 2 if twin else 8)))
        if preset != "fpv-tri-blade":
            raise ValueError("Unknown preset.")
        return cls(name="FPV tri-blade",family=preset,span_mm=64.75,blade_count=3,
                   bore_diameter_mm=5,stations=(Station(4/64.75,7.15,2.2/7.15),
                   Station(11/64.75,9.36,2.2/9.36,18),Station(.47,13,1.76/13,12),
                   Station(.81,10.14,1.21/10.14,8),Station(1,1.82,.616/1.82,4)))

    def to_dict(self):
        data=asdict(self)
        # Preserve original geometry hashes and files for fixed hardware.
        if self.hardware and not self.hardware.stop_deg:
            data["hardware"].pop("stop_deg")
        if self.hardware and not self.hardware.travel_fit:
            data["hardware"].pop("travel_fit")
        data["layers"] = [p.record() for p in self.layers]
        data["stations"]=[s.to_dict() for s in self.stations]
        data["airfoil"]=self.airfoil.to_dict()
        return data

    @classmethod
    def from_dict(cls,data):
        if not isinstance(data,dict):
            raise ValueError("Project must be a JSON object.")
        if set(data) != set(cls.__dataclass_fields__):
            raise ValueError("Project fields do not match the supported schema.")
        try:
            values=dict(data)
            values["layers"] = tuple(Ply(**row) for row in values["layers"])
            if values["polar_data"] is not None:
                values["polar_data"] = PolarTable(**values["polar_data"])
            if values["swashplate"] is not None:
                from .swashplate import plate_from_dict, SwashplateMount
                mount = values["swashplate"]
                if not isinstance(mount, dict) or set(mount) != {"plate", "drop_mm"}:
                    raise ValueError("Invalid swashplate mount fields.")
                values["swashplate"] = SwashplateMount(plate_from_dict(mount["plate"]), mount["drop_mm"])
            if values["hardware"] is not None:
                values["hardware"] = RotorHardware(**values["hardware"])
            if values["tip_shape"] is not None:
                values["tip_shape"] = TipShape(**values["tip_shape"])
            if values["reference_image"] is not None:
                values["reference_image"] = ReferenceImage(**values["reference_image"])
            values["stations"]=tuple(Station(**s) for s in values["stations"])
            values["airfoil"]=Airfoil(**values["airfoil"])
            frames = []
            for frame in values["airfoil_sections"]:
                if not isinstance(frame, dict) or set(frame) != {"radius_fraction", "airfoil"}:
                    raise ValueError("Invalid airfoil keyframe fields.")
                frames.append(AirfoilSection(frame["radius_fraction"], Airfoil(**frame["airfoil"])))
            values["airfoil_sections"] = tuple(frames)
            return cls(**values)
        except (TypeError,KeyError) as exc:
            raise ValueError(f"Invalid project fields: {exc}") from exc

    def geometry_hash(self):
        data=self.to_dict()
        data.pop("layers")
        data.pop("fill_material")
        data.pop("fill_density_kg_m3")
        # Conventional profiles remain editable when the operator switches
        # back. Canonicalize their inactive values to the corresponding starter
        # so existing circular starter hashes stay stable.
        if self.loop_spacing_mm:
            base = Project.default({2:"prop-twin",4:"prop-quad"}.get(self.blade_count, "fpv-tri-blade")).to_dict()
            for key in ("airfoil","airfoil_sections","twist_axis_fraction","tip_shape",
                        "planform_interpolation","curve_subdivisions","tip_rake_deg",
                        "loft_mode","tangent_scale","root_tangent","tip_tangent","root_bore_offset_mm"):
                data[key] = base[key]
            for i, station in enumerate(data["stations"]):
                defaults = base["stations"][min(i,len(base["stations"])-1)]
                for key in ("chord_mm", "sweep_mm", "dihedral_mm"):
                    station[key] = defaults[key]
                if self.outbound_ratio and self.return_ratio:
                    station["thickness_ratio"] = defaults["thickness_ratio"]
        if data["loft_mode"] == "ruled":
            data.pop("root_tangent")
            data.pop("tip_tangent")
        for key in (*LOOP_PROFILE_FIELDS, "loop_profile", "loop_blend_mm", "loop_bend_mm", "loop_spacing_mm", "loop_chord_mm", "return_twist_deg", "prop_hand",
                    "shoulder_radius_mm", "shoulder_style", "boss_radius_mm", "boss_height_mm", "bolt_count", "bolt_pcd_mm",
                    "bolt_diameter_mm", "bolt_phase_deg", "root_fillet_mm", "tangent_scale"):
            if data[key] == self.__dataclass_fields__[key].default:
                data.pop(key)
        if not self.shoulder_radius_mm:
            data.pop("shoulder_style", None)
        for key in ("root_tangent", "tip_tangent"):
            if data.get(key) == 1:
                data.pop(key)
        if data["loft_mode"] == "ruled":
            data.pop("loft_mode")
            data.pop("tangent_scale", None)
        data.pop("reference_image")
        data.pop("polar_data")
        if self.swashplate is None:
            data.pop("swashplate")
        else:
            data["swashplate"]["plate"].pop("name")
        if self.hardware is None:
            data.pop("hardware")
        if data['tip_shape'] is None:
            data.pop("tip_shape")
        data.pop("display_units")
        data.pop("name")
        data["airfoil"].pop("name")
        for key, default in (("twist_axis_fraction", .25), ("root_offset_mm", 0), ("precone_deg", 0), ("azimuth_deg", 0)):
            if data[key] == default:
                data.pop(key)
        if not data['airfoil_sections']:
            data.pop("airfoil_sections")
        else:
            for frame in data["airfoil_sections"]:
                frame["airfoil"].pop("name")
        if data["planform_interpolation"] == "linear" and data["tip_rake_deg"] == 0:
            for key in ("planform_interpolation", "curve_subdivisions", "tip_rake_deg"):
                data.pop(key)
        return fingerprint({"construction_revision":GEOMETRY_REVISION,"parameters":data})

    @classmethod
    def from_legacy(cls,data):
        """Migrate v1/v2 input dimensions without discarding reference section shapes."""
        version=data.get("schema_version")
        allowed={"schema_version","units","preset","span_mm","chord_mm","thickness_mm"}
        if version == 2:
            allowed.add("display_units")
        if type(version) is not int or version not in (1,2) or set(data)!=allowed or data.get("units")!="mm":
            raise ValueError("Unsupported legacy project schema.")
        if data["preset"] not in FAMILIES:
            raise ValueError("Unknown legacy preset.")
        base=cls.default(data["preset"])
        span=finite(data["span_mm"],"span",10,3000)
        chord=finite(data["chord_mm"],"chord",.1,2000)
        thick=finite(data["thickness_mm"],"thickness",.05,1000)
        if base.family=="rc-heli-blade":
            raw=[(0,.5,1,0),(16/span,.65,1,0),(42/span,1,1,0),(.89,.91,.8,0),(1,.2,.38,0)]
        else:
            raw=[(4/span,.55,1,0),(11/span,.72,1,18),(.47,1,.8,12),(.81,.78,.55,8),(1,.14,.28,4)]
        stations=tuple(Station(r,chord*c,thick*t/(chord*c),angle) for r,c,t,angle in raw)
        ellipse=Airfoil("Legacy ellipse",tuple((.5+.5*math.cos(2*math.pi*i/80),
                                               .5*math.sin(2*math.pi*i/80)) for i in range(80)),
                        kind="legacy-ellipse")
        # Legacy sections were centered on x=0; new sections use quarter chord.
        stations=tuple(replace(s,sweep_mm=-.25*s.chord_mm*math.cos(math.radians(s.twist_deg)),
                               dihedral_mm=.25*s.chord_mm*math.sin(math.radians(s.twist_deg))) for s in stations)
        return replace(base,span_mm=span,stations=stations,airfoil=ellipse,
                       display_units=data.get("display_units","mm"))
