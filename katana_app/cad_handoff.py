"""Geometry-only nTop data and optional NVIDIA USD BRep conversion handoff.

No external application is launched while exporting. The package contains
checked CAD and explicit section frames rather than a version-specific nTop
notebook. Coordinates and BREP values remain millimetres.
"""
from __future__ import annotations

import csv
import hashlib
import math
from pathlib import Path
import tempfile

from . import __version__
from .cfd import _publish_directory
from .geometry import (FRAME, _KERNEL_LOCK, _initialize, _load_gmsh,
                       _measure_bodies, export_step, expected_solid_count,
                       place_blade_point, sample_sections, section_profiles)
from .model import OperatingPoint, Project, fingerprint
from .planform import effective_stations
from .pose import cad_pose_hash, collective_angle
from .session import Document, json_bytes


NTOP_AIRFOIL_SOURCE = "https://github.com/nTopology/Utilities-community/tree/main/packages/jeffh1505/csv-airfoil-sdf"
NTOP_RAIL_SOURCE = "https://github.com/nTopology/Utilities-community/tree/main/packages/bradrothenberg/two-rail-propeller-studies"
USD_SOURCE = "https://github.com/NVIDIA-Omniverse/usd-brep/tree/main/tools/occt_to_usd"
USD_VALIDATOR_SOURCE = "https://github.com/NVIDIA-Omniverse/usd-brep/tree/main/tools/brep_geometry_validator"


def _digest(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _csv(path, header, rows):
    with Path(path).open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        if header is not None:
            writer.writerow(header)
        for row in rows:
            writer.writerow(format(value, ".17g") if isinstance(value, float) else value for value in row)


def _check_bodies(actual, expected, tolerance):
    if len(actual) != len(expected):
        raise RuntimeError("BREP readback changed the solid count.")
    unmatched = list(actual)
    for source in expected:
        match = next((body for body in unmatched
                      if math.isclose(body["volume_mm3"], source["volume_mm3"], rel_tol=1e-7, abs_tol=1e-6)
                      and all(abs(a-b) <= tolerance for a, b in zip(body["bounds_mm"], source["bounds_mm"]))), None)
        if match is None:
            raise RuntimeError("BREP readback changed an individual solid's volume or bounds.")
        unmatched.remove(match)


def _step_to_brep(step_path, brep_path, step_report, span_mm):
    """Preserve the checked STEP through OCCT's native BREP format, then read it back."""
    gmsh = _load_gmsh()
    with _KERNEL_LOCK:
        _initialize(gmsh)
        try:
            gmsh.model.add("handoff-step")
            gmsh.model.occ.importShapes(str(step_path), highestDimOnly=True)
            gmsh.model.occ.synchronize()
            _, _, _, step_bodies = _measure_bodies(gmsh, gmsh.model.getEntities(3))
            tolerance = max(1e-5, span_mm * 1e-7)
            _check_bodies(step_bodies, step_report["bodies"], tolerance)
            gmsh.write(str(brep_path))
            gmsh.model.add("handoff-brep-readback")
            gmsh.model.occ.importShapes(str(brep_path), highestDimOnly=True)
            gmsh.model.occ.synchronize()
            solids = gmsh.model.getEntities(3)
            volume, bounds, faces, bodies = _measure_bodies(gmsh, solids)
            _check_bodies(bodies, step_bodies, tolerance)
            return {"solid_count": len(solids), "volume_mm3": volume, "bounds_mm": list(bounds),
                    "face_count": faces, "bodies": bodies, "units": "mm",
                    "validation": "Independent BREP readback: closed solids, matching per-body volume and bounds"}
        finally:
            gmsh.finalize()


# This original launcher is shipped with each handoff; it needs Python + pxr and
# the separately built NVIDIA converter, but no Katana installation.
USD_LAUNCHER = r'''"""Explicitly convert this package's checked BREP with NVIDIA's occt_to_usd.

Requires a source-built converter, geometry validator, omniSolid schema plugin,
and Python pxr. Receiver comparison with the source CAD is still required.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile


def sha256_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def convert(converter, validator, output, plugin_path=None):
    bundle = Path(__file__).resolve().parent
    output = Path(output).absolute()
    if output.suffix.lower() not in (".usda", ".usdc"):
        raise ValueError("Choose a .usda or .usdc output.")
    if output.exists() or output.is_symlink():
        raise FileExistsError("Choose a new USD output filename.")
    if not output.parent.is_dir():
        raise FileNotFoundError("The output parent does not exist.")
    executable = Path(converter).resolve(strict=True)
    if not executable.is_file():
        raise ValueError("Provide the full path to the built occt_to_usd executable.")
    checker = Path(validator).resolve(strict=True)
    if not checker.is_file():
        raise ValueError("Provide the full path to brep_geometry_validator.")
    manifest = json.loads((bundle / "manifest.json").read_text(encoding="utf-8"))
    source = bundle / "geometry.brep"
    expected = manifest["files"]["geometry.brep"]["sha256"]
    if sha256_file(source) != expected:
        raise ValueError("BREP checksum differs from the captured export.")
    env = os.environ.copy()
    if plugin_path is not None:
        plugin = Path(plugin_path).resolve(strict=True)
        if not plugin.is_dir():
            raise ValueError("The omniSolid plugin path must be a directory.")
        env["OMNISOLID_PLUGIN_PATH"] = str(plugin)
    if not env.get("OMNISOLID_PLUGIN_PATH"):
        raise ValueError("Set OMNISOLID_PLUGIN_PATH or pass --plugin-path.")
    try:
        from pxr import Usd, UsdGeom
    except ImportError as exc:
        raise RuntimeError("Run with a Python environment containing OpenUSD pxr.") from exc
    with tempfile.TemporaryDirectory(prefix=".katana-usd-", dir=output.parent) as folder:
        staged = Path(folder) / ("geometry" + output.suffix.lower())
        captured_source = Path(folder) / "geometry.brep"
        shutil.copyfile(source, captured_source)
        if sha256_file(captured_source) != expected:
            raise ValueError("BREP changed while capturing the conversion input.")
        result = subprocess.run([str(executable), str(captured_source), str(staged)],
                                cwd=bundle, env=env, check=False, timeout=300,
                                stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        if result.returncode:
            raise RuntimeError("occt_to_usd failed: " + (result.stderr or result.stdout)[-3000:])
        if not staged.is_file() or staged.stat().st_size == 0:
            raise RuntimeError("The converter did not produce a USD file.")
        stage = Usd.Stage.Open(str(staged))
        try:
            if not stage or not any(str(prim.GetTypeName()) == "BrepArray" for prim in stage.Traverse()):
                raise RuntimeError("Converted USD contains no BrepArray geometry.")
            if not UsdGeom.SetStageMetersPerUnit(stage, .001) or not UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z):
                raise RuntimeError("Could not author millimetre/Z-up USD metadata.")
            if not stage.GetRootLayer().Save():
                raise RuntimeError("Could not save USD stage metadata.")
        finally:
            # USDC stages may keep the file mapped on Windows, including when
            # metadata checks fail. Release it before validation or cleanup.
            stage = None
        validation = subprocess.run([str(checker), str(staged), "--level", "2"],
                                    cwd=bundle, env=env, check=False, timeout=300,
                                    stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        if validation.returncode:
            raise RuntimeError("brep_geometry_validator failed: " + (validation.stderr or validation.stdout)[-3000:])
        summaries = re.findall(r"^BREP_GEOMETRY file=.+ breps=(\d+) invalid=(\d+) checksFailed=(\d+)\s*$",
                               validation.stdout, re.MULTILINE)
        if len(summaries) != 1 or int(summaries[0][0]) < 1 or summaries[0][1:] != ("0", "0"):
            raise RuntimeError("Geometry validator returned no clean, nonempty BREP_GEOMETRY summary.")
        if os.name == "nt":
            os.rename(staged, output)
        else:
            os.link(staged, output)
    return {"output": str(output), "geometry_hash": manifest["geometry_hash"],
            "cad_pose_hash": manifest["cad_pose_hash"], "meters_per_unit": .001,
            "source_brep_sha256": expected,
            "up_axis": "Z", "validation": "NVIDIA geometry validator level 2 passed; source-CAD comparison still required",
            "validated_brep_count": int(summaries[0][0]),
            "validator_stdout": validation.stdout[-3000:]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--converter", required=True, help="Full path to occt_to_usd executable")
    parser.add_argument("--validator", required=True, help="Full path to brep_geometry_validator executable")
    parser.add_argument("--output", required=True)
    parser.add_argument("--plugin-path", help="Built omniSolid resources directory")
    args = parser.parse_args()
    print(json.dumps(convert(args.converter, args.validator, args.output, args.plugin_path), indent=2))
'''


def export_cad_handoff_bundle(project, output, operating_point=None):
    """Publish checked CAD, section data and an opt-in USD converter as one new folder."""
    if not isinstance(project, Project):
        raise ValueError("CAD handoff needs an accepted Katana project.")
    if project.loop_spacing_mm:
        raise ValueError("Use STEP for toroidal geometry. Section handoff requires conventional blades.")
    operating = operating_point if operating_point is not None else OperatingPoint()
    if not isinstance(operating, OperatingPoint):
        raise ValueError("CAD handoff needs a valid operating point.")
    target = Path(output).absolute()
    if target.exists() or target.is_symlink():
        raise FileExistsError(f"Choose a new CAD handoff folder: {target}")
    if not target.parent.is_dir():
        raise FileNotFoundError(f"The output parent does not exist: {target.parent}")
    sections = sample_sections(project)
    stations = effective_stations(project)
    profiles = section_profiles(project)
    # Match the CAD kernel's closure decision, which is based on the first
    # normalized profile and shared across all loft wires. Max-X searches lose
    # a finite seam when its endpoints differ by less than the CAD tolerance.
    first_profile = profiles[0][0]
    analytic_ellipse = not project.airfoil_sections and project.airfoil.kind == "legacy-ellipse"
    finite_trailing_edge = not analytic_ellipse and abs(first_profile[0][0] - first_profile[-1][0]) < 1e-8
    closure = "finite_trailing_edge_line" if finite_trailing_edge else (
        "analytic_ellipse" if analytic_ellipse else "lower_spline_to_upper_trailing_edge")
    collective = collective_angle(operating)
    with tempfile.TemporaryDirectory(prefix=".katana-cad-handoff-", dir=target.parent) as folder:
        staging = Path(folder)
        report = export_step(project, staging / "geometry.step", operating_point=operating)
        if (report["geometry_hash"] != project.geometry_hash()
                or report["cad_pose_hash"] != cad_pose_hash(project, operating)
                or report["solid_count"] != expected_solid_count(project)
                or report["units"] != "mm"
                or report["sha256"] != _digest(staging / "geometry.step")):
            raise RuntimeError("CAD report does not match the captured project and STEP bytes.")
        brep_report = _step_to_brep(staging / "geometry.step", staging / "geometry.brep", report, project.span_mm)
        (staging / "project.katana").write_bytes(json_bytes(Document(project, operating).to_dict()))
        for directory in ("sections-local", "profiles-xy", "ntop/sections-local", "ntop/profiles-xy", "ntop/rails"):
            (staging / directory).mkdir(parents=True, exist_ok=True)
        section_records, rails = [], []
        for index, (station, ring, (profile, profile_height)) in enumerate(zip(stations, sections, profiles)):
            section_file = f"sections-local/{index:03d}.csv"
            profile_file = f"profiles-xy/{index:03d}.csv"
            ntop_section_file = "ntop/" + section_file
            ntop_profile_file = "ntop/" + profile_file
            # No repeated closing vertex. Connect last to first to close the finite TE.
            _csv(staging / section_file, ("x_mm", "y_mm", "z_mm"), ring)
            physical_profile = tuple((x*station.chord_mm, y*station.chord_mm*station.thickness_ratio/profile_height, 0)
                                     for x, y in profile)
            _csv(staging / profile_file, ("x_mm", "y_mm", "z_mm"), physical_profile)
            # nTop's Import Points block parses every row as a point, including
            # line 1. Keep its headerless boundary separate from labeled CSVs.
            _csv(staging / ntop_section_file, None, ring)
            _csv(staging / ntop_profile_file, None, physical_profile)
            le = min(range(len(profile)), key=lambda i: profile[i][0])
            te_upper = 0
            te_lower = len(profile) - 1 if finite_trailing_edge else 0
            rails.append((index, station.radius_fraction, *ring[le], *ring[te_upper], *ring[te_lower]))
            section_records.append({"index": index, "radius_fraction": station.radius_fraction,
                                    "point_count": len(ring), "section_file": section_file,
                                    "profile_file": profile_file,
                                    "ntop_section_file": ntop_section_file,
                                    "ntop_profile_file": ntop_profile_file,
                                    "closure": closure,
                                    "leading_edge_index": le, "trailing_edge_upper_index": te_upper,
                                    "trailing_edge_lower_index": te_lower})
        _csv(staging / "rails-local.csv",
             ("section", "radius_fraction", "le_x_mm", "le_y_mm", "le_z_mm",
              "te_upper_x_mm", "te_upper_y_mm", "te_upper_z_mm", "te_lower_x_mm", "te_lower_y_mm", "te_lower_z_mm"), rails)
        for filename, offset in (("leading-edge.csv", 2), ("trailing-edge-upper.csv", 5), ("trailing-edge-lower.csv", 8)):
            _csv(staging / "ntop/rails" / filename, None, (row[offset:offset+3] for row in rails))
        _csv(staging / "sections-assembly.csv", ("blade", "section", "point", "x_mm", "y_mm", "z_mm"),
             ((blade, si, pi, *place_blade_point(project, point, blade, collective))
              for blade in range(project.blade_count) for si, ring in enumerate(sections) for pi, point in enumerate(ring)))
        _csv(staging / "stations.csv", ("radius_fraction", "chord_mm", "thickness_ratio", "twist_deg", "sweep_mm", "dihedral_mm"),
             ((s.radius_fraction, s.chord_mm, s.thickness_ratio, s.twist_deg, s.sweep_mm, s.dihedral_mm) for s in stations))
        (staging / "convert_to_usd.py").write_text(USD_LAUNCHER, encoding="utf-8", newline="\n")
        readme = (
            "KATANA geometry handoff\n\n"
            "All CSV coordinates and native BREP values are millimetres, independent of display units.\n"
            "geometry.step and geometry.brep contain the checked full assembly at captured collective.\n"
            "sections-local/*.csv are authored blade sections with twist/tip shape, before collective and assembly placement.\n"
            "profiles-xy/*.csv contain physical airfoils before twist/offset/rake in XY with Z=0 and leading edge near X=0.\n"
            "For nTop Import Points, use ntop/profiles-xy/*.csv: headerless XYZ in mm; use the origin root point.\n"
            "The labeled CSVs outside ntop/ are engineering tables; nTop Import Points rejects their header row.\n"
            "For a 3D nTop construction, use ntop/sections-local and ntop/rails in the same local frame; do not add twist again.\n"
            "Tip rake can make a section non-planar; a receiving planar-profile loft may require adaptation.\n"
            "sections-assembly.csv includes collective, precone, root offset, azimuth and repeated blades exactly once.\n"
            "CSV sections describe loft inputs; bores, hub joins and hardware exist only in the checked CAD files.\n"
            "Section closure is recorded in manifest.json: finite seams connect last to first; sharp profiles wrap the lower spline to point 0.\n"
            "The upper/lower trailing-edge rails coincide for sharp profiles and analytic legacy ellipses.\n"
            "nTop reconstruction and USD conversion have not been run by this export.\n\n"
            "Optional NVIDIA USD BRep: build occt_to_usd and omniSolid from its source repository.\n"
            "The converter reads geometry.brep, not STEP. It is not included in NVIDIA's release packages.\n"
            "Run convert_to_usd.py with a Python environment containing pxr and explicit paths:\n"
            "python convert_to_usd.py --converter <full-executable-path> --validator <brep_geometry_validator-path> --plugin-path <omniSolid-resources> --output <new-file.usda>\n"
            "The wrapper checks the BREP digest, invokes the converter without a shell, and authors mm/Z-up stage metadata.\n"
            "It requires NVIDIA brep_geometry_validator level 2 success before publishing USD.\n"
            "Compare the result to source CAD; a generic renderer may not support BrepArray.\n\n"
            f"nTop airfoil workflow: {NTOP_AIRFOIL_SOURCE}\n"
            f"nTop rail studies: {NTOP_RAIL_SOURCE}\n"
            f"NVIDIA converter: {USD_SOURCE}\n"
            f"NVIDIA geometry validator: {USD_VALIDATOR_SOURCE}\n")
        (staging / "README.txt").write_text(readme, encoding="utf-8", newline="\n")
        files = {path.relative_to(staging).as_posix(): {"sha256": _digest(path), "bytes": path.stat().st_size}
                 for path in sorted(staging.rglob("*")) if path.is_file()}
        manifest = {
            "schema_version": 1, "type": "katana.cad-handoff", "source_version": __version__,
            "geometry_hash": project.geometry_hash(), "cad_pose_hash": cad_pose_hash(project, operating),
            "units": "mm", "coordinate_frame": FRAME, "collective_deg": collective,
            "section_frames": {"profiles-xy": "unposed physical airfoil in XY; Z=0; no twist/rake/offsets",
                               "sections-local": "authored local blade with station twist and tip shaping; no collective or assembly placement",
                               "rails-local": "same frame as sections-local; upper/lower finite-TE rails separate",
                               "sections-assembly": "global CAD frame; collective and assembly transforms applied once"},
            "ntop_import": {"format": "headerless XYZ CSV", "units": "mm",
                            "profiles": "ntop/profiles-xy", "sections": "ntop/sections-local",
                            "rails": {"leading_edge": "ntop/rails/leading-edge.csv",
                                      "trailing_edge_upper": "ntop/rails/trailing-edge-upper.csv",
                                      "trailing_edge_lower": "ntop/rails/trailing-edge-lower.csv"}},
            "assembly": {"blade_count": project.blade_count, "precone_deg": project.precone_deg,
                         "root_offset_mm": project.root_offset_mm, "azimuth_deg": project.azimuth_deg},
            "sections": section_records, "files": files,
            "cad_validation": {**report, "path": "geometry.step"}, "brep_validation": brep_report,
            "external_acceptance": {"ntop": "not_run", "usd_brep": "not_run"},
            "sources": {"ntop_airfoil": NTOP_AIRFOIL_SOURCE, "ntop_rails": NTOP_RAIL_SOURCE,
                        "usd_brep": USD_SOURCE, "usd_geometry_validator": USD_VALIDATOR_SOURCE},
        }
        manifest["handoff_hash"] = fingerprint(manifest)
        (staging / "manifest.json").write_bytes(json_bytes(manifest))
        _publish_directory(staging, target)
    return {"output": str(target), "directory": str(target), "geometry_hash": project.geometry_hash(),
            "cad_pose_hash": cad_pose_hash(project, operating), "handoff_hash": manifest["handoff_hash"],
            "section_count": len(sections), "solid_count": report["solid_count"], "units": "mm",
            "external_acceptance": manifest["external_acceptance"]}
