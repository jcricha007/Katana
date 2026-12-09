"""Revision-linked finished-part, stock and construction-template packages.

Stock is an enclosing rectangular blank, not a surface offset or toolpath.
Templates are sampled, untwisted construction profiles, not BRep slices.
"""
from __future__ import annotations

import csv
from dataclasses import asdict, dataclass
from html import escape
import hashlib
import io
import math
from pathlib import Path
import tempfile

from . import __version__
from .cfd import _publish_directory
from .geometry import (FRAME, _KERNEL_LOCK, _initialize, _load_gmsh, _measure,
                       export_step, place_blade_point, section_profiles)
from .model import OperatingPoint, Project, finite, fingerprint
from .planform import effective_stations
from .pose import cad_pose_hash, collective_angle
from .session import Document, json_bytes

PACKAGE_REVISION = 2


@dataclass(frozen=True)
class ManufacturingOptions:
    """Per-export dimensions in mm; never modifies the finished blade."""
    stock_margin_mm: float = 3.0
    template_spacing_mm: float = 10.0
    template_width_mm: float = 210.0

    def __post_init__(self):
        finite(self.stock_margin_mm, "Stock margin", .1, 500)
        finite(self.template_spacing_mm, "Template spacing", 5, 100)
        finite(self.template_width_mm, "Template sheet width", 50, 5000)


def _csv_text(header, rows):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(rows)
    return stream.getvalue()


def _profile_thickness(profile):
    """Maximum vertical thickness of the sampled closed contour.

    Upper/lower surface extrema need not have the same X, particularly for a
    cambered global airfoil. Evaluate both sides at every contour breakpoint;
    a piecewise-linear thickness reaches its maximum at one of those points.
    """
    edges = tuple(zip(profile, profile[1:]+profile[:1]))
    maximum = 0.0
    for x in {point[0] for point in profile}:
        ordinates = []
        for (ax, az), (bx, bz) in edges:
            if ax == bx:
                if x == ax:
                    ordinates.extend((az, bz))
            elif min(ax, bx) <= x <= max(ax, bx):
                ordinates.append(az+(bz-az)*(x-ax)/(bx-ax))
        if ordinates:
            maximum = max(maximum, max(ordinates)-min(ordinates))
    return maximum


def _xml_text(value):
    # Accepted project names may contain characters forbidden by XML 1.0.
    # Keep the original name in the project/manifest; replace only its SVG label.
    def valid(c):
        return (c in "\t\n\r" or 0x20 <= ord(c) <= 0xD7FF
                or 0xE000 <= ord(c) <= 0xFFFD or 0x10000 <= ord(c) <= 0x10FFFF)
    return escape("".join(c if valid(c) else "\uFFFD" for c in value))


def construction_templates(project, options=None):
    """Lay out true-size sampled section profiles, without twist or placement.

The returned coordinates are millimetres in SVG's right/down sheet frame.
Profile x=0 is the local quarter-chord construction datum, z=0 the airfoil
reference line. Layout translation is recorded separately from those datums.
"""
    options = ManufacturingOptions() if options is None else options
    if not isinstance(options, ManufacturingOptions):
        raise ValueError("Use validated ManufacturingOptions.")
    rows = []
    gap = options.template_spacing_mm
    x_cursor, y_cursor, row_height = gap, 35.0, 0.0
    sheet_width = max(options.template_width_mm, 120 + 2*gap)
    thicknesses = {}
    for index, (station, (profile, height)) in enumerate(zip(effective_stations(project), section_profiles(project))):
        if profile not in thicknesses:
            thicknesses[profile] = _profile_thickness(profile)
        points = [((x-.25)*station.chord_mm, z*station.chord_mm*station.thickness_ratio/height)
                  for x, z in profile]
        xmin, xmax = min(x for x, _ in points), max(x for x, _ in points)
        zmin, zmax = min(z for _, z in points), max(z for _, z in points)
        width, depth = xmax-xmin, zmax-zmin
        cell_width = max(width, 42.0)
        sheet_width = max(sheet_width, cell_width+2*gap)
        if x_cursor > gap and x_cursor+cell_width+gap > sheet_width:
            x_cursor, y_cursor, row_height = gap, y_cursor+row_height+gap, 0.0
        origin = (x_cursor-xmin, y_cursor+zmax)
        rows.append({"id": f"S{index:03d}", "radius_fraction": station.radius_fraction,
                     "radius_mm": station.radius_fraction*project.span_mm,
                     "chord_mm": station.chord_mm, "twist_deg": station.twist_deg,
                     "thickness_mm": thicknesses[profile]*station.chord_mm*station.thickness_ratio/height,
                     "design_thickness_mm": station.chord_mm*station.thickness_ratio,
                     "profile_height_mm": depth, "sweep_mm": station.sweep_mm,
                     "height_mm": station.dihedral_mm,
                     "sheet_origin_mm": list(origin),
                     "points_mm": [[origin[0]+x, origin[1]-z] for x, z in points],
                     "label_mm": [x_cursor, y_cursor+depth+4]})
        x_cursor += cell_width+gap
        row_height = max(row_height, depth+7)
    return {"width_mm": sheet_width, "height_mm": y_cursor+row_height+gap,
            "sections": rows, "units": "mm", "scale": 1,
            "representation": "sampled untwisted construction profiles; no bore subtraction or tip-rake shear"}


def _template_svg(project, layout):
    width, height = layout["width_mm"], layout["height_mm"]
    lines = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:.9g}mm" height="{height:.9g}mm" viewBox="0 0 {width:.9g} {height:.9g}">',
             f'<title>{_xml_text(project.name)} - construction profiles</title>',
             '<g fill="none" stroke="black" stroke-width="0.15">',
             '<path id="scale-100mm" d="M 10 20 H 110 M 10 18 V 22 M 110 18 V 22"/>']
    for section in layout["sections"]:
        coords = " ".join(f"{x:.9g},{y:.9g}" for x, y in section["points_mm"])
        lines.append(f'<polygon id="{section["id"]}" points="{coords}"/>')
    lines.extend(['</g>', '<g font-family="sans-serif" font-size="2.5" fill="black">',
                  '<text x="10" y="7">UNTWISTED CONSTRUCTION PROFILES — 1:1 mm</text>',
                  '<text x="10" y="12">Print at 100%. Not physical slices, bore contours or toolpaths.</text>',
                  '<text x="10" y="26">100 mm scale check</text>'])
    for section in layout["sections"]:
        x, y = section["label_mm"]
        lines.append(f'<text x="{x:.9g}" y="{y:.9g}">{section["id"]} r/R={section["radius_fraction"]:.5f}</text>')
    return "\n".join(lines+['</g>', '</svg>', ''])


def _template_dxf(layout):
    pairs = [(0, "SECTION"), (2, "HEADER"), (9, "$ACADVER"), (1, "AC1015"),
             (9, "$INSUNITS"), (70, 4), (9, "$MEASUREMENT"), (70, 1),
             (0, "ENDSEC"), (0, "SECTION"), (2, "ENTITIES")]
    for section in layout["sections"]:
        pairs += [(0, "LWPOLYLINE"), (100, "AcDbEntity"), (8, "PROFILES"),
                  (100, "AcDbPolyline"), (90, len(section["points_mm"])), (70, 1)]
        for x, y in section["points_mm"]:
            pairs.extend([(10, f"{x:.12g}"), (20, f"{-y:.12g}")])
        x, y = section["label_mm"]
        pairs += [(0, "TEXT"), (100, "AcDbEntity"), (8, "LABELS"), (100, "AcDbText"),
                  (10, f"{x:.12g}"), (20, f"{-y:.12g}"), (30, 0), (40, 2.5),
                  (1, f'{section["id"]} r/R={section["radius_fraction"]:.5f}')]
    pairs += [(0, "LINE"), (100, "AcDbEntity"), (8, "SCALE_CHECK"),
              (100, "AcDbLine"), (10, 10), (20, -20), (30, 0), (11, 110), (21, -20), (31, 0),
              (0, "ENDSEC"), (0, "EOF")]
    return "\n".join(str(value) for pair in pairs for value in pair)+"\n"


def _export_stock(finished, path, bounds, margin):
    gmsh = _load_gmsh()
    minimum = [bounds[i]-margin for i in range(3)]
    size = [bounds[i+3]-bounds[i]+2*margin for i in range(3)]
    expected_volume = math.prod(size)
    with _KERNEL_LOCK:
        _initialize(gmsh)
        try:
            gmsh.model.add("manufacturing-stock")
            tag = gmsh.model.occ.addBox(*minimum, *size)
            gmsh.model.occ.synchronize()
            _measure(gmsh, (3, tag))
            gmsh.write(str(path))
            gmsh.model.add("stock-readback")
            gmsh.model.occ.importShapes(str(path), highestDimOnly=True)
            gmsh.model.occ.synchronize()
            solids = gmsh.model.getEntities(3)
            if len(solids) != 1:
                raise RuntimeError("Stock STEP must contain one solid.")
            volume, measured_bounds, faces = _measure(gmsh, solids[0])
            expected_bounds = minimum+[minimum[i]+size[i] for i in range(3)]
            if (not math.isclose(volume, expected_volume, rel_tol=1e-8, abs_tol=1e-6)
                    or any(abs(a-b)>1e-5 for a,b in zip(measured_bounds, expected_bounds))):
                raise RuntimeError("Stock STEP readback changed its dimensions or volume.")
            blade = gmsh.model.occ.importShapes(str(finished), highestDimOnly=True)
            if len(blade) != 1 or blade[0][0] != 3:
                raise RuntimeError("Finished STEP must contain one blade solid.")
            outside, _ = gmsh.model.occ.cut(blade, gmsh.model.occ.copy(solids))
            outside_volume = sum(gmsh.model.occ.getMass(dim, tag) for dim, tag in outside if dim==3)
            if outside_volume > 1e-7:
                raise RuntimeError("Finished blade extends outside the stock solid.")
        finally:
            gmsh.finalize()
    return {"path": path.name, "units": "mm", "solid_count": 1,
            "bounds_mm": list(measured_bounds), "size_mm": size,
            "volume_mm3": volume, "face_count": faces,
            "finished_outside_stock_mm3": outside_volume,
            "validation": "independent STEP readback and finished-minus-stock Boolean containment"}


def export_manufacturing_bundle(project, output, operating_point=None, options=None):
    """Publish a complete, new manufacturing-preparation directory atomically."""
    if not isinstance(project, Project):
        raise ValueError("Manufacturing export needs an accepted project.")
    if project.family != "rc-heli-blade" or project.blade_count != 1 or project.hardware:
        raise ValueError("Manufacturing packages currently require one helicopter blade without hub/grip hardware.")
    options = ManufacturingOptions() if options is None else options
    if not isinstance(options, ManufacturingOptions):
        raise ValueError("Use validated ManufacturingOptions.")
    operating = operating_point if operating_point is not None else OperatingPoint()
    if not isinstance(operating, OperatingPoint):
        raise ValueError("Use an accepted OperatingPoint.")
    target = Path(output).absolute()
    if target.exists() or target.is_symlink():
        raise FileExistsError(f"Choose a new manufacturing folder: {target}")
    if not target.parent.is_dir():
        raise FileNotFoundError(f"The destination parent does not exist: {target.parent}")
    layout = construction_templates(project, options)
    geometry_hash = project.geometry_hash()
    pose_hash = cad_pose_hash(project, operating)
    package_hash = fingerprint({"geometry_hash": geometry_hash, "pose_hash": pose_hash,
                                "options": asdict(options), "revision": PACKAGE_REVISION})
    with tempfile.TemporaryDirectory(prefix=".katana-mfg-", dir=target.parent) as folder:
        stage = Path(folder)
        finished = export_step(project, stage/"finished-blade.step", operating_point=operating)
        if (finished.get("geometry_hash") != geometry_hash or finished.get("cad_pose_hash") != pose_hash
                or finished.get("units") != "mm" or finished.get("solid_count") != 1
                or finished.get("sha256") != hashlib.sha256((stage/"finished-blade.step").read_bytes()).hexdigest()):
            raise RuntimeError("Finished blade evidence does not match the captured project.")
        stock = _export_stock(stage/"finished-blade.step", stage/"stock-envelope.step",
                              finished["bounds_mm"], options.stock_margin_mm)
        finished = {**finished, "path": "finished-blade.step"}
        (stage/"project.katana").write_bytes(json_bytes(Document(project,operating).to_dict()))
        (stage/"section-templates.svg").write_text(_template_svg(project,layout), encoding="utf-8")
        (stage/"section-templates.dxf").write_text(_template_dxf(layout), encoding="ascii")
        columns = ("id", "radius_fraction", "radius_mm", "chord_mm", "twist_deg", "thickness_mm", "design_thickness_mm", "profile_height_mm", "sweep_mm", "height_mm")
        (stage/"stations.csv").write_text(_csv_text(columns+ ("sheet_origin_x_mm", "sheet_origin_y_mm"),
            [tuple(section[k] for k in columns)+tuple(section["sheet_origin_mm"]) for section in layout["sections"]]), encoding="utf-8")
        center = place_blade_point(project,(0,project.root_bore_offset_mm,0),collective_deg=collective_angle(operating))
        end = place_blade_point(project,(0,project.root_bore_offset_mm,1),collective_deg=collective_angle(operating))
        axis = tuple(b-a for a,b in zip(center,end))
        (stage/"holes.csv").write_text(_csv_text(
            ("id","diameter_mm","center_x_mm","center_y_mm","center_z_mm","axis_x","axis_y","axis_z","termination"),
            [("ROOT-BORE",project.bore_diameter_mm,*center,*axis,"through finished blade")]), encoding="utf-8")
        (stage/"bom.csv").write_text(_csv_text(
            ("item","stage","quantity","units","volume_mm3","material","file"),
            [("BLADE","finished part",1,"mm",finished["volume_mm3"],"UNSPECIFIED","finished-blade.step"),
             ("STOCK","starting blank",1,"mm",stock["volume_mm3"],"UNSPECIFIED","stock-envelope.step")]), encoding="utf-8")
        setup = {"coordinate_frame": FRAME, "units":"mm", "stock_origin_mm": stock["bounds_mm"][:3],
                 "stock_axes": {"x":[1,0,0],"y":[0,1,0],"z":[0,0,1]},
                 "stock_size_mm":stock["size_mm"], "bore_center_mm":list(center),"bore_axis":list(axis),
                 "stock_origin_note":"minimum XYZ corner in exported coordinates; CAM work offset is not assigned",
                 "pose":{"root_offset_mm":project.root_offset_mm,"precone_deg":project.precone_deg,
                         "azimuth_deg":project.azimuth_deg,"collective_deg":collective_angle(operating)},
                 "template_frame":"local untwisted profile X/Z; SVG right/down sheet coordinates; DXF Y is up",
                 "fixture_status":"No clamping, support tabs or alignment-pin fixture has been generated."}
        (stage/"setup.json").write_bytes(json_bytes(setup))
        (stage/"README.txt").write_text(
            "KATANA MANUFACTURING PREPARATION\n"
            f"Geometry revision: {geometry_hash}\nCAD pose: {pose_hash}\n"
            "finished-blade.step is the checked part; stock-envelope.step is a separate rectangular starting blank.\n"
            "The stock contains the entire captured part pose with the recorded margin on all six bounding faces.\n"
            "This margin is NOT a normal surface allowance. No mold, fixture, supports, toolpaths or feeds are generated.\n"
            "Section templates are full-scale sampled untwisted construction profiles. They omit bore cuts and tip-rake shear,\n"
            "and are not physical BRep slices or finished-part inspection gauges. See stations.csv for twist and offsets.\n"
            "stations.csv distinguishes sampled thickness, chord-times-ratio design thickness, and total profile height.\n"
            "SVG: print at 100% and verify the 100 mm bar. DXF: use millimetres; LABELS and SCALE_CHECK are not cutting paths.\n"
            "Materials, tolerances, manufacturing process and inspection acceptance must be specified before making parts.\n"
            "The BOM lists successive stock/finished stages, not two assembled components.\n", encoding="utf-8")
        files = {p.name:{"sha256":hashlib.sha256(p.read_bytes()).hexdigest(),"bytes":p.stat().st_size}
                 for p in sorted(stage.iterdir()) if p.is_file()}
        manifest = {"type":"katana.manufacturing-package","schema_version":1,"katana_version":__version__,
                    "package_revision":PACKAGE_REVISION,
                    "project_name":project.name,"geometry_hash":geometry_hash,"cad_pose_hash":pose_hash,
                    "package_hash":package_hash,"options":asdict(options),"units":"mm",
                    "finished":finished,"stock":stock,"templates":{
                        k:v for k,v in layout.items() if k!="sections"},"section_count":len(layout["sections"]),
                    "files":files,"status":"manufacturing preparation; process and drawing release not established",
                    "workflow_references":["https://github.com/mccloudaero/rotors","https://github.com/ckelley2/NRT"]}
        (stage/"manifest.json").write_bytes(json_bytes(manifest))
        _publish_directory(stage,target)
    return {"output":str(target),"geometry_hash":geometry_hash,"cad_pose_hash":pose_hash,
            "package_hash":package_hash,"units":"mm","section_count":len(layout["sections"]),
            "stock_size_mm":stock["size_mm"],"finished_volume_mm3":finished["volume_mm3"]}
