"""Reproducible civilian reference solids. No analysis or flight qualification."""
import argparse
from dataclasses import asdict, dataclass
import json
import math
from pathlib import Path
import tempfile

from katana_units import UNITS, to_mm

SCHEMA_VERSION = 2
FAMILIES = ("rc-heli-blade", "fpv-tri-blade")


@dataclass(frozen=True)
class Project:
    preset: str
    span_mm: float
    chord_mm: float
    thickness_mm: float
    display_units: str = "mm"

    def __post_init__(self):
        if self.display_units not in UNITS:
            raise ValueError("Use mm or in.")
        if self.preset not in FAMILIES:
            raise ValueError("Unknown civilian reference preset.")
        ranges = ((250, 360), (22, 38), (3, 6)) if self.preset == FAMILIES[0] else (
            (59, 70), (9, 16), (1.5, 3.5)
        )
        for value, (low, high) in zip(
            (self.span_mm, self.chord_mm, self.thickness_mm), ranges
        ):
            if type(value) not in (int, float) or not low <= value <= high:
                raise ValueError(f"Dimension must be a finite number in [{low}, {high}] mm.")

    @classmethod
    def default(cls, name):
        if name == FAMILIES[0]:
            return cls(name, 325, 32, 4.7)
        if name == FAMILIES[1]:
            return cls(name, 64.75, 13, 2.2)
        raise ValueError("Unknown preset.")

    def save(self, path):
        _write_new(
            path, (json.dumps({"schema_version": SCHEMA_VERSION, "units": "mm",
                               **asdict(self)}, indent=2) + "\n").encode()
        )

    @classmethod
    def load(cls, path):
        with Path(path).open("rb") as handle:
            data = handle.read(4097)
        if len(data) > 4096:
            raise ValueError("CAD project exceeds 4 KiB.")
        fields = {"schema_version", "units", "preset", "span_mm", "chord_mm", "thickness_mm"}
        record = json.loads(data)
        if (not isinstance(record, dict) or type(record.get("schema_version")) is not int
                or record.get("units") != "mm"):
            raise ValueError("Unsupported Katana CAD project schema or units.")
        version = record["schema_version"]
        if version == SCHEMA_VERSION:
            fields.add("display_units")
        if version not in (1, SCHEMA_VERSION) or record.keys() != fields:
            raise ValueError("Unsupported Katana CAD project schema or units.")
        return cls(**{key: record[key] for key in fields - {"schema_version", "units"}})


def _write_new(path, payload):
    with Path(path).open("xb") as handle:
        handle.write(payload)


def _section(occ, span, chord, thickness, angle_deg):
    curve = occ.addEllipse(0, span, 0, chord / 2, thickness / 2,
                           zAxis=[0, -1, 0], xAxis=[1, 0, 0])
    if angle_deg:
        occ.rotate([(1, curve)], 0, span, 0, 0, 1, 0, math.radians(angle_deg))
    return occ.addWire([curve], checkClosed=True)


def _loft(occ, project, stations):
    wires = [_section(occ, y, project.chord_mm * c, project.thickness_mm * t, angle)
             for y, c, t, angle in stations]
    solid = occ.addThruSections(wires, makeSolid=True, makeRuled=True)
    if len(solid) != 1 or solid[0][0] != 3:
        raise RuntimeError("Section loft did not form one CAD solid.")
    return solid


def _solid(occ, project):
    span = project.span_mm
    if project.preset == FAMILIES[0]:
        solid = _loft(occ, project, [
            (0, 0.50, 1.0, 0), (16, 0.65, 1.0, 0), (42, 1.0, 1.0, 0),
            (span * 0.89, 0.91, 0.80, 0), (span, 0.20, 0.38, 0),
        ])
        bore = occ.addCylinder(0, 8, -5, 0, 0, 10, 1.5)
    else:
        blade = _loft(occ, project, [
            (4, 0.55, 1.0, 0), (11, 0.72, 1.0, 18), (span * 0.47, 1.0, 0.80, 12),
            (span * 0.81, 0.78, 0.55, 8), (span, 0.14, 0.28, 4),
        ])
        copies = []
        for angle in (2 * math.pi / 3, 4 * math.pi / 3):
            copy = occ.copy(blade)
            occ.rotate(copy, 0, 0, 0, 0, 0, 1, angle)
            copies.extend(copy)
        hub = occ.addCylinder(0, 0, -3, 0, 0, 6, 8)
        solid, _ = occ.fuse([(3, hub)], blade + copies)
        bore = occ.addCylinder(0, 0, -5, 0, 0, 10, 2.5)
    solid, _ = occ.cut(solid, [(3, bore)])
    if len(solid) != 1 or solid[0][0] != 3:
        raise RuntimeError("Finished geometry did not form one CAD solid.")
    return solid[0]


def export_step(project, output):
    """Write a STEP solid from explicitly versioned parameters."""
    output = Path(output)
    if output.suffix.lower() not in (".step", ".stp"):
        raise ValueError("Use a .step or .stp output.")
    if output.exists():
        raise FileExistsError(f"Output already exists: {output}")
    try:
        import gmsh
    except (ImportError, OSError) as exc:
        raise RuntimeError(f"Gmsh could not load: {exc}") from exc
    with tempfile.TemporaryDirectory(prefix="katana-cad-") as folder:
        staged = Path(folder) / "reference.step"
        gmsh.initialize([], readConfigFiles=False)
        try:
            gmsh.option.setNumber("General.Terminal", 0)
            gmsh.model.add(project.preset)
            occ = gmsh.model.occ
            solid = _solid(occ, project)
            occ.synchronize()
            if gmsh.model.getEntities(3) != [solid]:
                raise RuntimeError("The CAD model contains unexpected solid bodies.")
            volume = occ.getMass(*solid)
            if not math.isfinite(volume) or volume <= 0:
                raise RuntimeError("The finished solid has no positive finite volume.")
            gmsh.write(str(staged))
        finally:
            gmsh.finalize()
        _write_new(output, staged.read_bytes())
    return volume


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--preset", choices=FAMILIES)
    source.add_argument("--open-project", type=Path)
    parser.add_argument("--units", choices=UNITS, help="dimension input units; defaults to project preference or mm")
    parser.add_argument("--span", help="blade span or prop tip-station radius")
    parser.add_argument("--chord", help="reference chord")
    parser.add_argument("--thickness", help="reference thickness")
    parser.add_argument("--save-project", type=Path)
    parser.add_argument("--step", type=Path)
    args = parser.parse_args()
    if not args.save_project and not args.step:
        parser.error("Specify --save-project or --step.")
    try:
        base = Project.load(args.open_project) if args.open_project else Project.default(args.preset)
        unit = args.units or base.display_units
        project = Project(base.preset, *(
            getattr(base, f"{key}_mm") if getattr(args, key) is None else to_mm(getattr(args, key), unit)
            for key in ("span", "chord", "thickness")
        ), display_units=unit)
        if args.save_project:
            project.save(args.save_project)
            print(f"Saved CAD parameters: {args.save_project}")
        if args.step:
            volume = export_step(project, args.step)
            print(f"Wrote one reference solid ({volume:.6g} mm^3): {args.step}")
    except (ValueError, OSError, RuntimeError) as exc:
        parser.exit(1, f"Katana CAD stopped: {exc}\n")


if __name__ == "__main__":
    main()

