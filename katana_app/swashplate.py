"""Reusable swashplate geometry and its placement in a helicopter rotor."""
from dataclasses import asdict, dataclass
import math


@dataclass(frozen=True)
class Swashplate:
    """Concentric rotating ring, bearing envelope and stationary ring."""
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

    def geometry_hash(self):
        from .model import fingerprint
        parameters = asdict(self)
        parameters.pop("name")
        return fingerprint({"swashplate_v1": parameters})

    def save(self, path, *, overwrite=False):
        from .session import atomic_write, json_bytes
        record = {"type": "Katana.Swashplate", "schema_version": 1, "units": "mm", "plate": asdict(self)}
        atomic_write(path, json_bytes(record), overwrite=overwrite)

    @classmethod
    def load(cls, path):
        from .session import read_record
        record = read_record(path)
        data = record.pop("plate", None)
        if (record != {"type": "Katana.Swashplate", "schema_version": 1, "units": "mm"}
                or type(record["schema_version"]) is not int or not isinstance(data, dict)):
            raise ValueError("Unsupported Katana swashplate file.")
        try:
            return cls(**data)
        except TypeError as exc:
            raise ValueError("Swashplate fields do not match this version.") from exc


# Named designs use the same validation and editor as custom components.
PRESETS: dict[str, Swashplate] = {}


@dataclass(frozen=True)
class SwashplateMount:
    plate: Swashplate
    drop_mm: float

    def __post_init__(self):
        from .model import finite
        if not isinstance(self.plate, Swashplate):
            raise ValueError("Choose a swashplate to mount.")
        finite(self.drop_mm, "Swashplate center drop", .01, 3000)
        if self.drop_mm <= self.plate.height_mm / 2:
            raise ValueError("The top of the swashplate must be below the rotor plane.")

    def validate(self, project):
        if project.family != "rc-heli-blade":
            raise ValueError("Pair a swashplate with a helicopter blade design.")
        if project.blade_count != self.plate.pitch_count:
            raise ValueError("Use one pitch pickup per blade. Edit the counts in Rotor assembly.")
        if project.hardware and self.plate.bore_mm < project.hardware.shaft_bore_mm:
            raise ValueError("Swashplate bore is smaller than the hub shaft bore.")


def preview_plate(plate, drop_mm=0, azimuth_deg=0):
    """Sample annular faces and through-hole outlines for the interactive viewport."""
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

    n = 64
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
            wall(x, y, hole, 24)
        inner = outer
    return vertices, edges, faces


def build_plate(gmsh, plate, drop_mm=0, azimuth_deg=0):
    """Three separate concentric bodies with boolean through cuts."""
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
