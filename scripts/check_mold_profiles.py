"""Repeat the expensive mold qualification examples outside the normal test suite."""
import argparse
import json
from pathlib import Path
import tempfile

from katana_app.model import OperatingPoint, Project
from katana_app.tooling import ToolOptions, export_tooling


PROFILES = {"straight": ("rc-heli-blade", .07), "swept": ("curved-swept-blade", .07),
            "tail": ("tail-rotor", .045)}


def check(name, angle):
    preset, relief = PROFILES[name]
    blade = Project.default(preset).local_blade()
    with tempfile.TemporaryDirectory() as folder:
        target = Path(folder)/"sweep"
        export_tooling(blade, target, OperatingPoint(collective_deg=angle),
                       ToolOptions(relief_mm=relief), operation="mold-sweep")
        data = json.loads((target/"manifest.json").read_text(encoding="utf-8"))
        mold = data["mold"]
        result = dict(profile=name, collective_deg=angle, relief_mm=relief, status=data["status"],
                      missed_volume_mm3=mold["missed_volume_mm3"], max_gap_mm=mold["max_sample_gap_mm"],
                      cavity_error=mold["relative_volume_error"], pulls=len(mold["pulls"]),
                      max_overlap_mm3=max(p["overlap_mm3"] for p in mold["pulls"]))
        for side in ("lower","upper"):
            sweep = mold["continuous"][side]
            result[side] = {key:sweep[key] for key in ("flagged_pairs","first_pull_contact",
                                                       "closing_contact_mm","clearance_shortfall_mm")}
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=PROFILES, nargs="+", default=list(PROFILES))
    parser.add_argument("--collective", type=float, nargs="+", default=[0.,8.])
    args = parser.parse_args()
    passed = True
    for name in args.profile:
        for angle in args.collective:
            print(f"Checking {name} at {angle:g} degrees", flush=True)
            try:
                report = check(name,angle)
                passed &= (report["status"].startswith("Study only") and report["pulls"] == 10
                           and report["max_overlap_mm3"] <= 1.e-5
                           and all(report[side]["flagged_pairs"] == 0 for side in ("lower","upper")))
            except (ValueError, RuntimeError, OSError) as exc:
                report = dict(profile=name, collective_deg=angle, error=str(exc))
                passed = False
            print(json.dumps(report, allow_nan=False), flush=True)
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
