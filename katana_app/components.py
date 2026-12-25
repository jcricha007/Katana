"""Stable component roles in builder order, independent of STEP entity IDs."""
import re


def components(project):
    from .geometry import plate_bodies, expected_solid_count
    from .hardware import has_spindle_grips
    rows = []

    def add(name, group):
        key = re.sub("[^a-z0-9]+","-",name.lower()).strip("-")
        if not key or any(row["id"] == key for row in rows):
            raise ValueError(f"Component identity conflict for {name}.")
        rows.append(dict(id=key,name=name,group=group))

    if project.family != "rc-heli-blade":
        add("Loop propeller" if project.loop_spacing_mm else "Propeller","Rotor")
    else:
        for i in range(project.blade_count):
            add(f"Blade {i+1}","Blades")
        if has_spindle_grips(project):
            from .hardware import spindle_names
            for name in spindle_names(project):
                add(name,"Head")
        elif project.hardware:
            add("Hub and forks","Head")
            for i in range(project.blade_count):
                add(f"Retention pin {i+1}","Head")
        if project.swashplate:
            for name in plate_bodies(project.swashplate.plate,paired=True):
                add(name,"Controls")
    if len(rows) != expected_solid_count(project):
        raise ValueError("Component count differs from CAD builder.")
    return rows
