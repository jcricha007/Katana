"""Encapsulated core insert designed from actual trailing-band CAD sections."""
import math

from .cad_sections import LineSection
from .tooling import kernel, single
from .layer_audit import table


def section(solid,query,y,extent):
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Section
    from OCP.gp import gp_Pnt,gp_Dir,gp_Pln
    from OCP.Bnd import Bnd_Box
    from OCP.BRepBndLib import BRepBndLib
    cut = BRepAlgoAPI_Section(solid.wrapped,gp_Pln(gp_Pnt(0,y,0),gp_Dir(0,1,0)),False)
    cut.SetNonDestructive(True)
    cut.Build()
    if not cut.IsDone() or cut.Shape().IsNull():
        raise ValueError("Trailing band section could not be resolved.")
    box = Bnd_Box()
    BRepBndLib.AddOptimal_s(cut.Shape(),box,False,False)
    lo,_,_,hi,_,_ = box.Get()
    def line(f):
        x = lo+f*(hi-lo)
        spans = query.intervals((x,y,0),(0,0,1),extent)
        if len(spans)!=1:
            raise ValueError("Ambiguous trailing insert section.")
        a,b = spans[0]
        return x,(a+b)/2,b-a
    x,z,gap = line(.43)
    left,right = line(.23),line(.63)
    slope = (right[1]-left[1])/(right[0]-left[0])
    return dict(x_mm=x,y_mm=y,z_mm=z,slope=slope,axis_a_mm=.33*(hi-lo)*math.hypot(1.,slope),
                axis_b_mm=.29*gap/math.hypot(1.,slope))


def make_insert(band,project,cover):
    from OCP.BRepOffsetAPI import BRepOffsetAPI_ThruSections
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    cq = kernel()
    if project.fill_density_kg_m3 >= project.layers[-1].density_kg_m3:
        raise ValueError("The insert core must be lighter than the closeout material.")
    query = LineSection(band)
    extent = band.BoundingBox().DiagonalLength*2
    rows = [section(band,query,project.span_mm*(.12+.70*i/28),extent) for i in range(29)]
    for scale in (1.,.84,.67,.5):
        loft = BRepOffsetAPI_ThruSections(True,True)
        loft.CheckCompatibility(False)
        for r in rows:
            wire = cq.Wire.makeEllipse(r["axis_a_mm"]*scale,r["axis_b_mm"]*scale,
                (r["x_mm"],r["y_mm"],r["z_mm"]),(0,1,0),(1,0,r["slope"]))
            loft.AddWire(wire.wrapped)
        loft.Build()
        if not loft.IsDone():
            continue
        plug = single(cq.Shape.cast(loft.Shape()),"Trailing insert")
        # Only shell-to-shell distances detect cover for nested solids.
        if len(band.Shells())!=1 or len(plug.Shells())!=1:
            raise ValueError("Expected closed, simply connected insert and resin band.")
        check = BRepExtrema_DistShapeShape(band.Shells()[0].wrapped,plug.Shells()[0].wrapped)
        if not check.IsDone() or not math.isfinite(check.Value()):
            raise ValueError("Unresolved insert cover.")
        if check.Value() < cover+1.e-5 or not band.isInside(plug.Vertices()[0].Center()):
            continue
        shell = single(band.cut(plug),"Trailing resin jacket")
        if len(shell.Shells())!=2 or not math.isclose(shell.Volume(1.e-8)+plug.Volume(1.e-8),
                                                      band.Volume(1.e-8),rel_tol=1.e-6):
            raise ValueError("The encapsulated insert failed its volume check.")
        return shell,plug,dict(required_cover_mm=cover,source_cover_mm=check.Value(),
                               baseline_volume_mm3=band.Volume(1.e-8),scale=scale),rows
    raise ValueError("No encapsulated insert fits the requested cover. Reduce cover or change edge design.")


def verify_insert(stage,report,rows,pieces,project):
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    jacket,insert = pieces["closeout-trailing"],pieces["trailing-insert"]
    if len(jacket.Shells())!=2 or len(insert.Shells())!=1:
        raise ValueError("The STEP insert lost a closed boundary.")
    outside = jacket.outerShell()
    check = BRepExtrema_DistShapeShape(outside.wrapped,insert.Shells()[0].wrapped)
    if (not check.IsDone() or not math.isfinite(check.Value()) or check.Value()<report["required_cover_mm"]
            or not math.isclose(jacket.Volume(1.e-8)+insert.Volume(1.e-8),
                                report["baseline_volume_mm3"],rel_tol=1.e-6)):
        raise ValueError("STEP insert cover or volume discrepancy.")
    # Interrogate the jacket and core separately on each interior ring.
    resin,core = LineSection(jacket),LineSection(insert)
    extent = jacket.BoundingBox().DiagonalLength*2
    for section_row in rows[1:-1]:
        point = section_row["x_mm"],section_row["y_mm"],section_row["z_mm"]
        intervals = core.intervals(point,(0,0,1),extent)
        strips = resin.intervals(point,(0,0,1),extent)
        if (len(intervals)!=1 or len(strips)!=2 or not intervals[0][0]<0<intervals[0][1] or
                abs(strips[0][1]-intervals[0][0])>.001 or abs(strips[1][0]-intervals[0][1])>.001):
            raise ValueError("Reopened insert does not match its resin jacket.")
    report["matched_sections"] = len(rows)-2
    report["cover_mm"] = check.Value()
    report["mass_saved_g"] = insert.Volume(1.e-8)*(project.layers[-1].density_kg_m3-project.fill_density_kg_m3)*1.e-6
    for r in rows:
        for key in ("axis_a_mm","axis_b_mm"):
            r[key] *= report["scale"]
    table(stage/"insert-sections.csv",rows)
