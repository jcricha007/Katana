"""Desktop entry point and reproducible headless workflows."""
import argparse
import importlib.util
import json
import sys
from pathlib import Path

from . import __version__
from .model import PROJECT_PRESETS, Project
from .session import Document, atomic_write, json_bytes, SCHEMA_VERSION
from .design_exports import BLADE_PACKAGES, BUNDLE_EXPORTS, TOOL_PACKAGES, export_design_bundle


def doctor():
    report={"application":"Katana","version":__version__,"python":sys.version.split()[0],
            "project_schema":SCHEMA_VERSION,"tkinter":importlib.util.find_spec("tkinter") is not None}
    try:
        import gmsh
        report["cad"]={"available":True,"gmsh_version":gmsh.__version__}
    except (ImportError,OSError) as exc:
        report["cad"]={"available":False,"message":str(exc),"install":"python -m pip install .[cad]"}
    report["analysis"]={"hover_bemt":True,"cfd_solver_included":False}
    return report


def main(argv=None):
    parser=argparse.ArgumentParser(description="Katana blade design workbench")
    parser.add_argument("--version",action="version",version=__version__)
    sub=parser.add_subparsers(dest="command")
    received = sub.add_parser("verify-mold",help="Measure returned finished-mold STEP parts against a study")
    received.add_argument("source",type=Path,help="Original mold-exact study")
    received.add_argument("returned",type=Path,help="Folder containing returned lower, upper and core STEP files")
    received.add_argument("--surface-mm",type=float,required=True,help="Maximum machining variation per face in mm")
    received.add_argument("--exchange-mm",type=float,default=.001,help="Allowed STEP dimensional drift in mm")
    received.add_argument("--output",type=Path,required=True,help="New JSON report")
    verify = sub.add_parser("verify-release", help="Verify a manufacturing review folder")
    verify.add_argument("folder", type=Path)
    verify.add_argument("--allow-legacy", action="store_true",
                        help="Allow limited revision 1 checks without manifest protection")
    sub.add_parser("desktop-smoke", help="Exercise desktop startup in an isolated state directory")
    sub.add_parser("doctor",help="Report desktop and CAD dependency availability")
    gui=sub.add_parser("gui",help="Open the desktop workbench")
    start = gui.add_mutually_exclusive_group()
    start.add_argument("project", nargs="?")
    start.add_argument("--preset", choices=tuple(PROJECT_PRESETS.values()))
    sample=sub.add_parser("sample",help="Create an editable sample project")
    sample.add_argument("--preset", choices=tuple(PROJECT_PRESETS.values()), default="rc-heli-blade")
    sample.add_argument("--output",required=True,type=Path)
    sample.add_argument("--units",choices=("mm","in"),default="mm")
    validate=sub.add_parser("validate",help="Validate a saved project")
    validate.add_argument("project",type=Path)
    materials = sub.add_parser("materials", help="Estimate blade fill and ordered skin quantities")
    materials.add_argument("project", type=Path)
    export=sub.add_parser("export",help="Generate and independently reimport a STEP solid")
    export.add_argument("project",type=Path)
    export.add_argument("--step",required=True,type=Path)
    export.add_argument("--report",type=Path,help="Write verified export details as a separate JSON file")
    blade_help = "Use one helicopter blade at the local root, retaining collective and omitting hardware"
    export.add_argument("--blade-only", action="store_true", help=blade_help)
    analyze=sub.add_parser("analyze",help="Run preliminary hover BEMT")
    analyze.add_argument("project",type=Path)
    analyze.add_argument("--output",required=True,type=Path)
    cfd=sub.add_parser("cfd",help="Export a geometry and operating-point handoff bundle")
    cfd.add_argument("project",type=Path)
    cfd.add_argument("--output",required=True,type=Path)
    reference=sub.add_parser("reference",help="Inspect user-supplied STL/STEP and optional project envelopes")
    reference.add_argument("source",type=Path)
    reference.add_argument("--units",choices=("mm","in","m"),help="Required for STL; STEP uses embedded units")
    reference.add_argument("--project",type=Path,help="Optional saved project for posed envelope comparison")
    reference.add_argument("--output",type=Path,help="Save the report to a new JSON file")
    for name, spec in BUNDLE_EXPORTS.items():
        command = sub.add_parser(name, help=spec["help"])
        command.add_argument("project", type=Path)
        command.add_argument("--output", required=True, type=Path)
        if name == "assembly":
            command.add_argument("--part",action="append",help="Component ID, repeat for each part. Defaults to all.")
        if name in BLADE_PACKAGES:
            command.add_argument("--blade-only", action="store_true", help=blade_help)
        if name in TOOL_PACKAGES:
            from .tooling import DIMENSIONS
            for key in TOOL_PACKAGES[name][1]:
                command.add_argument("--"+key.replace("_","-"), type=float, default=argparse.SUPPRESS,
                                     help=DIMENSIONS[key][0]+" (mm)")
        if name == "manufacturing":
            command.add_argument("--stock-margin-mm", type=float, default=3.0,
                                 help="Margin on each stock bounding face, in mm (0.1-500)")
            command.add_argument("--template-spacing-mm", type=float, default=10.0,
                                 help="Gap between full-scale profiles, in mm (5-100)")
            command.add_argument("--template-width-mm", type=float, default=210.0,
                                 help="Nominal template sheet width, in mm (50-5000)")
    motion = sub.add_parser("motion",help="Check rigid slider or three-servo pitch links")
    motion.add_argument("project",type=Path)
    motion.add_argument("--inputs",nargs="+",type=float,required=True,help="Slider mm or three servo angles")
    motion.add_argument("--steps",type=int,default=12)
    motion.add_argument("--solids",action="store_true",help="Check named moving STEP bodies at each closed pose")
    motion.add_argument("--pair",nargs=2,help="Component IDs for continuous relative motion checks with --solids")
    motion.add_argument("--surface-tolerance-mm",type=float,default=0.,help="Allowed deviation per mating face")
    motion.add_argument("--rod-limit",type=float,help="Maximum rod tilt from vertical, in degrees")
    motion.add_argument("--output",required=True,type=Path)
    worker=sub.add_parser("worker",help=argparse.SUPPRESS)
    worker.add_argument("request",type=Path)
    worker.add_argument("response",type=Path)
    args=parser.parse_args(argv)
    try:
        if args.command == "verify-mold":
            from .mold_return import verify as verify_mold
            if args.output.exists() or args.output.is_symlink():
                raise FileExistsError("Choose a new report filename.")
            report = verify_mold(args.source,args.returned,args.surface_mm,args.exchange_mm)
            atomic_write(args.output,json_bytes(report),overwrite=False)
            print(json.dumps(dict(output=str(args.output),status=report["status"],flags=report["flags"])))
            return 2 if report["flags"] else 0
        if args.command == "verify-release":
            from .release import verify_release
            print(json.dumps(verify_release(args.folder, allow_legacy=args.allow_legacy),indent=2))
            return 0
        if args.command=="worker":
            from .jobs import worker_main
            return worker_main(args.request,args.response)
        if args.command in (None,"gui"):
            from .ui import launch
            launch(getattr(args, "project", None), preset=getattr(args, "preset", None))
            return 0
        if args.command == "desktop-smoke":
            import tkinter as tk
            import tempfile
            from .ui import KatanaWindow
            with tempfile.TemporaryDirectory() as temp:
                root = tk.Tk()
                root.withdraw()
                try:
                    app = KatanaWindow(root, preferences_path=Path(temp)/"theme.json")
                    root.update()
                    for mode in ("Light", "Dark"):
                        app.theme_var.set(mode)
                        app.change_theme()
                        if not app.brand_label.cget("image") or not app.viewport.vertices:
                            raise RuntimeError("Missing branding or blade geometry.")
                    editor = app.open_planform_editor()
                    if not editor.handles:
                        raise RuntimeError("Planform handles missing.")
                    editor.destroy()
                    app.close()
                finally:
                    root.destroy()
            print("Desktop smoke passed")
            return 0
        if args.command=="doctor":
            print(json.dumps(doctor(),indent=2))
            return 0
        if args.command=="sample":
            from dataclasses import replace
            if args.output.exists():
                raise FileExistsError(f"Choose a new project filename: {args.output}")
            doc=Document(replace(Project.default(args.preset),display_units=args.units))
            doc.save(args.output,overwrite=False)
            print(f"Saved {args.output}")
            return 0
        if args.command=="reference":
            from .reference_geometry import inspect_reference_geometry
            if args.source.suffix.lower()==".stl" and args.units is None:
                raise ValueError("STL has no units: select --units mm, in or m.")
            doc=Document.open(args.project) if args.project else None
            report=inspect_reference_geometry(args.source,units=args.units or "mm",
                                              project=doc.project if doc else None,
                                              operating_point=doc.operating_point if doc else None)
            if args.output:
                atomic_write(args.output,json_bytes(report),overwrite=False)
            print(json.dumps(report,indent=2))
            return 0
        doc=Document.open(args.project)
        project = doc.project.local_blade() if getattr(args, "blade_only", False) else doc.project
        if args.command=="motion":
            from .motion import sweep
            report = sweep(doc.project,args.inputs,args.steps,rod_limit_deg=args.rod_limit,solids=args.solids,
                           pair=args.pair,surface_tolerance_mm=args.surface_tolerance_mm)
            atomic_write(args.output,json_bytes(report),overwrite=False)
            summary = dict(output=str(args.output),samples=len(report["rows"]),first_issue=report["first_issue"])
            for check in ("spindle_fit","continuous"):
                if check in report:
                    summary[check] = report[check]["status"]
            print(json.dumps(summary))
            return 0
        if args.command=="materials":
            from .layup import schedule
            print(json.dumps(schedule(doc.project), indent=2))
        elif args.command=="validate":
            print(json.dumps({"valid":True,"geometry_hash":doc.project.geometry_hash(),
                              "units":"mm","project":doc.project.name},indent=2))
        elif args.command=="export":
            from .geometry import export_step
            if args.report and (args.report.exists() or args.report.is_symlink()
                                or args.step.resolve()==args.report.resolve() or not args.report.parent.is_dir()):
                raise ValueError("Choose a new report file distinct from STEP in an existing directory.")
            report = export_step(project,args.step,operating_point=doc.operating_point)
            if args.report:
                atomic_write(args.report,json_bytes(report),overwrite=False)
            print(json.dumps(report,indent=2))
        elif args.command=="analyze":
            from .availability import reason
            if reason(doc.project,"bemt"):
                raise ValueError(reason(doc.project,"bemt"))
            from .analysis import solve_hover
            result=solve_hover(doc.project,doc.operating_point).to_dict()
            atomic_write(args.output,json_bytes(result),overwrite=False)
            print(json.dumps({k:result[k] for k in ("thrust_n","torque_nm","power_w","converged")},indent=2))
        elif args.command=="cfd":
            from .cfd import export_cfd_bundle
            print(json.dumps(export_cfd_bundle(doc.project,doc.operating_point,args.output),indent=2))
        elif args.command in BUNDLE_EXPORTS:
            options = getattr(args,"part",None)
            if args.command in TOOL_PACKAGES:
                from .tooling import initial_options, ToolOptions
                defaults = initial_options(args.command, doc.project)
                options = ToolOptions(**{key:getattr(args,key,getattr(defaults,key))
                                         for key in TOOL_PACKAGES[args.command][1]})
            if args.command == "manufacturing":
                from .manufacturing import ManufacturingOptions
                options = ManufacturingOptions(args.stock_margin_mm, args.template_spacing_mm,
                                               args.template_width_mm)
            print(json.dumps(export_design_bundle(args.command, project, args.output,
                                                 doc.operating_point, options=options), indent=2))
        return 0
    except (ValueError,OSError,RuntimeError,KeyError) as exc:
        print(f"Katana: {exc}",file=sys.stderr)
        return 1


if __name__=="__main__":
    raise SystemExit(main())
