"""Versioned STEP handoff and explicitly matched external CFD evidence.

This module exports input geometry and imports user-supplied scalar results.
It does not mesh a domain, launch a flow solver, or infer CFD convergence.
"""
from __future__ import annotations

import ctypes
import errno
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sys
import tempfile

from . import __version__
from .analysis import AnalysisResult
from .geometry import FRAME, export_step, expected_solid_count
from .model import OperatingPoint, Project, fingerprint
from .session import Document, json_bytes

SCHEMA_VERSION = 2
RESULT_TYPE = "katana.cfd-result"
HANDOFF_TYPE = "katana.cfd-handoff"
UNITS = {"geometry_length": "mm", "thrust_n": "N", "torque_nm": "N*m", "power_w": "W"}
LOAD_CONVENTION = {
    "rotation": "right-hand positive about +Z",
    "thrust_n": "fluid force on rotor along +Z; signed",
    "torque_nm": "required shaft torque about +Z = negative fluid moment on rotor about +Z; signed",
    "power_w": "shaft torque times positive angular speed; signed",
}
_HASH = re.compile(r"^[0-9a-f]{64}$")
_MAX_JSON_BYTES = 4 * 1024 * 1024


class CFDError(ValueError):
    """An external result or handoff does not satisfy the exchange contract."""


def _read_json(path: Path) -> dict:
    with path.open("rb") as stream:
        raw = stream.read(_MAX_JSON_BYTES + 1)
    if len(raw) > _MAX_JSON_BYTES:
        raise CFDError("CFD metadata exceeds the 4 MiB input budget.")

    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise CFDError(f"Duplicate JSON field: {key}")
            result[key] = value
        return result

    def invalid_number(value):
        raise CFDError(f"Nonfinite JSON number: {value}")

    try:
        result = json.loads(raw, object_pairs_hook=pairs, parse_constant=invalid_number)
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise CFDError(f"Could not read CFD metadata: {exc}") from exc
    if not isinstance(result, dict):
        raise CFDError("CFD metadata must be a JSON object.")
    return result


def _operating(value) -> dict:
    record = value.to_dict() if hasattr(value, "to_dict") else value
    fields = {"rpm", "collective_deg", "density_kg_m3", "axial_velocity_m_s"}
    if not isinstance(record, dict) or set(record) != fields:
        raise CFDError("CFD operating point must explicitly specify exactly RPM, collective, density, and axial velocity.")
    try:
        point = OperatingPoint(**record)
    except (ValueError, TypeError) as exc:
        raise CFDError(f"Invalid CFD operating point: {exc}") from exc
    return point.to_dict()


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _check_hash(value, name):
    if not isinstance(value, str) or not _HASH.fullmatch(value):
        raise CFDError(f"Invalid {name}.")


def _publish_directory(source: Path, target: Path):
    """Atomically rename a complete sibling directory without replacing a race.

    Python's Unix rename can replace an existing empty directory. Use each
    platform's no-replace primitive instead of a check-then-replace sequence.
    """
    if os.name == "nt":
        os.rename(source, target)
        return
    libc = ctypes.CDLL(None, use_errno=True)
    if sys.platform.startswith("linux") and hasattr(libc, "renameat2"):
        rename = libc.renameat2
        rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
        rename.restype = ctypes.c_int
        status = rename(-100, os.fsencode(source), -100, os.fsencode(target), 1)  # RENAME_NOREPLACE
    elif sys.platform == "darwin" and hasattr(libc, "renamex_np"):
        rename = libc.renamex_np
        rename.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint]
        rename.restype = ctypes.c_int
        status = rename(os.fsencode(source), os.fsencode(target), 4)  # RENAME_EXCL
    else:
        raise RuntimeError("Atomic CFD folder publication is unsupported on this platform.")
    if status:
        error = ctypes.get_errno()
        if error in (errno.EEXIST, errno.ENOTEMPTY):
            raise FileExistsError(error, "CFD output folder already exists", str(target))
        raise OSError(error, os.strerror(error), str(target))


def export_cfd_bundle(project: Project, operating_point: OperatingPoint, output_dir) -> dict:
    """Publish a complete, new STEP handoff folder or leave the target absent."""
    target = Path(output_dir).absolute()
    if target.exists() or target.is_symlink():
        raise FileExistsError(f"Choose a new CFD output folder: {target}")
    if not target.parent.is_dir():
        raise FileNotFoundError(f"The CFD parent folder does not exist: {target.parent}")
    operating = _operating(operating_point)
    if operating["collective_deg"] != 0:
        raise CFDError("CFD export requires collective = 0°. Apply the intended pitch to the CAD station twists and reset collective to zero so exported STEP and analysis represent the same orientation.")
    geometry_hash = project.geometry_hash()
    _check_hash(geometry_hash, "geometry hash")
    with tempfile.TemporaryDirectory(prefix=".katana-cfd-", dir=target.parent) as folder:
        staging = Path(folder)
        report = export_step(project, staging / "geometry.step")
        if (not isinstance(report, dict) or report.get("geometry_hash") != geometry_hash
                or report.get("units") != "mm" or report.get("solid_count") != expected_solid_count(project)):
            raise CFDError("The CAD export report does not match the captured project.")
        digest = _hash_file(staging / "geometry.step")
        if report.get("sha256") != digest:
            raise CFDError("The STEP bytes do not match the CAD export report.")
        document = Document(project, OperatingPoint(**operating))
        (staging / "project.katana").write_bytes(json_bytes(document.to_dict()))
        validation = {**report, "path": "geometry.step"}
        manifest = {
            "schema_version": SCHEMA_VERSION, "result_type": HANDOFF_TYPE,
            "source": {"application": "Katana", "version": __version__},
            "geometry_hash": geometry_hash, "operating_point": operating,
            "coordinate_frame": FRAME, "load_convention": dict(LOAD_CONVENTION),
            "units": dict(UNITS),
            "step": {"file": "geometry.step", "sha256": digest,
                     "bytes": (staging / "geometry.step").stat().st_size},
            "project_file": "project.katana", "cad_validation": validation,
        }
        manifest["handoff_hash"] = fingerprint(manifest)
        template = {
            "schema_version": SCHEMA_VERSION, "result_type": RESULT_TYPE,
            "geometry_hash": geometry_hash, "operating_point": operating,
            "coordinate_frame": FRAME, "load_convention": dict(LOAD_CONVENTION),
            "units": dict(UNITS), "step_sha256": digest,
            "handoff_hash": manifest["handoff_hash"],
            "solver_name": "", "solver_version": "", "converged": False,
            "thrust_n": None, "torque_nm": None, "power_w": None, "warnings": [],
            "notes": "Populate from an external CFD solve using these inputs. Set converged true only after checking the solver's convergence evidence.",
        }
        (staging / "manifest.json").write_bytes(json_bytes(manifest))
        (staging / "cfd-result-template.json").write_bytes(json_bytes(template))
        (staging / "README.txt").write_text(
            "Katana CFD handoff\n\n"
            "geometry.step contains CAD in millimeters, not a fluid domain or solver case.\n"
            "Use manifest.json for the exact geometry revision, operating point, units, and load signs.\n"
            "A CFD preprocessor such as WHISPER may import the STEP through its ordinary geometry workflow.\n"
            "You must configure the rotating domain, mesh, boundary conditions, turbulence model, and solve.\n"
            "After evaluating convergence, copy cfd-result-template.json to cfd-result.json in this folder\n"
            "and fill in solver identity and dimensional loads. Import that file into Katana.\n"
            "Katana checks identity and STEP integrity; it cannot independently certify reported convergence.\n",
            encoding="utf-8")
        # Flush every artifact before making the complete directory visible.
        for path in staging.iterdir():
            with path.open("rb+") as stream:
                os.fsync(stream.fileno())
        _publish_directory(staging, target)
    return {**manifest, "path": str(target)}


def _validate_manifest(manifest: dict, folder: Path) -> tuple[Project, dict]:
    fields = {"schema_version", "result_type", "source", "geometry_hash", "operating_point",
              "coordinate_frame", "load_convention", "units", "step", "project_file",
              "cad_validation", "handoff_hash"}
    if (set(manifest) != fields or type(manifest["schema_version"]) is not int
            or manifest["schema_version"] != SCHEMA_VERSION or manifest["result_type"] != HANDOFF_TYPE):
        raise CFDError("Unsupported CFD handoff manifest.")
    if (not isinstance(manifest["source"], dict)
            or set(manifest["source"]) != {"application", "version"}
            or manifest["source"]["application"] != "Katana"
            or not isinstance(manifest["source"]["version"], str)
            or not manifest["source"]["version"]):
        raise CFDError("Invalid handoff source metadata.")
    _check_hash(manifest["geometry_hash"], "manifest geometry hash")
    _check_hash(manifest["handoff_hash"], "handoff hash")
    if manifest["handoff_hash"] != fingerprint({k: v for k, v in manifest.items() if k != "handoff_hash"}):
        raise CFDError("The handoff manifest hash does not match its contents.")
    if (manifest["coordinate_frame"] != FRAME or manifest["units"] != UNITS
            or manifest["load_convention"] != LOAD_CONVENTION):
        raise CFDError("Unsupported handoff units, coordinate frame, or load signs.")
    step = manifest["step"]
    if (not isinstance(step, dict) or set(step) != {"file", "sha256", "bytes"}
            or step["file"] != "geometry.step" or type(step["bytes"]) is not int or step["bytes"] <= 0
            or manifest["project_file"] != "project.katana"):
        raise CFDError("Invalid handoff artifact references.")
    _check_hash(step["sha256"], "STEP hash")
    step_path = folder / "geometry.step"
    if not step_path.is_file() or step_path.stat().st_size != step["bytes"]:
        raise CFDError("The handoff STEP is missing or its byte count changed.")
    if _hash_file(step_path) != step["sha256"]:
        raise CFDError("The handoff STEP hash changed after export.")
    with step_path.open("rb") as stream:
        if not stream.read(13).startswith(b"ISO-10303-21;"):
            raise CFDError("The handoff geometry is not a STEP exchange file.")
    document = Document.open(folder / "project.katana")
    report = manifest["cad_validation"]
    if (not isinstance(report, dict) or report.get("sha256") != step["sha256"]
            or report.get("geometry_hash") != manifest["geometry_hash"]
            or report.get("units") != "mm" or report.get("solid_count") != expected_solid_count(document.project)):
        raise CFDError("CAD validation evidence does not match the handoff.")
    operating = _operating(manifest["operating_point"])
    if (document.project.geometry_hash() != manifest["geometry_hash"]
            or fingerprint(document.operating_point.to_dict()) != fingerprint(operating)):
        raise CFDError("The saved handoff project does not match its manifest.")
    if operating["collective_deg"] != 0:
        raise CFDError("This handoff version does not support an unapplied collective angle.")
    return document.project, operating


def _validate_result(record: dict, *, imported=False) -> dict:
    required = {"schema_version", "result_type", "geometry_hash", "operating_point",
                "coordinate_frame", "load_convention", "units", "step_sha256", "handoff_hash",
                "solver_name", "solver_version", "converged", "thrust_n", "torque_nm"}
    optional = {"power_w", "warnings", "notes"}
    if imported:
        required.add("verification")
    if not isinstance(record, dict) or not required <= set(record) or set(record) - required - optional:
        raise CFDError("Unsupported CFD result fields.")
    if (type(record["schema_version"]) is not int or record["schema_version"] != SCHEMA_VERSION
            or record["result_type"] != RESULT_TYPE):
        raise CFDError("Unsupported CFD result schema or type.")
    if record["converged"] is not True:
        raise CFDError("The external CFD result is not marked converged; a template is not a solved result.")
    for name in ("geometry_hash", "step_sha256", "handoff_hash"):
        _check_hash(record[name], name)
    if (record["coordinate_frame"] != FRAME or record["units"] != UNITS
            or record["load_convention"] != LOAD_CONVENTION):
        raise CFDError("CFD result units, coordinate frame, or load signs do not match the handoff contract.")
    for name in ("solver_name", "solver_version"):
        if not isinstance(record[name], str) or not record[name].strip() or len(record[name]) > 200:
            raise CFDError("CFD results must identify the external solver and its version.")
    for name in ("thrust_n", "torque_nm"):
        if type(record[name]) not in (int, float) or not math.isfinite(record[name]):
            raise CFDError(f"CFD {name} must be a finite dimensional load.")
    op = _operating(record["operating_point"])
    if op["collective_deg"] != 0:
        raise CFDError("This handoff version cannot match unapplied collective pitch.")
    result = dict(record)
    expected_power = result["torque_nm"] * op["rpm"] * math.pi / 30
    if not math.isfinite(expected_power):
        raise CFDError("CFD shaft torque and speed overflow the supported numerical range.")
    power = result.get("power_w")
    if power is None:
        result["power_w"] = expected_power
    elif (type(power) not in (int, float) or not math.isfinite(power)
          or not math.isclose(power, expected_power, rel_tol=1e-5, abs_tol=1e-8)):
        raise CFDError("CFD shaft power must equal signed shaft torque times angular speed.")
    warnings = result.get("warnings", [])
    if (not isinstance(warnings, list) or len(warnings) > 50
            or any(not isinstance(message, str) or len(message) > 2000 for message in warnings)):
        raise CFDError("Invalid CFD warning list.")
    if "notes" in result and (not isinstance(result["notes"], str) or len(result["notes"]) > 20000):
        raise CFDError("Invalid CFD result notes.")
    result["warnings"] = list(warnings)
    result["operating_point"] = op
    if imported:
        expected = {"method": "matched bundle manifest, project, and STEP SHA-256",
                    "handoff_hash": result["handoff_hash"], "step_sha256": result["step_sha256"]}
        if result["verification"] != expected:
            raise CFDError("CFD result lacks matching bundle verification evidence; import it from its handoff folder.")
    return result


def validate_cfd_result(record: dict) -> dict:
    """Validate a previously imported record before session status/comparison.

    Saved verification describes checks performed at import time. This method
    validates that record, but does not re-read external files or authenticate
    a user-edited project. Fresh external evidence must use import_cfd_result.
    """
    return json.loads(json.dumps(_validate_result(record, imported=True), allow_nan=False))


def import_cfd_result(path, project: Project, operating_point: OperatingPoint) -> dict:
    """Accept a converged result only alongside its unchanged, matching bundle."""
    path = Path(path)
    manifest_path = path.parent / "manifest.json"
    if not manifest_path.is_file():
        raise CFDError("Place the CFD result beside the exported manifest.json, geometry.step, and project.katana before importing.")
    manifest = _read_json(manifest_path)
    _saved_project, operating = _validate_manifest(manifest, path.parent)
    active_operating = _operating(operating_point)
    if (project.geometry_hash() != manifest["geometry_hash"]
            or fingerprint(active_operating) != fingerprint(operating)):
        raise CFDError("The CFD handoff is stale: geometry or operating conditions differ from the active project.")
    result = _validate_result(_read_json(path))
    if (result["geometry_hash"] != manifest["geometry_hash"]
            or fingerprint(result["operating_point"]) != fingerprint(operating)
            or result["step_sha256"] != manifest["step"]["sha256"]
            or result["handoff_hash"] != manifest["handoff_hash"]):
        raise CFDError("CFD result identity does not match the exported handoff.")
    result["verification"] = {
        "method": "matched bundle manifest, project, and STEP SHA-256",
        "handoff_hash": result["handoff_hash"], "step_sha256": result["step_sha256"],
    }
    result["warnings"].append("Convergence is reported by the external solver/user; Katana verified input identity and STEP integrity only.")
    return json.loads(json.dumps(result, allow_nan=False))


def compare_results(bemt, cfd: dict) -> dict:
    """Compare matching accepted evidence; retain signed dimensional differences."""
    bemt_record = bemt.to_dict() if hasattr(bemt, "to_dict") else bemt
    accepted_bemt = AnalysisResult.from_dict(bemt_record)
    accepted_cfd = validate_cfd_result(cfd)
    if (accepted_bemt.geometry_hash != accepted_cfd["geometry_hash"]
            or fingerprint(accepted_bemt.operating_point) != fingerprint(accepted_cfd["operating_point"])):
        raise CFDError("Cannot compare stale results: geometry and operating conditions must match exactly.")
    quantities = {}
    for name, unit in (("thrust_n", "N"), ("torque_nm", "N*m"), ("power_w", "W")):
        baseline, observed = getattr(accepted_bemt, name), accepted_cfd[name]
        delta = observed - baseline
        percentage = 100 * (delta / abs(baseline)) if baseline != 0 else None
        if not math.isfinite(delta) or (percentage is not None and not math.isfinite(percentage)):
            raise CFDError("The load difference exceeds the supported numerical range.")
        quantities[name] = {"bemt": baseline, "cfd": observed, "delta": delta,
                            "percent_delta": percentage,
                            "units": unit}
    return {"result_type": "katana.analysis-comparison", "geometry_hash": accepted_bemt.geometry_hash,
            "operating_point": accepted_bemt.operating_point,
            "bemt_analysis_hash": accepted_bemt.analysis_hash,
            "cfd_handoff_hash": accepted_cfd["handoff_hash"], "quantities": quantities,
            "warnings": ["A load comparison does not establish experimental accuracy or mesh independence."]}
