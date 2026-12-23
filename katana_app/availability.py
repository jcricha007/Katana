"""Shared command eligibility for the desktop and package service."""


def detailed(p):
    return bool(p.shoulder_radius_mm or p.root_fillet_mm or p.loft_mode != "ruled")


def reason(p, kind):
    from .design_exports import BLADE_PACKAGES
    if p.loop_spacing_mm and kind in {"bemt","openvsp","cad-handoff","airfoil","polar","layup","planform"}:
        return "Closed toroidal loops use their own sections. Use loop CSV or STEP, or switch off closed loops."
    if kind == "bemt" and p.family != "fpv-tri-blade":
        return "Choose a conventional propeller for hover analysis."
    if kind == "openvsp" and p.prop_hand == "left":
        return "OpenVSP needs a right-hand blade. Use STEP for mirrored geometry."
    if kind == "toroidal" and (p.family != "fpv-tri-blade" or p.boss_height_mm or p.bolt_count or p.root_fillet_mm):
        return "A loop study requires a conventional propeller or loop with a plain hub."
    if kind in BLADE_PACKAGES and p.family != "rc-heli-blade":
        return "Select one helicopter blade for this manufacturing package."
    if kind in ("mold-fit", "mold-sweep") and (detailed(p) or p.tip_shape or p.tip_rake_deg > 0):
        return "Use the finished-surface split for trimmed or smooth blades. Relief fitting needs an untrimmed ruled blade."
    if kind in ("mold-fit", "mold-sweep") and any(abs(s.twist_deg)>25 for s in p.stations):
        return "Relief fitting needs section twist within 25 degrees."
    if kind.startswith("layer-"):
        if not p.layers:
            return "Define the material layers first."
        if detailed(p) and kind != "layer-solids":
            return "Choose Ply and core STEP for a detailed blade. Normal and bonded modes require an untrimmed ruled skin."
        if detailed(p) and any(row.start or row.end != 1 for row in p.layers):
            return "Finished-surface ply cuts require full-span layers."
        if kind == "layer-bonded":
            film = p.layers[-1]
            if not (p.fill_material and len(p.layers)>1 and film.kind == "adhesive" and
                    film.side == "both" and not film.start and film.end == 1):
                return "Assign a core and finish with a full-span adhesive layer on both sides."
    return ""
