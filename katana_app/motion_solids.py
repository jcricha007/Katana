"""Sample contacts on tessellated, identified solids from a validated STEP assembly."""
from itertools import combinations, product
from pathlib import Path
import tempfile
import math

from .motion_pose import point, transforms, guide_capture
from .tail_rotor import is_tail

DEFLECTION_MM = .025
ANGLE_RAD = .15
VOLUME_MM3 = 1.e-5


def common_volume(a,b,relative):
    """Recheck each candidate in the first body's unmeshed CAD frame."""
    import cadquery as cq
    from OCP.gp import gp_Trsf
    move = gp_Trsf()
    move.SetValues(*relative[:3].ravel())
    common = a.intersect(b.moved(cq.Location(move)))
    volume = math.fsum(abs(s.Volume(1.e-8)) for s in common.Solids())
    if not common.isValid() or not math.isfinite(volume):
        raise ValueError("Invalid CAD intersection.")
    return volume



def assembly(project):
    from .geometry import export_step, _integrate_bodies
    from .tooling import kernel
    cq = kernel()
    with tempfile.TemporaryDirectory(prefix="katana-motion-") as folder:
        path = Path(folder)/"neutral.step"
        report = export_step(project,path)
        mapped = {}
        _integrate_bodies(cq.importers.importStep(str(path)).solids().vals(),report["bodies"],mapped=mapped)
        if len(mapped) != len(report["bodies"]):
            raise ValueError("Duplicate STEP body identity in motion study.")
        return mapped


class Mesh:
    def __init__(self, solid):
        import numpy as np
        from OCP.BRepMesh import BRepMesh_IncrementalMesh
        from vtkmodules.util.numpy_support import numpy_to_vtk, numpy_to_vtkIdTypeArray
        from vtkmodules.vtkCommonCore import vtkPoints
        from vtkmodules.vtkCommonDataModel import vtkCellArray, vtkPolyData
        self.solid = solid
        mesher = BRepMesh_IncrementalMesh(solid.wrapped,DEFLECTION_MM,False,ANGLE_RAD,False)
        if not mesher.IsDone():
            raise ValueError("Could not tessellate moving solid.")
        vertices,faces = solid.tessellate(DEFLECTION_MM,ANGLE_RAD)
        xyz = np.array([v.toTuple() for v in vertices])
        if not faces or not np.isfinite(xyz).all():
            raise ValueError("Missing or invalid moving faces.")
        self.anchor = xyz[faces[0][0]]
        self.diagonal = float(np.linalg.norm(xyz.max(axis=0)-xyz.min(axis=0)))
        self.corners = np.asarray(list(product(*zip(xyz.min(axis=0),xyz.max(axis=0)))))
        points = vtkPoints()
        points.SetData(numpy_to_vtk(xyz,deep=True))
        polys = vtkCellArray()
        polys.SetData(numpy_to_vtkIdTypeArray(np.arange(0,3*len(faces)+1,3,dtype=np.int64),deep=True),
                      numpy_to_vtkIdTypeArray(np.asarray(faces,dtype=np.int64).ravel(),deep=True))
        self.data = vtkPolyData()
        self.data.SetPoints(points)
        self.data.SetPolys(polys)

    def bounds(self,pose):
        xyz = self.corners@pose[:3,:3].T+pose[:3,3]
        return xyz.min(axis=0),xyz.max(axis=0)


class Pair:
    """Keep the VTK bounding trees across poses in the first part's frame."""
    def __init__(self,a,b):
        from vtkmodules.vtkCommonMath import vtkMatrix4x4
        from vtkmodules.vtkFiltersModeling import vtkCollisionDetectionFilter
        self.parts = a,b
        self.matrices = [vtkMatrix4x4(),vtkMatrix4x4()]
        self.test = vtkCollisionDetectionFilter()
        for i,mesh in enumerate(self.parts):
            self.test.SetInputData(i,mesh.data)
            self.test.SetMatrix(i,self.matrices[i])
        self.test.SetCollisionModeToFirstContact()
        self.test.SetNumberOfCellsPerNode(4)
        self.test.SetBoxTolerance(0.)
        self.test.SetCellTolerance(0.)
        self.cache = {}

    def check(self,first,second):
        import numpy as np
        relative = np.linalg.inv(first)@second
        key = tuple(relative.round(10).ravel())
        if key not in self.cache:
            self.matrices[1].DeepCopy(relative.ravel())
            self.test.Update()
            if self.test.GetErrorCode():
                raise ValueError("Triangle collision query failed.")
            hit = None
            if self.test.GetNumberOfContacts():
                hit = ("surface",self.test.GetContactsOutput().GetPoint(0))
            else:
                # A small closed solid can lie wholly within another without
                # crossing its triangles. Check a vertex in both local frames.
                a,b = self.parts
                for outer,inner,move in ((a,b,relative),(b,a,np.linalg.inv(relative))):
                    # A rotated bounding diagonal is at most sqrt(3) times
                    # the enclosed body's diameter.
                    if outer.diagonal+2*DEFLECTION_MM < inner.diagonal/math.sqrt(3):
                        continue
                    witness = point(move,inner.anchor)
                    if outer.solid.isInside(tuple(witness),1.e-7):
                        hit = ("inside",witness if outer is a else a.anchor)
                        break
            if hit:
                a,b = self.parts
                try:
                    volume = common_volume(a.solid,b.solid,relative)
                except Exception as exc:
                    raise ValueError(f"Unresolved solid intersection: {exc}") from exc
                hit = (*hit,volume)
            self.cache[key] = hit
        hit = self.cache[key]
        if hit:
            return dict(kind=hit[0],point_mm=point(first,hit[1]).tolist(),overlap_mm3=hit[2])


class ContactStudy:
    def __init__(self,solids):
        self.meshes = {key:Mesh(solid) for key,solid in solids.items()}
        self.pairs = {}
        self.count = 0

    def contacts(self,poses):
        if set(self.meshes) != set(poses):
            raise ValueError("Unmapped moving component IDs: "+", ".join(sorted(set(self.meshes)^set(poses))))
        boxes = {key:m.bounds(poses[key]) for key,m in self.meshes.items()}
        contacts = []
        for a,b in combinations(sorted(boxes),2):
            amin,amax = boxes[a]
            bmin,bmax = boxes[b]
            if (amin>bmax+1.e-8).any() or (bmin>amax+1.e-8).any():
                continue
            if (a,b) not in self.pairs:
                self.pairs[a,b] = Pair(self.meshes[a],self.meshes[b])
            try:
                hit = self.pairs[a,b].check(poses[a],poses[b])
            except (ValueError,RuntimeError) as exc:
                raise ValueError(f"{a} / {b}: {exc}") from exc
            self.count += 1
            if hit:
                contacts.append(dict(pair=[a,b],**hit))
        return contacts


def wireframes(study):
    """Compact neutral STEP edge runs for the desktop. Never used in the collision test."""
    result = {}
    for name,mesh in study.meshes.items():
        lines = []
        for edge in mesh.solid.Edges():
            if edge.Length() < 1.e-7:
                continue
            points = edge.sample(.08)[0]
            if edge.IsClosed() and points:
                points.append(points[0])
            lines.append([[round(c,6) for c in p.toTuple()] for p in points])
        result[name] = lines
    return result


def check_solids(project,report, *, preview=False,pair=None,tolerance=0.):
    """Annotate the same signed poses as the rod study without editing the project."""
    study = ContactStudy(assembly(project))
    baseline = None
    tested = unresolved = 0
    first = None
    for index,row in enumerate(report["rows"]):
        if "clearance_mm" not in row:
            continue
        try:
            poses = transforms(project,row)
            if project.hardware.travel_fit and not is_tail(project):
                row["guide_margin_mm"] = guide_capture(project,poses)
            contacts = study.contacts(poses)
        except (RuntimeError,ValueError) as exc:
            row.update(solid_status="unresolved",solid_error=str(exc))
            unresolved += 1
            continue
        if index == 0:
            baseline = {tuple(c["pair"]):c["overlap_mm3"] for c in contacts}
        if baseline is None:
            row.update(solid_status="unresolved",solid_error="No neutral assembly reference.")
            unresolved += 1
            continue
        for c in contacts:
            key = tuple(c["pair"])
            c["at_neutral"] = key in baseline
            c["interference"] = c["overlap_mm3"] > VOLUME_MM3
            c["increased"] = c["overlap_mm3"] > baseline.get(key,0.)+VOLUME_MM3
        contacts.sort(key=lambda c:(not c["increased"],c["at_neutral"],-c["overlap_mm3"]))
        introduced = sum(not c["at_neutral"] or c["increased"] for c in contacts)
        clashes = sum(c["interference"] for c in contacts)
        row.update(solid_status="interference" if clashes else "new contact" if introduced else "mating" if contacts else "clear",
                   contacts=contacts,new_contacts=introduced,interferences=clashes)
        if row.get("guide_margin_mm",1.) <= 0:
            row.update(solid_status="guide limit",solid_error="Guide ball leaves the usable rail face.")
        if (introduced or clashes) and first is None:
            first = row
        tested += 1
    margins = [r["guide_margin_mm"] for r in report["rows"] if "guide_margin_mm" in r]
    report["solids"] = dict(articulated_hardware=project.hardware.travel_fit,
        guide_limit_poses=sum(m<=0 for m in margins),minimum_guide_margin_mm=min(margins,default=None),
        body_ids=sorted(study.meshes),tested_poses=tested,
        unresolved_poses=unresolved,unreachable_poses=len(report["rows"])-tested-unresolved,
        neutral_pairs=sorted(map(list,baseline or {})),candidate_checks=study.count,
        interference_poses=sum(bool(r.get("interferences")) for r in report["rows"]),
        overlap_limit_mm3=VOLUME_MM3,
        new_contact_poses=sum(bool(r.get("new_contacts")) for r in report["rows"]),
        deflection_mm=DEFLECTION_MM,angular_deflection_rad=ANGLE_RAD,
        triangles=sum(m.data.GetNumberOfCells() for m in study.meshes.values()))
    if pair is not None:
        from .continuous_motion import inspect
        report["continuous"] = inspect(project,report["rows"],study.meshes,pair,2*tolerance)
    if preview:
        report["_wireframes"] = wireframes(study)
    report["first_solid_contact"] = first
    flagged = next((r for r in report["rows"] if r["status"]!="closed" or
                    r.get("solid_status") in ("unresolved","guide limit") or r.get("new_contacts") or r.get("interferences")),None)
    if flagged is None and report.get("continuous",{}).get("status")=="HOLD":
        index = next((it["start_row"] for it in report["continuous"]["intervals"] if it["status"]!="clear"),0)
        flagged = report["rows"][index]
    report["first_issue"] = flagged
    note = ""
    if is_tail(project):
        note = ("Tail grips and pins feather with each blade. " if project.hardware.travel_fit
                else "Tail forks and pins follow the hub. ")
    elif margins:
        note = f"Minimum guide margin {min(margins):.3f} mm. "
    report["scope"] = ("Neutral STEP, sampled rigid motion. Gap is for rods and mast only. "
                       "Triangle candidates checked by CAD volume. Neutral contacts include mating faces. "
                       + note +
                       "Scissors use outboard knees and links use minimal twist. No continuous collision guarantee.")
    return report
