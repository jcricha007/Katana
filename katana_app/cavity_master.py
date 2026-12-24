"""An independent, relieved cutting solid using the blade's own loft and trims."""
from dataclasses import replace
from pathlib import Path
import math
import tempfile

from .geometry import (_KERNEL_LOCK, _build_solid, _initialize, _load_gmsh, sample_sections,
                       section_profiles)
from .tooling import single, kernel


def expanded_sections(project, allowance):
    """Expand the chord and both skins while retaining a single rounded nose."""
    result = []
    for row,(profile,_) in zip(sample_sections(project),section_profiles(project)):
        nose = min(range(len(profile)),key=lambda i:profile[i][0])
        if nose in (0,len(profile)-1) or abs(profile[0][0]-profile[-1][0]) > 1.e-7:
            raise ValueError("Cavity allowance needs paired sections with a finite trailing edge.")
        points = []
        for index,((x,y,z),(u,_)) in enumerate(zip(row,profile)):
            # Fade the extra depth over the first half percent of chord.
            # Span allowance is already present in the extended project.
            factor = min(1.,math.sqrt(max(0.,u)/.005)) if index!=nose else 0.
            points.append((x+allowance*(2*u-1),y,
                           z+math.copysign(allowance*factor,nose-index)))
        result.append(tuple(points))
    return tuple(result)


def relieved_master(project, allowance):
    """Build the cutter in local coordinates without modifying the design."""
    if project.airfoil.kind=="legacy-ellipse" and not project.airfoil_sections:
        raise ValueError("Use a coordinate airfoil before adding finished-surface cavity allowance.")
    extended = replace(project, span_mm=project.span_mm+2*allowance,
                       bore_diameter_mm=project.bore_diameter_mm-2*allowance,
                       root_bore_offset_mm=project.root_bore_offset_mm+allowance)
    sections = expanded_sections(extended,allowance)
    gmsh = _load_gmsh()
    with _KERNEL_LOCK, tempfile.TemporaryDirectory(prefix="katana-master-") as tmp:
        path = Path(tmp)/"cutter.brep"
        _initialize(gmsh)
        try:
            gmsh.model.add("relieved-cavity")
            _build_solid(gmsh,extended,sections=sections)
            gmsh.write(str(path))
        finally:
            gmsh.finalize()
        master = single(kernel().Shape.importBrep(str(path)),"Relieved cavity master")
        return master.translate((0,-allowance,0))
