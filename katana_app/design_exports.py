"""Built-in design exchange commands shared by CLI, desktop and workers."""
from importlib import import_module


BUNDLE_EXPORTS = {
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


def capture_export_options(kind, options=None):
    """Validate live options and return an independent JSON-ready snapshot."""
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
    spec = BUNDLE_EXPORTS[kind]
    module = import_module("." + spec["module"], package=__package__)
    captured = capture_export_options(kind, options)
    kwargs = {"operating_point": operating_point}
    if kind == "manufacturing":
        kwargs["options"] = restore_export_options(kind, captured)
    return getattr(module, spec["function"])(project, output, **kwargs)
