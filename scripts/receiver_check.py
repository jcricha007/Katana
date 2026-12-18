"""Compare two independently imported STEP solids, including the bore."""
import argparse
import hashlib
import json
import math
from pathlib import Path

import cadquery as cq


def inspect(path, diameter):
    roots = cq.importers.importStep(str(path)).vals()
    if len(roots) != 1 or not roots[0].isValid() or len(roots[0].Solids()) != 1:
        raise ValueError("Expected one valid STEP solid.")
    part = roots[0].Solids()[0]
    box = part.BoundingBox()
    cylinders = [2*f._geomAdaptor().Cylinder().Radius() for f in part.Faces() if f.geomType()=="CYLINDER"]
    if not any(abs(d-diameter)<.01 for d in cylinders):
        raise ValueError("Nominal mounting bore not found.")
    return dict(sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                bounds_mm=[box.xmin,box.ymin,box.zmin,box.xmax,box.ymax,box.zmax],
                volume_mm3=part.Volume(),cylinder_diameters_mm=cylinders)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source",type=Path)
    parser.add_argument("returned",type=Path)
    parser.add_argument("preset")
    parser.add_argument("--revision")
    parser.add_argument("--self-test",action="store_true")
    args = parser.parse_args()
    if not args.self_test and (not args.revision or args.source.samefile(args.returned)):
        parser.error("A native return must be a separate file with a receiver revision.")
    diameter = json.loads(args.source.with_suffix(".katana").read_text(encoding="utf8"))["project"]["bore_diameter_mm"]
    a,b = [inspect(p,diameter) for p in (args.source,args.returned)]
    delta = max(abs(x-y) for x,y in zip(a["bounds_mm"],b["bounds_mm"]))
    ok = delta <= .02 and math.isclose(a["volume_mm3"],b["volume_mm3"],rel_tol=1e-4)
    result = dict(preset=args.preset,source=a,returned=b,maximum_bounds_delta_mm=delta,
                  receiver=args.revision,status=("prepared" if args.self_test else "passed") if ok else "failed")
    args.returned.with_suffix(".json").write_text(json.dumps(result,indent=2),encoding="utf8")
    if not ok:
        raise ValueError("STEP dimensions or volume drifted.")


if __name__ == "__main__":
    main()
