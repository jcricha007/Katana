"""Built-in design exchange commands shared by CLI, desktop and workers."""
from importlib import import_module


RELEASE_FIELDS = ("allowance_mm","raw_margin_mm","wall_mm","pin_mm","fit_mm","tolerance_mm")
TOOL_PACKAGES = {
    "mold-exact": ("Finished-surface STEP split and withdrawal", ("flange_mm","wall_mm","pin_mm","fit_mm","cavity_allowance_mm","core_fit_mm","axial_gap_mm","tolerance_mm")),
    "mold-sweep": ("Continuous mold withdrawal study", ("flange_mm","wall_mm","pin_mm","fit_mm",
                    "relief_mm","root_clearance_mm","cap_clearance_mm","axial_gap_mm","tolerance_mm")),
    "layer-insert": ("Bonded stack with encapsulated trailing insert", ("drop_length_mm","closeout_mm","insert_cover_mm")),
    "layer-edge": ("Bonded stack with full-depth edge fill", ("drop_length_mm", "closeout_mm")),
    "layer-bonded": ("Bonded core and edge closeouts", ("drop_length_mm", "closeout_mm")),
    "layer-normal": ("Normal thickness ply STEP study", ("drop_length_mm",)),
    "mold-fit": ("Edge-fitted STEP mold study", ("flange_mm","wall_mm","pin_mm","fit_mm","relief_mm","tolerance_mm")),
    "toroidal": ("Toroidal propeller STEP study", ("loop_spacing_mm","loop_chord_mm")),
    "layer-solids": ("Ply and core STEP study", ("drop_length_mm",)),
    "mold-study": ("Nonplanar STEP study (inspect pull report)", ("flange_mm","wall_mm","pin_mm","fit_mm","split_offset_mm","tolerance_mm")),
    "release": ("Manufacturing review package", RELEASE_FIELDS),
    "release-mold": ("Manufacturing review with mold", RELEASE_FIELDS+("flange_mm",)),
    "release-conformal": ("Manufacturing review with nonplanar mold", RELEASE_FIELDS+("flange_mm",)),
    "drawing": ("Dimensioned drawing and sections", ("tolerance_mm",)),
    "fixture": ("Carrier and drill jig", ("allowance_mm", "raw_margin_mm", "wall_mm", "pin_mm", "fit_mm")),
    "mold": ("Split mold and bore core", ("flange_mm", "wall_mm", "pin_mm", "fit_mm")),
    "mold-conformal": ("Nonplanar mold meshes and bore core", ("flange_mm", "wall_mm", "pin_mm", "fit_mm")),
    "blank": ("Machining blank and stock", ("allowance_mm", "raw_margin_mm")),
}

# Only these exporters take an isolated rotor blade as their workpiece.
BLADE_PACKAGES = (set(TOOL_PACKAGES) - {"toroidal"}) | {"manufacturing"}

BUNDLE_EXPORTS = {
    "assembly": dict(label="Named STEP assembly", help="Export selected or all posed components and shaft datum",
                     module="assembly_exchange", function="export_assembly"),
    "openvsp": {
        "label": "OpenVSP blade exchange",
        "help": "Export blade curves and a reconstruction script for optional OpenVSP",
        "module": "openvsp_exchange",
        "function": "export_openvsp_bundle",
    },
    "manufacturing": {
        "label": "Manufacturing package",
        "help": "Export checked blade/stock STEP, full-scale templates and setup records",
        "module": "manufacturing",
        "function": "export_manufacturing_bundle",
    },
    "cad-handoff": {
        "label": "nTop / USD CAD handoff",
        "help": "Export checked STEP/BREP and construction curves for optional nTop/USD tools",
        "module": "cad_handoff",
        "function": "export_cad_handoff_bundle",
    },
}


for key, (label, dimensions) in TOOL_PACKAGES.items():
    BUNDLE_EXPORTS[key] = dict(label=label, help="Create " + label.lower(),
                               module="tooling", function="export_tooling")
BUNDLE_EXPORTS["toroidal"].update(module="toroidal", function="export_loop")


def capture_export_options(kind, options=None):
    """Validate live options and return an independent JSON-ready snapshot."""
    if kind == "verify-mold":
        from .mold_return import inputs
        return inputs(options)
    if kind == "assembly":
        from .assembly_exchange import selection
        return selection(options)
    if kind == "plate-step":
        from dataclasses import asdict
        from .swashplate import Swashplate, LinkedPlate, TailSlider
        if not isinstance(options, (Swashplate, LinkedPlate, TailSlider)):
            raise ValueError("Choose a validated swashplate.")
        return asdict(options)
    if kind in TOOL_PACKAGES:
        from dataclasses import asdict
        from .tooling import ToolOptions
        options = ToolOptions() if options is None else options
        if not isinstance(options, ToolOptions):
            raise ValueError("Use validated tooling options.")
        return {k:v for k,v in asdict(options).items() if k in TOOL_PACKAGES[kind][1]}
    if kind == "manufacturing":
        from dataclasses import asdict
        from .manufacturing import ManufacturingOptions
        options = ManufacturingOptions() if options is None else options
        if not isinstance(options, ManufacturingOptions):
            raise ValueError("Use validated ManufacturingOptions.")
        return asdict(ManufacturingOptions(**asdict(options)))
    if options is not None:
        raise ValueError("This export does not accept manufacturing options.")
    return None


def restore_export_options(kind, values):
    """Validate worker option records before constructing any output."""
    if kind == "assembly":
        return capture_export_options(kind, values)
    if kind == "plate-step":
        from .swashplate import plate_from_dict
        return plate_from_dict(values)
    if kind in TOOL_PACKAGES:
        from .tooling import ToolOptions
        if not isinstance(values, dict) or set(values) != set(TOOL_PACKAGES[kind][1]):
            raise ValueError("Incomplete tooling options.")
        return ToolOptions(**values)
    if kind == "manufacturing":
        from .manufacturing import ManufacturingOptions
        if not isinstance(values, dict):
            raise ValueError("Manufacturing job options must be an object.")
        expected = {"stock_margin_mm", "template_spacing_mm", "template_width_mm"}
        if set(values) != expected:
            raise ValueError("Manufacturing job options require the three captured dimensions.")
        return ManufacturingOptions(**values)
    if values is not None:
        raise ValueError("This export does not accept manufacturing options.")
    return None


def export_design_bundle(kind, project, output, operating_point=None, options=None):
    """Dispatch only registered built-in exporters; no user-provided code."""
    if kind not in BUNDLE_EXPORTS:
        raise ValueError("Unknown design export.")
    from .availability import reason
    why = reason(project, kind)
    if why:
        if kind in ("layer-bonded","layer-edge","layer-insert"):
            raise RuntimeError(why)
        raise ValueError(why)
    spec = BUNDLE_EXPORTS[kind]
    module = import_module("." + spec["module"], package=__package__)
    captured = capture_export_options(kind, options)
    kwargs = {"operating_point": operating_point}
    if kind in TOOL_PACKAGES:
        kwargs["operation"] = kind
    if kind in ("manufacturing","assembly") or kind in TOOL_PACKAGES:
        kwargs["options"] = restore_export_options(kind, captured)
    return getattr(module, spec["function"])(project, output, **kwargs)
