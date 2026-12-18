"""Exercise an installed wheel or frozen application without importing the checkout."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def verify_bundle(folder, geometry_hash):
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    require(manifest["geometry_hash"] == geometry_hash, "Bundle geometry revision changed")
    entries = manifest.get("files")
    if entries is None:
        entries = {item["file"]: item for item in manifest["artifacts"]}
    require(bool(entries), "Bundle has no file evidence")
    for name, evidence in entries.items():
        path = (folder / name).resolve()
        require(path.is_relative_to(folder.resolve()), "Bundle file escapes output")
        data = path.read_bytes()
        require(len(data) == evidence["bytes"], f"Wrong byte count: {name}")
        require(hashlib.sha256(data).hexdigest() == evidence["sha256"], f"Wrong hash: {name}")
    return len(entries)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    runner = parser.add_mutually_exclusive_group(required=True)
    runner.add_argument("--executable", type=Path)
    runner.add_argument("--python", type=Path)
    parser.add_argument("--package-root", type=Path, help="Isolated pip --target installation, for Python runs only")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--tooling", action="store_true", help="Exercise desktop, tooling and release workflows")
    args = parser.parse_args(argv)
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    command = ([str(args.executable.resolve())] if args.executable else
               [str(args.python.resolve()), "-m", "katana_app"])
    report = {"schema_version": 1, "command": command, "status": "running", "checks": []}
    # Avoid a developer PYTHONPATH making the source checkout mask missing wheel modules.
    environment = os.environ.copy()
    environment.pop("PYTHONPATH", None)
    if args.package_root:
        if not args.python or not (args.package_root / "katana_app" / "__init__.py").is_file():
            parser.error("--package-root requires --python and an installed katana_app package")
        environment["PYTHONPATH"] = str(args.package_root.resolve())
    environment["KATANA_STATE_DIR"] = str(output / "state")

    def run(name, arguments, expected=0):
        result = subprocess.run(command + [str(value) for value in arguments], cwd=output,
                                env=environment, stdin=subprocess.DEVNULL, capture_output=True,
                                timeout=120, creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        (output / (name + ".stdout.log")).write_bytes(result.stdout)
        (output / (name + ".stderr.log")).write_bytes(result.stderr)
        require(result.returncode == expected, f"{name} exited {result.returncode}; see retained logs")
        report["checks"].append(name)
        return result.stdout.decode("utf-8", errors="replace")

    try:
        doctor = json.loads(run("doctor", ["doctor"]))
        require(doctor["cad"]["available"], "CAD dependency missing from distribution")
        source = output / "curved.katana"
        run("sample", ["sample", "--preset", "curved-swept-blade", "--output", source])
        document = json.loads(source.read_text(encoding="utf-8"))
        original = source.read_bytes()
        geometry_hash = json.loads(run("validate", ["validate", source]))["geometry_hash"]
        report["geometry_hash"] = geometry_hash
        for kind in ("openvsp", "manufacturing", "cad-handoff"):
            destination = output / (kind + "-cli")
            run(kind + "-cli", [kind, source, "--output", destination])
            verify_bundle(destination, geometry_hash)
            before = (destination / "manifest.json").read_bytes()
            run(kind + "-preserve", [kind, source, "--output", destination], expected=1)
            require((destination / "manifest.json").read_bytes() == before, "Existing bundle changed")
            worker_output = output / (kind + "-worker")
            request = {"kind": kind, "project": document["project"],
                       "operating_point": document["operating_point"], "output": str(worker_output)}
            if kind == "manufacturing":
                request["options"] = {"stock_margin_mm": 3, "template_spacing_mm": 10, "template_width_mm": 210}
            request_path, response_path = output / (kind + "-request.json"), output / (kind + "-response.json")
            request_path.write_text(json.dumps(request), encoding="utf-8")
            run(kind + "-worker", ["worker", request_path, response_path])
            require(json.loads(response_path.read_text())["status"] == "completed", "Worker did not complete")
            verify_bundle(worker_output, geometry_hash)
        reference = output / "manufacturing-cli" / "finished-blade.step"
        reference_report = output / "reference.json"
        run("reference", ["reference", reference, "--project", source, "--output", reference_report])
        inspected = json.loads(reference_report.read_text(encoding="utf-8"))
        require(inspected["solid_count"] == 1, "Reference STEP solid missing")
        require(inspected["comparison"]["geometry_hash"] == geometry_hash, "Reference compared wrong revision")
        request_path, response_path = output / "reference-request.json", output / "reference-response.json"
        request_path.write_text(json.dumps({"kind": "reference", "source": str(reference), "units": "mm",
                                          "project": document["project"], "operating_point": document["operating_point"]}), encoding="utf-8")
        run("reference-worker", ["worker", request_path, response_path])
        require(json.loads(response_path.read_text())["result"] == inspected, "Reference worker and CLI differ")
        if args.tooling:
            run("desktop", ["desktop-smoke"])
            samples = Path(__file__).resolve().parents[1] / "samples"
            design = samples / "layered-swept.katana"
            layers = json.loads(run("layer-schedule", ["materials", design]))
            require(len(layers["layers"]) == 3 and layers["fill_mass_g"] > 0, "Layered blade did not reopen")
            run("quad-hub", ["export", samples / "quad-hub.katana", "--step", output / "quad-hub.step"])
            run("saved-loop", ["export", samples / "three-loop.katana", "--step", output / "three-loop.step"])
            mold = output / "nonplanar"
            run("nonplanar", ["release-conformal", design, "--output", mold])
            manifest = json.loads((mold / "manifest.json").read_text(encoding="utf-8"))
            require(manifest["layup_hash"] == layers["layup_hash"], "Material revision changed")
            require(manifest["mold"]["relative_volume_error"] <= .005, "Nonplanar cavity volume drift")
            run("nonplanar-verify", ["verify-release", mold])
            for name in ("mold-study", "layer-solids", "layer-normal"):
                dest = output/name
                run(name, [name, design, "--output", dest])
                verify_bundle(dest, manifest["geometry_hash"])
                study = json.loads((dest/"manifest.json").read_text(encoding="utf-8"))
                if name == "mold-study":
                    require("HOLD" in study["status"], "Swept blade interference missing")
                else:
                    require(len(study["solids"]) == 8, "Missing ply, core or reference body")
                    expected_mass = 11.42 if name == "layer-normal" else 11.30
                    require(abs(study["laminate"]["measured_mass_g"]-expected_mass) < .04,
                            "Unexpected trimmed mass for layered sample")
            guided = Path(__file__).resolve().parents[1] / "samples" / "guided-three-blade-head.katana"
            rotor = output / "guided.step"
            run("guided-export", ["export", guided, "--step", rotor])
            evidence = output / "guided-reference.json"
            run("guided-inspect", ["reference", rotor, "--project", guided, "--output", evidence])
            inspected = json.loads(evidence.read_text(encoding="utf-8"))
            require(inspected["solid_count"] == 28, "Guided rotor needs 28 STEP bodies")
            require(inspected["comparison"]["geometry_hash"] ==
                    json.loads(run("guided-validate", ["validate", guided]))["geometry_hash"],
                    "Guided rotor compared against a different project")
            for preset in ("rc-heli-blade", "curved-swept-blade", "fpv-tri-blade"):
                path = output/(preset+".katana")
                run(preset, ["sample", "--preset", preset, "--output",path])
                run(preset+"-step", ["export",path,"--step",path.with_suffix(".step")])
                if preset == "fpv-tri-blade":
                    loop = output/"toroidal"
                    run("toroidal", ["toroidal",path,"--output",loop])
                    verify_bundle(loop,json.loads(run("loop-identity",["validate",path]))["geometry_hash"])
                    run("assembly-refusal",["release",path,"--output",output/"invalid"],expected=1)
                    require(not (output/"invalid").exists(),"Invalid assembly was published")
                    continue
                dest = output/preset
                operation = "release" if preset.startswith("curved") else "release-mold"
                run(preset+"-package",[operation,path,"--output",dest])
                verified = json.loads(run(preset+"-verify",["verify-release",dest]))
                require(verified["manifest_verified"] is True, "Missing review manifest coverage")
                verify_bundle(dest,json.loads(run(preset+"-identity",["validate",path]))["geometry_hash"])
        require(source.read_bytes() == original, "Distribution commands modified the source design")
        report["status"] = "passed"
        print(f"Distribution acceptance passed: {len(report['checks'])} commands; {output}")
        return 0
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.TimeoutExpired) as exc:
        report.update(status="failed", error=str(exc))
        print(f"Distribution acceptance failed: {exc}", file=sys.stderr)
        return 1
    finally:
        (output / "acceptance.json").write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
