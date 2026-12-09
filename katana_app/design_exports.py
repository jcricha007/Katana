"""Built-in design exchange commands shared by CLI, desktop and workers."""
from importlib import import_module


BUNDLE_EXPORTS = {
    "openvsp": {
        "label": "OpenVSP blade exchange",
        "help": "Export blade curves and a reconstruction script for optional OpenVSP",
        "module": "openvsp_exchange",
        "function": "export_openvsp_bundle",
    },
}


def export_design_bundle(kind, project, output, operating_point=None):
    """Dispatch only registered built-in exporters; no user-provided code."""
    if kind not in BUNDLE_EXPORTS:
        raise ValueError("Unknown design export.")
    spec = BUNDLE_EXPORTS[kind]
    module = import_module("." + spec["module"], package=__package__)
    return getattr(module, spec["function"])(project, output, operating_point=operating_point)
