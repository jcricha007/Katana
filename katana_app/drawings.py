"""Orthographic projections and physical B-rep sections in setup coordinates."""
import csv
from .tooling import kernel, bounds


def project_edges(part, direction):
    from OCP.HLRBRep import HLRBRep_Algo, HLRBRep_HLRToShape
    from OCP.HLRAlgo import HLRAlgo_Projector
    from OCP.gp import gp_Ax2, gp_Pnt, gp_Dir
    from OCP.BRepLib import BRepLib
    hlr = HLRBRep_Algo()
    hlr.Add(part.wrapped)
    hlr.Projector(HLRAlgo_Projector(gp_Ax2(gp_Pnt(),gp_Dir(*direction),gp_Dir(0,1,0))))
    hlr.Update()
    hlr.Hide()
    result = HLRBRep_HLRToShape(hlr)
    paths = []
    for shape in (result.VCompound(),result.OutLineVCompound(),result.Rg1LineVCompound()):
        if shape.IsNull():
            continue
        BRepLib.BuildCurves3d_s(shape, 1e-6)
        for edge in kernel().Shape.cast(shape).Edges():
            points = [(p.x,p.y) for p in edge.sample(.01)[0]]
            if points and edge.IsClosed():
                points.append(points[0])
            if len(points)>1:
                paths.append(points)
    if not paths:
        raise ValueError("No visible edges in CAD projection.")
    return paths


def slices(part, project):
    cq = kernel()
    for label, y in (("A",project.root_bore_offset_mm),("B",project.span_mm*.5),
                     ("C",project.span_mm*.85)):
        face = part.intersect(cq.Face.makePlane(basePnt=(0,y,0),dir=(0,1,0)))
        wires = face.Wires()
        if not wires or not all(w.IsClosed() for w in wires):
            raise ValueError(f"No closed section at {label}.")
        paths = []
        for wire in wires:
            points = [(v.x,v.z) for v in wire.sample(.005)[0]]
            if len(points)<3:
                raise ValueError("Degenerate section.")
            paths.append(points+[points[0]])
        x,_,z,X,_,Z = bounds(face)
        yield label,y,paths,X-x,Z-z


def make_drawings(stage,part,options,record,plane,project):
    import ezdxf
    from .sheet import draw_sheet
    doc = ezdxf.new("R2010")
    doc.units = 4
    model = doc.modelspace()
    views = []
    details = []
    offset = 0.
    for label, y, paths, width, height in slices(part, project):
        layer = "SECTION_"+label
        doc.layers.add(layer)
        low = min(x for path in paths for x,z in path)
        for path in paths:
            model.add_lwpolyline([(x-low+offset,z) for x,z in path[:-1]],close=True,
                                 dxfattribs={"layer":layer})
        details.append(dict(id=label, y_mm=y, width_mm=width, height_mm=height,
                            loops=len(paths),sheet_dx_mm=offset-low))
        offset += width+15
        views.append((f"{label}-{label}   Y = {y:.3f}",paths,width,height))
    doc.saveas(stage/"physical-sections.dxf")
    x,y,z,X,Y,Z = bounds(part)
    elevations = [("PLAN   +Z", project_edges(part,(0,0,1)),Y-y,X-x),
                  ("SIDE   +X", project_edges(part,(1,0,0)),Y-y,Z-z)]
    draw_sheet(stage,record,project,elevations,views,options.tolerance_mm)
    with (stage/"hole-table.csv").open("w",encoding="ascii",newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(("id","setup_x_mm","setup_y_mm","axis","diameter_mm","tolerance_plus_minus_mm"))
        writer.writerow(("ROOT",0,project.root_bore_offset_mm,"Z",project.bore_diameter_mm,options.tolerance_mm))
    record["drawing"] = dict(sections=details, tolerance_mm=options.tolerance_mm,
                             frame="blade setup", section_dxf="1:1 mm, sampled at 0.005 mm deflection")
