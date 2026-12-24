"""Full-axial-depth sections and a continuous passage through a toroidal bend."""
import math

from .tooling import kernel


def _projection(shape, station=None):
    """Project the material cut by an axial plane onto its in-plane horizontal axis."""
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Section
    from OCP.BRepBndLib import BRepBndLib
    from OCP.Bnd import Bnd_Box
    from OCP.gp import gp_Pln, gp_Pnt, gp_Dir

    if station is None:
        plane,dim = gp_Pln(gp_Pnt(0,0,0),gp_Dir(1,0,0)),1
    else:
        plane,dim = gp_Pln(gp_Pnt(0,station,0),gp_Dir(0,1,0)),0
    section = BRepAlgoAPI_Section(shape.wrapped,plane,False)
    section.SetNonDestructive(True)
    section.Build()
    if not section.IsDone():
        raise ValueError("Unresolved axial plane in loop bend.")
    cut = kernel().Shape.cast(section.Shape())
    spans = []
    # Along a continuous curve every projected coordinate between its extrema
    # is occupied at some Z. Include tangencies and all disconnected material.
    for item in cut.Edges()+cut.Vertices():
        box = Bnd_Box()
        BRepBndLib.AddOptimal_s(item.wrapped,box,False,False)
        limits = box.Get()
        lo,hi = limits[dim],limits[dim+3]
        if not (math.isfinite(lo) and math.isfinite(hi) and lo <= hi):
            raise ValueError("Invalid section bounds in loop bend.")
        spans.append((lo,hi))
    merged = []
    for lo,hi in sorted(spans):
        if merged and lo <= merged[-1][1]+.0001:
            merged[-1][1] = max(merged[-1][1],hi)
        else:
            merged.append([lo,hi])
    return merged


def _passage(shape,rows,arm_width,extent):
    """Challenge one connected stepped passage, including the spaces between cuts."""
    # Each strip uses at most 80 percent of the smaller centered opening at
    # its ends. Overlap the existing straight passage by 0.001 mm.
    right = []
    strips = []
    for first,last in zip(rows,rows[1:]):
        start = first["radius_mm"]-(.002 if not right else 0.)
        stop = last["radius_mm"]
        width = min(arm_width,.8*first["centered_mm"],.8*last["centered_mm"])
        half = width/2
        if right and abs(right[-1][0]-half) < 1.e-6:
            half = right[-1][0]
            right.pop()
        else:
            right.append((half,start))
        right.append((half,stop))
        strips.append(dict(start_mm=start,end_mm=stop,width_mm=2*half))
    outline = right+[(-x,y) for x,y in reversed(right)]
    tool = kernel().Workplane("XY",origin=(0,0,-extent/2)).polyline(outline).close().extrude(extent).val()
    intrusion = shape.intersect(tool)
    if not intrusion.isValid() or intrusion.Solids():
        raise ValueError("The full-depth bend passage is obstructed between sections.")
    return strips


def measure(shape,angle,hub,bend,mid_end,arm_width,extent):
    """Use a local frame on the reopened STEP so left/right follow the saved hand."""
    local = shape.rotate((0,0,0),(0,0,1),-angle)
    center = [(lo,hi) for lo,hi in _projection(local) if hi > hub+.001]
    if len(center)!=1 or center[0][0] <= bend or center[0][0] > mid_end+.001:
        raise ValueError("Disconnected obstruction or unresolved closure on the bend centerline.")
    end = center[0][0]
    rows = []
    for fraction in (0.,.25,.50,.75,.90,.95,.99):
        radius = bend+(end-bend)*fraction
        occupied = _projection(local,radius)
        left = max((v for _,v in occupied if v<0),default=None)
        right = min((u for u,_ in occupied if u>0),default=None)
        if left is None or right is None or any(u<=0<=v for u,v in occupied):
            raise ValueError(f"Blocked or unresolved full-depth bend at {radius:.5f} mm.")
        rows.append(dict(fraction=fraction,radius_mm=radius,left_mm=left,right_mm=right,
                         opening_mm=right-left,centered_mm=2*min(-left,right)))
    strips = _passage(local,rows,arm_width,extent)
    return dict(closure_radius_mm=end,midplane_closure_mm=mid_end,sections=rows,
                strips=strips,verified_to_mm=strips[-1]["end_mm"],
                verified_passage_mm=min(s["width_mm"] for s in strips))
