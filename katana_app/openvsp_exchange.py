"""Optional OpenVSP blade-design handoff; no CAD kernel or solver is launched."""
from __future__ import annotations

import csv
import hashlib
import io
import os
from pathlib import Path
import tempfile

from . import __version__
from .cfd import _publish_directory
from .geometry import FRAME, section_profiles
from .model import OperatingPoint, Project, fingerprint
from .planform import effective_stations
from .pose import cad_pose_hash, pitch_point
from .session import Document, json_bytes


SCHEMA_VERSION = 1
RESULT_TYPE = "katana.openvsp-design-bundle"
SOURCE_REVISION = "db456f703b28991c9fe269a393a297ef12c030aa"
CURVE_COLUMNS = {
    "PROP_CHORD": "chord_over_radius", "PROP_TWIST": "posed_twist_deg",
    "PROP_AXIAL": "axial_over_radius", "PROP_TANGENTIAL": "tangential_over_radius",
}

# This script is original integration code. OpenVSP itself remains optional and
# separately installed/licensed; no third-party implementation is vendored.
_SCRIPT = '''"""Build an editable reference blade with separately installed OpenVSP.

Run in a fresh Python process with OpenVSP's matching Python bindings installed:
    python build_openvsp.py [new-output.vsp3]
Read README.txt and manifest.json before using the generated geometry.
"""
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import sys
import tempfile


def main(output=None):
    folder = Path(__file__).resolve().parent
    target = Path(output).absolute() if output else folder / "blade.vsp3"
    if target.exists() or target.is_symlink():
        raise FileExistsError("Choose a new OpenVSP file: " + str(target))
    if not target.parent.is_dir():
        raise FileNotFoundError("The output parent folder does not exist")
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    if manifest.get("schema_version") != 1 or manifest.get("result_type") != "katana.openvsp-design-bundle":
        raise ValueError("Unsupported KATANA OpenVSP bundle")

    def canonical(item):
        if isinstance(item, dict):
            return {key: canonical(value) for key, value in item.items()}
        if isinstance(item, list):
            return [canonical(value) for value in item]
        if type(item) in (int, float):
            if not math.isfinite(item):
                raise ValueError("Nonfinite bundle metadata")
            return float(item) if item else 0.0
        return item

    identity = canonical({key: value for key, value in manifest.items() if key != "bundle_hash"})
    digest = hashlib.sha256(json.dumps(identity, sort_keys=True, separators=(",", ":"),
                                      allow_nan=False).encode()).hexdigest()
    if digest != manifest.get("bundle_hash"):
        raise ValueError("Bundle manifest changed; export a new bundle from KATANA")
    for item in manifest["artifacts"]:
        path = (folder / item["file"]).resolve()
        if not path.is_relative_to(folder):
            raise ValueError("Artifact path escapes the bundle")
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != item["sha256"]:
            raise ValueError("Bundle artifact changed: " + item["file"])
    with (folder / "blade-stations.csv").open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    try:
        import openvsp as vsp
    except ImportError as exc:
        raise SystemExit("Install OpenVSP and its matching Python bindings separately; "
                         "this bundle does not install or run a solver.") from exc
    errors = vsp.ErrorMgrSingleton.getInstance()

    def check():
        messages = []
        while errors.GetNumTotalErrors():
            messages.append(errors.PopLastError().m_ErrorString)
        if messages:
            raise RuntimeError("OpenVSP: " + "; ".join(messages))

    def close(actual, expected, label):
        if not math.isclose(actual, expected, rel_tol=1e-9, abs_tol=1e-9):
            raise RuntimeError("OpenVSP changed " + label + ": " + str(actual))

    def parameter(container, name, group, value):
        parm = vsp.FindParm(container, name, group)
        check()
        if not parm:
            raise RuntimeError("OpenVSP is missing parameter " + name)
        vsp.SetParmVal(parm, value)
        check()
        close(vsp.GetParmVal(parm), value, name)
        return parm

    # Run this script in its own process: a fresh model prevents unrelated
    # geometry from being included in SET_ALL.
    vsp.ClearVSPModel()
    geom = vsp.AddGeom("PROP")
    vsp.SetGeomName(geom, "KATANA reference blade")
    settings = manifest["openvsp_parameters"]
    parameter_ids = []
    for group, values in settings.items():
        for name, value in values.items():
            parameter_ids.append((parameter(geom, name, group, value), value, name))
    vsp.Update()
    check()
    surf = vsp.GetXSecSurf(geom, 0)
    while vsp.GetNumXSec(surf) > 2:
        vsp.CutXSec(geom, 1)
    vsp.Update()

    def radius(index, value):
        xsec = vsp.GetXSec(surf, index)
        parm = vsp.GetXSecParm(xsec, "RadiusFrac")
        if not parm:
            raise RuntimeError("OpenVSP is missing section RadiusFrac")
        vsp.SetParmVal(parm, value)
        vsp.Update()
        check()
        close(vsp.GetParmVal(parm), value, "section radius")

    radius(0, float(rows[0]["radius_fraction"]))
    radius(1, float(rows[-1]["radius_fraction"]))
    for index, row in enumerate(rows[1:-1], 1):
        vsp.InsertXSec(geom, index - 1, vsp.XS_FILE_AIRFOIL)
        vsp.Update()
        radius(index, float(row["radius_fraction"]))
    for index, row in enumerate(rows):
        vsp.ChangeXSecShape(surf, index, vsp.XS_FILE_AIRFOIL)
        xsec = vsp.GetXSec(surf, index)
        vsp.ReadFileAirfoil(xsec, str(folder / row["airfoil_file"]))
        check()
        if not vsp.GetAirfoilUpperPnts(xsec) or not vsp.GetAirfoilLowerPnts(xsec):
            raise RuntimeError("OpenVSP did not read section " + str(index))
    vsp.Update()
    # File airfoils already carry KATANA's section scaling and camber. Using
    # the receiver's measured base thickness avoids scaling them a second time.
    vsp.ResetPropellerThicknessCurve(geom)
    t = [float(row["radius_fraction"]) for row in rows]
    thick_t = list(vsp.PCurveGetTVec(geom, vsp.PROP_THICK))
    thick_v = list(vsp.PCurveGetValVec(geom, vsp.PROP_THICK))
    if len(thick_t) != len(t) or len(thick_v) != len(t):
        raise RuntimeError("OpenVSP thickness section count changed")
    if any(not math.isfinite(value) or value <= 0 for value in thick_v):
        raise RuntimeError("OpenVSP read invalid airfoil thickness")
    for actual, expected in zip(thick_t, t):
        close(actual, expected, "thickness radius")
    curves = {name: [float(row[column]) for row in rows]
              for name, column in manifest["curve_columns"].items()}
    curves.update({name: [0.0] * len(t)
                   for name in ("PROP_RAKE", "PROP_SKEW", "PROP_SWEEP", "PROP_CLI")})
    curves["PROP_THICK"] = thick_v
    for name, values in curves.items():
        vsp.SetPCurve(geom, getattr(vsp, name), t, values, vsp.LINEAR)
    vsp.Update()
    check()
    for name, values in curves.items():
        curve = getattr(vsp, name)
        for getter, expected in ((vsp.PCurveGetTVec, t), (vsp.PCurveGetValVec, values)):
            actual = list(getter(geom, curve))
            if len(actual) != len(expected):
                raise RuntimeError("OpenVSP changed " + name + " point count")
            for a, b in zip(actual, expected):
                close(a, b, name)
    for parm, value, name in parameter_ids:
        close(vsp.GetParmVal(parm), value, name)
    for index, expected in enumerate(t):
        parm = vsp.GetXSecParm(vsp.GetXSec(surf, index), "RadiusFrac")
        close(vsp.GetParmVal(parm), expected, "final section radius")
    # Same-filesystem, no-replace publication. Failed API calls never publish
    # a partial destination; a file created concurrently is preserved.
    with tempfile.TemporaryDirectory(prefix=".katana-vsp-", dir=target.parent) as temp:
        pending = Path(temp) / "blade.vsp3"
        vsp.WriteVSPFile(str(pending), vsp.SET_ALL)
        check()
        if not pending.is_file() or pending.stat().st_size == 0:
            raise RuntimeError("OpenVSP did not produce a model file")
        with pending.open("rb+") as stream:
            os.fsync(stream.fileno())
        if os.name == "nt":
            os.rename(pending, target)
        else:
            os.link(pending, target)
    print(str(target))
    return target


if __name__ == "__main__":
    if len(sys.argv) > 2:
        raise SystemExit("Usage: python build_openvsp.py [new-output.vsp3]")
    main(sys.argv[1] if len(sys.argv) == 2 else None)
'''


def _limitations(project, rows):
    notes = [
        "Editable reference-blade approximation, not manufacturing CAD or a verified solid. "
        "OpenVSP fits and lofts file airfoils differently from KATANA; inspect the resulting surface.",
        "Only one reference blade is reconstructed, before root offset, precone, azimuth and blade replication. "
        "The complete assembly settings remain in project.katana and manifest.json.",
        "Hub, root mounting bore, grip/hardware, booleans and solid-validity evidence are not exported. "
        "Use KATANA STEP export for manufacturing geometry.",
        "OpenVSP's airfoil normalization/curve fitting and end caps can change section and tip details. "
        "The included DAT coordinates preserve KATANA's sampled profiles.",
        "RPM, density, axial velocity and polar data are retained only as source metadata. No analysis is run.",
    ]
    if project.tip_rake_deg:
        notes.append("Chord-dependent radial tip rake is omitted from OpenVSP geometry; its original angle is retained in project.katana.")
    if project.tip_shape is not None:
        notes.append("Tip-shape chord/sweep/thickness samples are included, but its exact solid loft and end treatment are not reproduced.")
    axial = [row["axial_over_radius"] for row in rows]
    if max(axial) - min(axial) > 1e-12:
        notes.append("Axial displacement varies along this blade. OpenVSP tilts sections using the axial-curve slope; "
                     "KATANA keeps sections in radial planes. This is an additional geometry deviation, including when collective tilts a swept blade.")
    return notes


def export_openvsp_bundle(project: Project, output, operating_point: OperatingPoint | None = None) -> dict:
    """Atomically publish a new optional-OpenVSP reference-blade design bundle.

    Source projects, dimensional CSVs, normalized DAT sections and construction
    script are captured together. The script runs separately with OpenVSP; this
    function neither imports OpenVSP nor calls a solver or CAD kernel.
    """
    if not isinstance(project, Project) or (operating_point is not None and not isinstance(operating_point, OperatingPoint)):
        raise ValueError("Expected a KATANA Project and optional OperatingPoint.")
    if project.loop_spacing_mm:
        raise ValueError("Use STEP for toroidal geometry. OpenVSP requires conventional blades.")
    if project.prop_hand == "left":
        raise ValueError("OpenVSP construction does not support mirrored blades. Use the posed STEP export.")
    point = operating_point if operating_point is not None else OperatingPoint()
    target = Path(output).absolute()
    if target.exists() or target.is_symlink():
        raise FileExistsError(f"Choose a new OpenVSP output folder: {target}")
    if not target.parent.is_dir():
        raise FileNotFoundError(f"The OpenVSP parent folder does not exist: {target.parent}")
    rows, profiles = [], []
    for index, (station, (profile, height)) in enumerate(zip(effective_stations(project), section_profiles(project))):
        center = (station.sweep_mm + (project.twist_axis_fraction - .25) * station.chord_mm,
                  station.radius_fraction * project.span_mm, station.dihedral_mm)
        cx, _cy, cz = pitch_point(project, center, point.collective_deg)
        row = {"section": index, "radius_fraction": station.radius_fraction,
               "radius_mm": station.radius_fraction * project.span_mm,
               "chord_mm": station.chord_mm, "thickness_ratio": station.thickness_ratio,
               "twist_deg": station.twist_deg, "sweep_mm": station.sweep_mm, "dihedral_mm": station.dihedral_mm,
               "posed_twist_deg": station.twist_deg + point.collective_deg,
               "chord_over_radius": station.chord_mm / project.span_mm,
               "axial_over_radius": -cz / project.span_mm, "tangential_over_radius": cx / project.span_mm,
               "airfoil_file": f"airfoils/section-{index:03d}.dat"}
        rows.append(row)
        profiles.append(tuple((x, z * station.thickness_ratio / height) for x, z in profile))
    warnings = _limitations(project, rows)
    manifest = {
        "schema_version": SCHEMA_VERSION, "result_type": RESULT_TYPE,
        "source": {"application": "Katana", "version": __version__},
        "geometry_hash": project.geometry_hash(), "cad_pose_hash": cad_pose_hash(project, point),
        "operating_point": point.to_dict(), "units": {"length": "mm", "angle": "deg", "airfoil": "chord fractions"},
        "coordinate_frame": FRAME, "scope": "one reference blade before assembly placement",
        "native_axis_mapping": "(Xvsp,Yvsp,Zvsp)=(-Zkat,Ykat,Xkat); Y_Rel_Rotation=90 restores KATANA axes",
        "collective": "baked into section twists and centers about KATANA's straight root axis; OpenVSP Feather=0",
        "section_count": len(rows), "curve_columns": CURVE_COLUMNS,
        "openvsp_parameters": {
            "Design": {"Diameter": 2 * project.span_mm, "NumBlade": 1, "UseBeta34Flag": 0,
                       "Feather": 0, "Precone": 0, "Rotate": 0, "ReverseFlag": 0,
                       "CylindricalSectionsFlag": 0, "ConstructXoC": project.twist_axis_fraction,
                       "FeatherAxisXoC": project.twist_axis_fraction, "FeatherOffsetXoC": 0},
            "XForm": {"Y_Rel_Rotation": 90},
            "EndCap": {"CapUMinOption": 1, "CapUMaxOption": 1}},  # FLAT_END_CAP
        "excluded_assembly": {"blade_count": project.blade_count, "root_offset_mm": project.root_offset_mm,
                              "precone_deg": project.precone_deg, "azimuth_deg": project.azimuth_deg,
                              "hardware_present": project.hardware is not None,
                              "swashplate_present": project.swashplate is not None},
        "warnings": warnings, "validation": "Numerical mapping and API-contract tests; no live OpenVSP acceptance recorded by this exporter.",
        "api_reference": {"repository": "https://github.com/OpenVSP/OpenVSP", "source_revision": SOURCE_REVISION,
                          "documentation": "https://openvsp.org/pyapi_docs/latest/"},
    }
    with tempfile.TemporaryDirectory(prefix=".katana-openvsp-", dir=target.parent) as temp:
        staging = Path(temp)
        (staging / "airfoils").mkdir()
        for row, profile in zip(rows, profiles):
            text = f"KATANA section {row['section']} r/R={row['radius_fraction']:.17g}\n"
            text += "".join(f"{x:.17g} {z:.17g}\n" for x, z in profile)
            (staging / row["airfoil_file"]).write_text(text, encoding="utf-8", newline="\n")
        stream = io.StringIO(newline="")
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
        (staging / "blade-stations.csv").write_text(stream.getvalue(), encoding="utf-8", newline="\n")
        (staging / "project.katana").write_bytes(json_bytes(Document(project, point).to_dict()))
        (staging / "build_openvsp.py").write_text(_SCRIPT, encoding="utf-8", newline="\n")
        readme = ("KATANA OpenVSP blade design bundle\n\n"
                  "Run with separately installed OpenVSP and its matching Python bindings:\n"
                  "  python build_openvsp.py [new-output.vsp3]\n\n"
                  "The default output is blade.vsp3 beside this file. Existing output is never replaced.\n"
                  "No solver is installed or run. All lengths are millimeters, including when KATANA displays inches.\n"
                  "DAT files contain the sampled, scaled section profiles; CSV contains original and mapped values.\n"
                  "OpenVSP uses Tangential for chordwise sweep and Axial for negative KATANA Z; Sweep stays zero.\n"
                  "Both construction and feather axes are set to the KATANA section twist fraction.\n\n"
                  "Limitations:\n" + "".join("- " + note + "\n" for note in warnings))
        (staging / "README.txt").write_text(readme, encoding="utf-8", newline="\n")
        manifest["artifacts"] = [{"file": path.relative_to(staging).as_posix(), "bytes": path.stat().st_size,
                                  "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
                                 for path in sorted(staging.rglob("*")) if path.is_file()]
        manifest["bundle_hash"] = fingerprint(manifest)
        (staging / "manifest.json").write_bytes(json_bytes(manifest))
        for path in staging.rglob("*"):
            if path.is_file():
                with path.open("rb+") as handle:
                    os.fsync(handle.fileno())
        _publish_directory(staging, target)
    return {**manifest, "path": str(target), "output": str(target)}
