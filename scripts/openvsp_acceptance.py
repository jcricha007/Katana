"""Optional native OpenVSP reconstruction/readback checks; no solver is run.

Run with the Python version matching OpenVSP's compiled bindings. Example:
  python scripts/openvsp_acceptance.py --bindings /path/to/python/openvsp \
      --dll-dir /path/to/OpenVSP --output /path/to/new-acceptance-folder
"""
from __future__ import annotations

import argparse
import csv
from dataclasses import replace
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import types

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from katana_app.airfoils import parametric_airfoil
from katana_app.model import AirfoilSection, OperatingPoint, PRESETS, Project, Station
from katana_app.openvsp_exchange import export_openvsp_bundle
from katana_app.session import atomic_write, json_bytes


def _close(actual, expected, name, tolerance=1e-8):
    if not math.isclose(actual, expected, abs_tol=tolerance, rel_tol=1e-8):
        raise RuntimeError(f"Native readback mismatch for {name}: {actual} != {expected}")


def _cases():
    yield "straight-datum", replace(Project.default(), stations=(Station(0, 30, .12), Station(1, 30, .12))), OperatingPoint()
    for preset in PRESETS:
        yield preset, Project.default(preset), OperatingPoint()
    base = Project.default("curved-swept-blade")
    yield "axis-camber-collective", replace(base, twist_axis_fraction=.61,
        airfoil_sections=(AirfoilSection(0, parametric_airfoil(.03)),
                          AirfoilSection(.6, parametric_airfoil(-.01)))), OperatingPoint(collective_deg=13)


def _native_script(folder, report, rows):
    """Exercise the same geometry API through OpenVSP's native AngelScript host.

    This fallback validates native mappings/readback, not Python-binding loading.
    """
    def number(value):
        return format(float(value), ".17g")

    def array(values):
        return "{" + ",".join(number(value) for value in values) + "}"

    def quoted(value):
        return json.dumps(str(value).replace("\\", "/"))

    checks = [
        'if(GetNumXSec(s) != ' + str(len(rows)) + ') { Print("KATANA_FAIL: section count"); return; }',
    ]
    lines = ['void close(double actual,double wanted,const string &in label) {',
             'if(abs(actual-wanted)>1e-8*(1+abs(wanted))) { Print("KATANA_FAIL: "+label); }', '}',
             'void main() {', 'Print("KATANA_VERSION:"+GetVSPVersion());',
             'string g=AddGeom("PROP");', 'SetGeomName(g,"KATANA reference blade");']
    for group, values in report["openvsp_parameters"].items():
        for parameter, value in values.items():
            query = f'g,{quoted(parameter)},{quoted(group)}'
            lines.append(f'SetParmVal({query},{number(value)});')
            checks.append(f'close(GetParmVal({query}),{number(value)},{quoted(parameter)});')
    lines += ['Update();', 'string s=GetXSecSurf(g,0);',
              'while(GetNumXSec(s)>2) { CutXSec(g,1); }', 'Update();']
    for index in (0, 1):
        r = rows[0 if index == 0 else -1]["radius_fraction"]
        lines += [f'SetParmVal(GetXSecParm(GetXSec(s,{index}),"RadiusFrac"),{number(r)});', 'Update();']
    for index, row in enumerate(rows[1:-1], 1):
        lines += [f'InsertXSec(g,{index-1},XS_FILE_AIRFOIL);', 'Update();',
                  f'SetParmVal(GetXSecParm(GetXSec(s,{index}),"RadiusFrac"),{number(row["radius_fraction"])});', 'Update();']
    for index, row in enumerate(rows):
        lines += [f'ChangeXSecShape(s,{index},XS_FILE_AIRFOIL);',
                  f'ReadFileAirfoil(GetXSec(s,{index}),{quoted(folder / row["airfoil_file"])});']
        checks += [f'close(GetParmVal(GetXSecParm(GetXSec(s,{index}),"RadiusFrac")),{number(row["radius_fraction"])},"radius");',
                   f'close(GetXSecShape(GetXSec(s,{index})),XS_FILE_AIRFOIL,"file airfoil shape");']
    lines += ['Update();', 'ResetPropellerThicknessCurve(g);',
              'array<double> t=' + array(row["radius_fraction"] for row in rows) + ';',
              'array<double> thick=PCurveGetValVec(g,PROP_THICK);',
              'SetPCurve(g,PROP_THICK,t,thick,LINEAR);']
    checks += ['array<double> saved_thick=PCurveGetValVec(g,PROP_THICK);',
               'if(saved_thick.length()!=thick.length()) { Print("KATANA_FAIL: thickness size"); return; }',
               'for(uint i=0;i<thick.length();i++) { close(saved_thick[i],thick[i],"thickness"); }']
    curves = {name: [row[column] for row in rows] for name, column in report["curve_columns"].items()}
    curves.update({name: [0]*len(rows) for name in ("PROP_RAKE", "PROP_SKEW", "PROP_SWEEP", "PROP_CLI")})
    for name, values in curves.items():
        lines += [f'array<double> {name}_v={array(values)};', f'SetPCurve(g,{name},t,{name}_v,LINEAR);']
        checks += [f'array<double> {name}_actual=PCurveGetValVec(g,{name});',
                   f'array<double> {name}_r=PCurveGetTVec(g,{name});',
                   f'if({name}_actual.length()!=t.length() || {name}_r.length()!=t.length()) {{ Print("KATANA_FAIL: curve size"); return; }}',
                   f'for(uint i=0;i<t.length();i++) {{ close({name}_actual[i],{name}_v[i],"{name}"); close({name}_r[i],t[i],"curve radius"); }}']
    model = folder / "blade.vsp3"
    lines += ['Update();', f'WriteVSPFile({quoted(model)},SET_ALL);', 'ClearVSPModel();',
              f'ReadVSPFile({quoted(model)});', 'Update();', 'array<string> gs=FindGeoms();',
              'if(gs.length()!=1) { Print("KATANA_FAIL: geometry count"); return; }',
              'g=gs[0];', 's=GetXSecSurf(g,0);']
    lines += checks
    lines += ['Print("KATANA_BOUNDS_MIN");', 'Print(GetGeomBBoxMin(g));',
              'Print("KATANA_BOUNDS_MAX");', 'Print(GetGeomBBoxMax(g));',
              'while(GetNumTotalErrors()>0) { ErrorObj error=PopLastError(); Print("KATANA_FAIL: "+error.GetErrorString()); }',
              'Print("KATANA_COMPLETE");', '}']
    return "\n".join(lines)


def run_vspscript(output, executable):
    output = output.absolute()
    output.mkdir(exist_ok=False)
    evidence = {"schema_version": 1, "result_type": "katana.openvsp-native-acceptance",
                "execution": "native AngelScript geometry API; Python bundle runtime not exercised",
                "solver_executed": False, "scope": "saved-model geometry/parameter readback; not manufacturing equivalence", "cases": []}
    for name, project, operating in _cases():
        folder = output / name
        report = export_openvsp_bundle(project, folder, operating)
        with (folder / "blade-stations.csv").open(encoding="utf-8", newline="") as stream:
            rows = list(csv.DictReader(stream))
        script = folder / "acceptance.vspscript"
        script.write_text(_native_script(folder, report, rows), encoding="utf-8")
        process = subprocess.run([str(executable), "-script", str(script)], cwd=folder,
                                 text=True, capture_output=True, timeout=180,
                                 creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        log = process.stdout + process.stderr
        (folder / "native-readback.log").write_text(log, encoding="utf-8")
        if process.returncode or "KATANA_FAIL:" in log or "KATANA_COMPLETE" not in log:
            raise RuntimeError(f"Native acceptance failed for {name}; inspect {folder / 'native-readback.log'}")
        lines = [line.strip() for line in log.splitlines() if line.strip()]
        bounds = []
        for label in ("KATANA_BOUNDS_MIN", "KATANA_BOUNDS_MAX"):
            bounds.extend(float(value.strip()) for value in lines[lines.index(label)+1].split(","))
        if not all(math.isfinite(value) for value in bounds) or any(bounds[i+3] <= bounds[i] for i in range(3)):
            raise RuntimeError("Native reconstructed blade has invalid bounds")
        if name == "straight-datum":
            for actual, expected in zip(bounds, [-7.5, 0, -1.8, 22.5, project.span_mm, 1.8]):
                _close(actual, expected, "straight blade bounds", tolerance=.02)
        model = folder / "blade.vsp3"
        if not model.is_file() or model.stat().st_size == 0:
            raise RuntimeError("Native OpenVSP did not save a model")
        evidence["openvsp_version"] = next(line.partition(":")[2].strip() for line in lines if line.startswith("KATANA_VERSION:"))
        evidence["cases"].append({"name": name, "geometry_hash": project.geometry_hash(), "section_count": len(rows),
                                  "bounds_mm": bounds, "model": model.relative_to(output).as_posix(),
                                  "sha256": hashlib.sha256(model.read_bytes()).hexdigest(), "status": "passed"})
        atomic_write(output / "acceptance.json", json_bytes(evidence))
    evidence["status"] = "passed"
    atomic_write(output / "acceptance.json", json_bytes(evidence))
    return evidence


def run(output: Path):
    import openvsp as vsp
    output = output.absolute()
    output.mkdir(exist_ok=False)
    evidence = {"schema_version": 1, "result_type": "katana.openvsp-native-acceptance",
                "openvsp_version": vsp.GetVSPVersion(), "python_version": sys.version,
                "python_executable": sys.executable, "solver_executed": False,
                "scope": "native reconstruction and saved-model readback; not manufacturing equivalence", "cases": []}
    errors = vsp.ErrorMgrSingleton.getInstance()

    def check_errors():
        messages = []
        while errors.GetNumTotalErrors():
            messages.append(errors.PopLastError().m_ErrorString)
        if messages:
            raise RuntimeError("OpenVSP: " + "; ".join(messages))

    for name, project, operating in _cases():
        folder = output / name
        report = export_openvsp_bundle(project, folder, operating)
        spec = importlib.util.spec_from_file_location("katana_openvsp_native_bundle", folder / "build_openvsp.py")
        builder = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(builder)
        model = builder.main()
        vsp.ClearVSPModel()
        vsp.ReadVSPFile(str(model))
        vsp.Update()
        check_errors()
        geometries = list(vsp.FindGeoms())
        if len(geometries) != 1:
            raise RuntimeError("Saved native model must contain exactly one reference blade")
        geom = geometries[0]
        for group, values in report["openvsp_parameters"].items():
            for parameter, value in values.items():
                _close(vsp.GetParmVal(geom, parameter, group), value, parameter)
        with (folder / "blade-stations.csv").open(encoding="utf-8", newline="") as stream:
            rows = list(csv.DictReader(stream))
        surf = vsp.GetXSecSurf(geom, 0)
        if vsp.GetNumXSec(surf) != len(rows):
            raise RuntimeError("Saved native section count differs from bundle")
        for index, row in enumerate(rows):
            xsec = vsp.GetXSec(surf, index)
            _close(vsp.GetParmVal(vsp.GetXSecParm(xsec, "RadiusFrac")), float(row["radius_fraction"]), "radius")
            if vsp.GetXSecShape(xsec) != vsp.XS_FILE_AIRFOIL:
                raise RuntimeError("Saved native section is not a file airfoil")
        for curve, column in report["curve_columns"].items():
            values = list(vsp.PCurveGetValVec(geom, getattr(vsp, curve)))
            if len(values) != len(rows):
                raise RuntimeError("Saved native curve size differs from bundle")
            for actual, row in zip(values, rows):
                _close(actual, float(row[column]), curve)
        low, high = vsp.GetGeomBBoxMin(geom), vsp.GetGeomBBoxMax(geom)
        bounds = [low.x(), low.y(), low.z(), high.x(), high.y(), high.z()]
        if not all(math.isfinite(value) for value in bounds) or any(bounds[i+3] <= bounds[i] for i in range(3)):
            raise RuntimeError("Native reconstructed blade has invalid bounds")
        if name == "straight-datum":
            # A rectangular, untwisted blade has an unambiguous physical datum.
            # This catches length-unit, axis, construction-axis and offset errors.
            for actual, expected in zip(bounds, [-7.5, 0, -1.8, 22.5, project.span_mm, 1.8]):
                _close(actual, expected, "straight blade bounds", tolerance=.02)
        check_errors()
        evidence["cases"].append({"name": name, "geometry_hash": project.geometry_hash(),
                                  "section_count": len(rows), "bounds_mm": bounds,
                                  "model": model.relative_to(output).as_posix(),
                                  "sha256": hashlib.sha256(model.read_bytes()).hexdigest(), "status": "passed"})
        atomic_write(output / "acceptance.json", json_bytes(evidence))
    evidence["status"] = "passed"
    atomic_write(output / "acceptance.json", json_bytes(evidence))
    return evidence


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bindings", type=Path, help="Directory containing the installed openvsp package")
    parser.add_argument("--dll-dir", type=Path, help="Installed OpenVSP DLL directory on Windows")
    parser.add_argument("--vspscript", type=Path, help="Use native AngelScript API instead of Python bindings; reported separately")
    parser.add_argument("--output", required=True, type=Path, help="New directory for cases and acceptance.json")
    args = parser.parse_args()
    if args.vspscript:
        if args.bindings or args.dll_dir:
            parser.error("Use either --vspscript or the Python binding options")
        print(json.dumps(run_vspscript(args.output, args.vspscript), indent=2))
        return
    if args.bindings:
        sys.path.insert(0, str(args.bindings.resolve()))
    dll_handle = os.add_dll_directory(str(args.dll_dir.resolve())) if args.dll_dir and os.name == "nt" else None
    # Load only OpenVSP's geometry API, without optional analysis helper imports.
    config = types.ModuleType("openvsp_config")
    config.LOAD_GRAPHICS = config.LOAD_FACADE = config.LOAD_MULTI_FACADE = False
    config._IGNORE_IMPORTS, config.FACADE_PORT = True, -1
    sys.modules["openvsp_config"] = config
    try:
        result = run(args.output)
    finally:
        if dll_handle:
            dll_handle.close()
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
