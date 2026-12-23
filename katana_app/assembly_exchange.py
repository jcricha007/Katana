"""Verified, named rotor exchange. Geometry is placed once in shaft coordinates."""
import csv
import hashlib
import math
from pathlib import Path
import tempfile

from .cfd import _publish_directory
from .components import components
from .geometry import export_step, _integrate_bodies, FRAME
from .session import json_bytes, SCHEMA_VERSION
from .tooling import bounds, kernel, single


def selection(values):
    if values is None:
        return None
    if (not isinstance(values,(list,tuple)) or not values or len(values)>512 or
            any(not isinstance(v,str) or not v or len(v)>128 for v in values)
            or len(set(values))!=len(values)):
        raise ValueError("Select one or more distinct component IDs.")
    return list(values)


def export_assembly(project, output, operating_point=None, options=None):
    selected = selection(options)
    available = {row["id"] for row in components(project)}
    if selected and set(selected)-available:
        raise ValueError("Unknown component in this design. Available IDs are "+", ".join(sorted(available)))
    dest = Path(output).absolute()
    if dest.exists() or dest.is_symlink():
        raise FileExistsError("Choose a new assembly directory.")
    cq = kernel()
    with tempfile.TemporaryDirectory(prefix=".katana-assembly-",dir=dest.parent) as folder:
        work = Path(folder)
        source = work/"full.step"
        report = export_step(project,source,operating_point=operating_point)
        solids = cq.importers.importStep(str(source)).solids().vals()
        mapped = {}
        _integrate_bodies(solids,report["bodies"],mapped=mapped)
        rows = []
        stage = work/"package"
        stage.mkdir()
        target = stage/"rotor.step"
        assembly = cq.Assembly(name="Katana")
        for label in components(project):
            key = label["id"]
            if selected and key not in selected:
                continue
            body = mapped[key]
            assembly.add(body,name=key)
            rows.append(dict(**label,volume_mm3=body.Volume(1.e-8),bounds_mm=bounds(body),
                             centroid_mm=body.Center().toTuple(),
                             part_to_shaft=[[1,0,0,0],[0,1,0,0],[0,0,1,0],[0,0,0,1]]))
        assembly.export(str(target))
        check = cq.Assembly.importStep(str(target))
        actual = {name:node for name,node in check.objects.items() if node.obj is not None}
        if set(actual) != {item["id"] for item in rows}:
            raise ValueError(f"Component IDs changed on STEP import. Read {list(actual)}.")
        for row in rows:
            node = actual[row["id"]]
            body = single(node.toCompound(),row["id"])
            if (not all(shell.Closed() for shell in body.Shells())
                    or not math.isclose(row["volume_mm3"],body.Volume(1.e-8),rel_tol=1.e-5,abs_tol=1.e-6)
                    or max(abs(a-b) for a,b in zip(bounds(body),row["bounds_mm"]))>.0002):
                raise ValueError(f"STEP validation failed for {row['id']}.")
        result = dict(geometry_hash=report["geometry_hash"],cad_pose_hash=report["cad_pose_hash"],
                      units="mm",solid_count=len(rows),sha256=hashlib.sha256(target.read_bytes()).hexdigest())
        pose = dict(azimuth_deg=project.azimuth_deg,collective_deg=report["collective_deg"],
                    precone_deg=project.precone_deg,root_offset_mm=project.root_offset_mm)
        catalog = stage/"components.csv"
        with catalog.open("w",encoding="utf8",newline="") as fp:
            writer = csv.writer(fp)
            writer.writerow(("id","name","group","centroid_x_mm","centroid_y_mm","centroid_z_mm",
                             "volume_mm3","cad_pose_hash"))
            for row in rows:
                writer.writerow((row["id"],row["name"],row["group"],*row["centroid_mm"],
                                 row["volume_mm3"],report["cad_pose_hash"]))
        manifest = dict(**result,schema="katana.assembly/1",project_schema=SCHEMA_VERSION,
                        project_name=project.name,source_sha256=report["sha256"],file=target.name,
                        included=rows,omitted=sorted(available-{r["id"] for r in rows}),pose=pose,
                        rotor=dict(blade_count=project.blade_count,family=project.family,
                                   hand=report["prop_hand"] or "unspecified",
                                   shaft_origin_mm=[0,0,0],shaft_axis=[0,0,1],
                                   mounting_bore_mm=project.bore_diameter_mm if project.family=="fpv-tri-blade" else None),
                        mount_plane=dict(point_mm=[0,0,-project.hub_thickness_mm/2],normal=[0,0,-1],
                                         basis="Nominal lower hub face" if project.hardware or project.family=="fpv-tri-blade"
                                         else "Reference only, no hub in design"),
                        files={p.name:dict(sha256=hashlib.sha256(p.read_bytes()).hexdigest(),bytes=p.stat().st_size)
                               for p in (target,catalog)},
                        frame=FRAME,placement="STEP shapes are posed in shaft coordinates. Do not reapply pose.",
                        verification="Reimported named solids, matched labels, bounds, closed shells and volumes.")
        (stage/"manifest.json").write_bytes(json_bytes(manifest))
        _publish_directory(stage,dest)
    return dict(result,output=str(dest))
