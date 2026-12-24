"""Reusable swashplate geometry and its placement in a helicopter rotor."""
from dataclasses import asdict, dataclass
import math


class PlateFile:
    def geometry_hash(self):
        from .model import fingerprint
        parameters = asdict(self)
        parameters.pop("name")
        return fingerprint({f"swashplate_v{self.version}": parameters})

    def save(self, path, *, overwrite=False):
        from .session import atomic_write, json_bytes
        record = {"type": "Katana.Swashplate", "schema_version": self.version, "units": "mm", "plate": asdict(self)}
        atomic_write(path, json_bytes(record), overwrite=overwrite)

    @classmethod
    def load(cls, path):
        from .session import read_record
        record = read_record(path)
        data = record.pop("plate", None)
        version = record.get("schema_version")
        if (record != {"type": "Katana.Swashplate", "schema_version": version, "units": "mm"}
                or type(version) is not int or version not in (1, 2, 3, 4, 5, 6)):
            raise ValueError("Unsupported Katana swashplate file.")
        plate = plate_from_dict(data)
        if plate.version != version:
            raise ValueError("Swashplate fields do not match this version.")
        return plate


@dataclass(frozen=True)
class Swashplate(PlateFile):
    """Concentric rotating ring, bearing envelope and stationary ring."""
    version = 1
    name: str
    bore_mm: float
    rotating_od_mm: float
    fixed_id_mm: float
    outer_mm: float
    height_mm: float
    pitch_count: int
    pitch_pcd_mm: float
    pitch_hole_mm: float
    pitch_phase_deg: float
    servo_count: int
    servo_pcd_mm: float
    servo_hole_mm: float
    servo_phase_deg: float

    def __post_init__(self):
        from .model import finite
        if (not isinstance(self.name, str) or not self.name.strip()
                or len(self.name) > 80 or not self.name.isprintable()):
            raise ValueError("Give the swashplate a name of up to 80 printable characters.")
        for key, value in vars(self).items():
            if key.endswith("_mm"):
                finite(value, key, .01, 3000)
            elif key.endswith("_deg"):
                finite(value, key, -360, 360)
        if not self.bore_mm < self.rotating_od_mm < self.fixed_id_mm < self.outer_mm:
            raise ValueError("Diameters must increase from bore to rotating OD, fixed ID and outside OD.")
        self._pattern("Pitch", self.pitch_count, self.pitch_pcd_mm, self.pitch_hole_mm,
                      self.bore_mm, self.rotating_od_mm)
        self._pattern("Servo", self.servo_count, self.servo_pcd_mm, self.servo_hole_mm,
                      self.fixed_id_mm, self.outer_mm)

    @staticmethod
    def _pattern(label, count, pcd, hole, inner, outer):
        if type(count) is not int or not 2 <= count <= 8:
            raise ValueError(f"{label} pickup count must be an integer from 2 to 8.")
        if pcd - hole <= inner or pcd + hole >= outer:
            raise ValueError(f"{label} holes must leave material at both ring edges.")
        if pcd * math.sin(math.pi / count) <= hole:
            raise ValueError(f"{label} holes overlap or touch each other.")

    def rings(self, azimuth_deg=0):
        """Each ring carries its inner/outer diameters and (x, y, diameter) cuts."""
        def pattern(count, pcd, diameter, phase):
            angles = (math.radians(phase + i * 360 / count) for i in range(count))
            return tuple((-pcd / 2 * math.sin(a), pcd / 2 * math.cos(a), diameter) for a in angles)

        return (
            (self.bore_mm, self.rotating_od_mm,
             pattern(self.pitch_count, self.pitch_pcd_mm, self.pitch_hole_mm,
                     self.pitch_phase_deg + azimuth_deg)),
            (self.rotating_od_mm, self.fixed_id_mm, ()),
            (self.fixed_id_mm, self.outer_mm,
             pattern(self.servo_count, self.servo_pcd_mm, self.servo_hole_mm, self.servo_phase_deg)),
        )


@dataclass(frozen=True)
class LinkedPlate(PlateFile):
    """Static linked head. Dimensions and poses are in mm and degrees."""
    version = 2
    pitch_count = servo_count = 3
    name: str
    bore_mm: float
    mast_mm: float
    mast_length_mm: float
    gimbal_mm: float
    outer_mm: float
    spacing_mm: float
    ball_mm: float
    pitch_pcd_mm: float
    servo_pcd_mm: float
    pitch_phase_deg: float
    servo_phase_deg: float
    upper_link_mm: float
    lower_link_mm: float

    @property
    def height_mm(self):
        return self.spacing_mm + 4

    @property
    def suggested_drop(self):
        return self.spacing_mm / 2 + self.upper_link_mm + 11

    def __post_init__(self):
        from .model import finite
        if (not isinstance(self.name, str) or not self.name.strip()
                or len(self.name) > 80 or not self.name.isprintable()):
            raise ValueError("Give the swashplate a name of up to 80 printable characters.")
        for key, value in vars(self).items():
            if key.endswith("_deg"):
                finite(value, key, -360, 360)
            elif key.endswith("_mm"):
                finite(value, key, .01, 3000)
        if not 3 <= self.mast_mm < self.bore_mm < self.gimbal_mm - 8:
            raise ValueError("Leave clearance between mast and bore and material around the gimbal bore.")
        if not 21 <= self.gimbal_mm <= 26 or not self.gimbal_mm + 5 <= self.outer_mm <= 34:
            raise ValueError("Use a 21-26 mm gimbal and an outside diameter 5 mm larger or more, up to 34 mm.")
        if not 12 <= self.spacing_mm <= 15 or not 5 <= self.ball_mm <= 6:
            raise ValueError("Use 12-15 mm plate spacing and 5-6 mm pickup balls for this head.")
        if min(self.pitch_pcd_mm, self.servo_pcd_mm) < self.outer_mm + 20:
            raise ValueError("Leave at least 10 mm radial space for the pickup arms.")
        if not 32 <= self.upper_link_mm <= 55 or self.lower_link_mm < 12:
            raise ValueError("Use 32-55 mm upper links and lower links of at least 12 mm.")
        self.check_mast(self.suggested_drop)

    def check_mast(self, drop):
        if self.mast_length_mm < drop + self.spacing_mm / 2 + self.lower_link_mm + 10:
            raise ValueError("Lengthen the mast to reach below the lower link eyes.")


@dataclass(frozen=True)
class GuidedPlate(LinkedPlate):
    """Static display base with three lower pickups and a two-post guide."""
    version = 3
    base_thickness_mm: float
    guide_gap_mm: float

    def __post_init__(self):
        from .model import finite
        super().__post_init__()
        finite(self.base_thickness_mm, "Base thickness", 3, 12)
        finite(self.guide_gap_mm, "Guide gap per side", .05, 1.5)


@dataclass(frozen=True)
class TwoBladeHead(GuidedPlate):
    """Opposed pitch links and three stationary servo envelopes at neutral."""
    version = 4
    pitch_count = 2
    servo_height_mm: float
    servo_arm_mm: float

    def __post_init__(self):
        from .model import finite
        super().__post_init__()
        finite(self.servo_height_mm, "Servo case height", 14, 36)
        finite(self.servo_arm_mm, "Servo arm length", 10, 22)


@dataclass(frozen=True)
class CyclicHead(TwoBladeHead):
    """Neutral three-servo linkage with horizontal output shafts."""
    version = 5
    servo_width_mm: float
    servo_depth_mm: float
    rod_diameter_mm: float

    def __post_init__(self):
        from .model import finite
        super().__post_init__()
        finite(self.servo_height_mm, "Cyclic servo height", 22, 36)
        finite(self.servo_width_mm, "Cyclic servo width", 16, 24)
        finite(self.servo_depth_mm, "Cyclic servo depth", 16, 32)
        finite(self.rod_diameter_mm, "Link rod diameter", 1.8, 3)
        if self.outer_mm - self.gimbal_mm < 9:
            raise ValueError("Leave at least 9 mm of diameter for the bearing and retaining rim.")
        if self.lower_link_mm < 24:
            raise ValueError("Use lower links of at least 24 mm for the servo horns.")
        if self.mast_mm > 10:
            raise ValueError("Use a mast up to 10 mm with the cyclic drive collar.")
        if self.bore_mm >= self.mast_mm + 8:
            raise ValueError("The gimbal bore must fit inside the mast support bearing.")

    def check_mast(self, drop):
        super().check_mast(drop)
        # Allow the shaft to reach through the support deck at neutral.
        deck_drop = drop + self.spacing_mm/2 + self.lower_link_mm + self.servo_height_mm - 8
        if self.mast_length_mm < 6 + deck_drop + self.base_thickness_mm:
            raise ValueError("Lengthen the mast to reach the servo support deck.")


@dataclass(frozen=True)
class TailSlider(PlateFile):
    """Collective-only slider with a single stationary control eye."""
    version = 6
    blade_counts = tuple(range(2, 9))
    name: str = "Tail pitch slider"
    pitch_count: int = 2
    shaft_mm: float = 5
    bore_mm: float = 5.4
    sleeve_od_mm: float = 9
    outer_mm: float = 18
    height_mm: float = 5
    pitch_pcd_mm: float = 30
    pitch_phase_deg: float | None = None
    input_radius_mm: float = 15
    input_phase_deg: float = 90

    @classmethod
    def standard_phase(cls, count):
        """Keep the original phase until the pickup would pass halfway to the next grip."""
        if type(count) is not int or count not in cls.blade_counts:
            raise ValueError("Use 2 to 8 tail rotor blades.")
        return max(-40, -180 / count)

    def __post_init__(self):
        from .model import finite
        if not isinstance(self.name, str) or not self.name.strip() or len(self.name) > 80 or not self.name.isprintable():
            raise ValueError("Give the slider a name of up to 80 printable characters.")
        phase = self.standard_phase(self.pitch_count)
        if self.pitch_phase_deg is None:
            object.__setattr__(self, "pitch_phase_deg", phase)
        for key, value in vars(self).items():
            if key.endswith("_mm"):
                finite(value, key, .1, 500)
            elif key.endswith("_deg"):
                finite(value, key, -360, 360)
        if not self.shaft_mm < self.bore_mm <= self.sleeve_od_mm - 2:
            raise ValueError("Clear the shaft and leave at least 1 mm of sleeve wall.")
        if self.outer_mm < self.sleeve_od_mm + 6 or self.height_mm < 4:
            raise ValueError("Allow 3 mm radially for bearing and collar and at least 4 mm of height.")
        if self.input_radius_mm < self.outer_mm / 2 + 4:
            raise ValueError("Move the control eye at least 4 mm beyond the collar.")
        if self.pitch_pcd_mm < self.outer_mm + 8:
            raise ValueError("Move the pitch links at least 4 mm beyond the collar.")

    def validate_mount(self, project, drop):
        h = project.hardware
        if not h or h.shaft_bore_mm <= self.shaft_mm:
            raise ValueError("Use grip hardware with a shaft bore larger than the tail shaft.")
        if project.root_offset_mm < project.hub_radius_mm + 5:
            raise ValueError("Leave 5 mm between the hub and blade root for the pitch horn.")
        if self.link_length(project, drop) < 6:
            raise ValueError("Increase slider drop to allow at least 6 mm between pitch link eyes.")

    def link_length(self, project, drop):
        h = project.hardware
        depth = h.grip_gap_mm / 2 + h.plate_thickness_mm
        return drop - self.height_mm / 2 - 3 - max(depth, project.hub_thickness_mm / 2) - 5


def plate_from_dict(data):
    if isinstance(data, dict):
        for kind in (Swashplate, LinkedPlate, GuidedPlate, TwoBladeHead, CyclicHead, TailSlider):
            if set(data) == set(kind.__dataclass_fields__):
                return kind(**data)
    raise ValueError("Unsupported swashplate fields.")


# Measured reference diameters, link lengths and estimated neutral placement.
THREE_BLADE = LinkedPlate(
    name="Three-blade linked head", bore_mm=7.3, mast_mm=7, mast_length_mm=118.4,
    gimbal_mm=23.06, outer_mm=30, spacing_mm=13, ball_mm=5.5,
    pitch_pcd_mm=57, servo_pcd_mm=55, pitch_phase_deg=-35, servo_phase_deg=0,
    upper_link_mm=36, lower_link_mm=40.35,
)
GUIDED_HEAD = GuidedPlate(**{**asdict(THREE_BLADE), "name": "Guided three-blade head"},
                          base_thickness_mm=5, guide_gap_mm=.25)
# Photo-inspired proportions, not dimensions measured from the reference.
TWO_BLADE = TwoBladeHead(**{**asdict(GUIDED_HEAD), "name": "Two-blade servo head",
                            "mast_length_mm": 150, "lower_link_mm": 32,
                            "pitch_phase_deg": -42, "servo_phase_deg": 15},
                         servo_height_mm=22, servo_arm_mm=13)
CYCLIC_HEAD = CyclicHead(
    name="Two-blade cyclic head", bore_mm=8.3, mast_mm=8, mast_length_mm=146,
    gimbal_mm=22.5, outer_mm=34, spacing_mm=13, ball_mm=5.5,
    pitch_pcd_mm=60, servo_pcd_mm=58, pitch_phase_deg=-55, servo_phase_deg=0,
    upper_link_mm=36, lower_link_mm=32, base_thickness_mm=4, guide_gap_mm=.25,
    servo_height_mm=32, servo_width_mm=20, servo_depth_mm=21, servo_arm_mm=18,
    rod_diameter_mm=2.5,
)
PRESETS = {p.name: p for p in (CYCLIC_HEAD, TWO_BLADE, THREE_BLADE, GUIDED_HEAD)}


@dataclass(frozen=True)
class SwashplateMount:
    plate: Swashplate | LinkedPlate | TailSlider
    drop_mm: float

    def __post_init__(self):
        from .model import finite
        if not isinstance(self.plate, (Swashplate, LinkedPlate, TailSlider)):
            raise ValueError("Choose a swashplate to mount.")
        finite(self.drop_mm, "Swashplate center drop", .01, 3000)
        if self.drop_mm <= self.plate.height_mm / 2:
            raise ValueError("The top of the swashplate must be below the rotor plane.")

    def validate(self, project):
        if project.family != "rc-heli-blade":
            raise ValueError("Pair a swashplate with a helicopter blade design.")
        if project.blade_count != self.plate.pitch_count:
            raise ValueError("Use one pitch pickup per blade. Edit the counts in Rotor assembly.")
        if isinstance(self.plate, TailSlider):
            return self.plate.validate_mount(project, self.drop_mm)
        if isinstance(self.plate, LinkedPlate):
            p = self.plate
            p.check_mast(self.drop_mm)
            if not project.hardware or project.hardware.shaft_bore_mm <= p.mast_mm:
                raise ValueError("Use hub hardware with a shaft bore larger than the mast.")
            depth = project.hardware.grip_gap_mm / 2 + project.hardware.plate_thickness_mm
            if self.drop_mm < p.spacing_mm / 2 + p.upper_link_mm + depth + 3:
                raise ValueError("Increase center drop to clear the lower grip faces.")
            if isinstance(p, CyclicHead):
                from .cyclic_rotor import validate
                validate(project)
            if project.root_offset_mm < p.pitch_pcd_mm / 2 + 5:
                raise ValueError("Increase root offset to leave room for the pitch horns.")
            return
        if project.hardware and self.plate.bore_mm < project.hardware.shaft_bore_mm:
            raise ValueError("Swashplate bore is smaller than the hub shaft bore.")


def preview_plate(plate, drop_mm=0, azimuth_deg=0, project=None, collective_deg=0):
    """Sample annular faces and through-hole outlines for the interactive viewport."""
    if isinstance(plate, TailSlider):
        from .linked_head import preview
        from .tail_rotor import layout
        return preview(layout(plate, drop_mm, azimuth_deg, project, collective_deg))
    if isinstance(plate, LinkedPlate):
        from .linked_head import layout, preview
        return preview(layout(plate, drop_mm, azimuth_deg, project, collective_deg))
    vertices, edges, faces = [], [], []
    low = -drop_mm - plate.height_mm / 2
    high = -drop_mm + plate.height_mm / 2

    def wall(x, y, diameter, n):
        base = len(vertices)
        for z in (low, high):
            start = len(vertices)
            for i in range(n):
                angle = 2 * math.pi * i / n
                vertices.append((x + diameter / 2 * math.cos(angle),
                                 y + diameter / 2 * math.sin(angle), z))
                edges.append((start + i, start + (i + 1) % n))
        for i in range(0, n, n // 4):
            edges.append((base + i, base + n + i))
        return base

    n = 128
    inner = wall(0, 0, plate.bore_mm, n)
    for _, diameter, holes in plate.rings(azimuth_deg):
        outer = wall(0, 0, diameter, n)
        for i in range(n):
            j = (i + 1) % n
            faces.extend(((inner + i, inner + j, outer + j, outer + i),
                          (inner + n + j, inner + n + i, outer + n + i, outer + n + j),
                          (outer + i, outer + j, outer + n + j, outer + n + i)))
            if inner == 0:
                faces.append((j, i, n + i, n + j))
        for x, y, hole in holes:
            wall(x, y, hole, 48)
        inner = outer
    return vertices, edges, faces


def build_plate(gmsh, plate, drop_mm=0, azimuth_deg=0, project=None, collective_deg=0):
    """Three separate concentric bodies with boolean through cuts."""
    if isinstance(plate, TailSlider):
        from .linked_head import build
        from .tail_rotor import layout
        return build(gmsh, layout(plate, drop_mm, azimuth_deg, project, collective_deg))
    if isinstance(plate, LinkedPlate):
        from .linked_head import layout, build
        return build(gmsh, layout(plate, drop_mm, azimuth_deg, project, collective_deg))
    occ = gmsh.model.occ
    bottom = -drop_mm - plate.height_mm / 2

    def cylinder(x, y, diameter, margin=0):
        return (3, occ.addCylinder(x, y, bottom - margin, 0, 0,
                                   plate.height_mm + 2 * margin, diameter / 2))

    bodies = []
    for inner, outer, holes in plate.rings(azimuth_deg):
        tools = [cylinder(0, 0, inner, 1)]
        tools.extend(cylinder(x, y, diameter, 1) for x, y, diameter in holes)
        result, _ = occ.cut([cylinder(0, 0, outer)], tools)
        if len(result) != 1 or result[0][0] != 3:
            raise ValueError("Swashplate cuts must leave one solid per ring.")
        bodies.extend(result)
    occ.synchronize()
    return bodies
