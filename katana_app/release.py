"""Manufacturing review sets tied to a single finished STEP and setup."""
import csv
from dataclasses import asdict
import hashlib
from pathlib import Path

from .model import fingerprint
from .pose import cad_pose_hash
from .session import Document, read_record
from .tooling import ToolOptions, make_blank, make_fixture, make_drawings, make_mold


def make_release(stage, part, options, record, plane, project):
    from .manufacturing import ManufacturingOptions, construction_templates, _template_svg, _template_dxf
    for build in (make_blank,make_fixture,make_drawings):
        build(stage,part,options,record,plane,project)
    if record["operation"] == "release-mold":
        make_mold(stage,part,options,record,plane,project)
    layout = construction_templates(project,ManufacturingOptions())
    (stage/"construction.svg").write_text(_template_svg(project,layout),encoding="utf8")
    (stage/"construction.dxf").write_text(_template_dxf(layout),encoding="ascii")
    revision = record["package_hash"]
    with (stage/"bom.csv").open("w",newline="",encoding="utf8") as stream:
        writer = csv.writer(stream)
        writer.writerow(("package","file","quantity","role","volume_mm3","material"))
        for name, data in record["solids"].items():
            role = {"finished-blade.step":"finished", "raw-stock.step":"plain stock alternative",
                    "machining-blank.step":"intermediate", "tabbed-carrier.step":"carrier stock alternative"}
            writer.writerow((revision,name,1,role.get(name,"tooling"),data["volume_mm3"],"UNSPECIFIED"))
        for operation, count in (("fixture",2),("mold",3)):
            if operation in record:
                writer.writerow((revision,"",count,f"{operation} pins DIA {options.pin_mm:g} mm","","UNSPECIFIED"))
    with (stage/"inspection.csv").open("w",newline="",encoding="utf8") as stream:
        writer = csv.writer(stream)
        writer.writerow(("package","feature","nominal_mm","lower_mm","upper_mm","measured_mm","inspector"))
        items = [("Bore diameter",project.bore_diameter_mm),("Bore Y",project.root_bore_offset_mm)]
        for section in record["drawing"]["sections"]:
            for key in ("width_mm","height_mm"):
                items.append((section["id"]+" "+key,section[key]))
        for feature, value in items:
            writer.writerow((revision,feature,value,value-options.tolerance_mm,value+options.tolerance_mm,"",""))
    (stage/"README.txt").write_text(
        f"KATANA  /  MANUFACTURING REVIEW  /  {revision}\n"
        "All lengths in mm. STEP files share the captured pose. See manifest.setup for the blade frame.\n"
        "The BOM includes alternatives and process stages. Do not sum these as an assembly.\n"
        "Construction sheets are untwisted profiles. Physical sections are cut from the finished solid.\n"
        "Copy inspection.csv outside this folder before recording measurements. Tolerances are proposed.\n"
        "Review stock, locating hardware, fits, clamping, materials and tool access before production.\n"
        + ("Planar mold included. Review continuous release, vents and shrinkage.\n" if "mold" in record
           else "Machining route. No mold included.\n"),encoding="utf8")


def verify_release(folder):
    folder = Path(folder)
    manifest = folder/"manifest.json"
    if manifest.is_symlink():
        raise ValueError("Use an original release manifest.")
    data = read_record(manifest)
    if not isinstance(data,dict) or data.get("operation") not in ("release","release-mold"):
        raise ValueError("Select a KATANA release folder.")
    files = data.get("files")
    expected = {"project.katana","finished-blade.step","machining-blank.step","raw-stock.step",
                "fixture-base.step","tabbed-carrier.step","drill-guide.step","physical-sections.dxf",
                "blade-sheet.pdf","blade-sheet.svg","hole-table.csv","inspection.csv","bom.csv",
                "construction.dxf","construction.svg","README.txt"}
    if data["operation"] == "release-mold":
        expected.update(("mold-lower.step","mold-upper.step","bore-core.step"))
    if (not isinstance(files,dict) or set(files) != expected or
            {p.name for p in folder.iterdir()} != expected | {"manifest.json"}):
        raise ValueError("Release inventory changed.")
    for name in expected:
        p = folder/name
        if p.is_symlink() or not p.is_file():
            raise ValueError(f"Invalid release file: {name}")
        with p.open("rb") as stream:
            digest = hashlib.file_digest(stream,"sha256").hexdigest()
        if files[name] != {"bytes":p.stat().st_size,"sha256":digest}:
            raise ValueError(f"Changed release file: {name}")
    doc = Document.from_dict(read_record(folder/"project.katana"))
    if not isinstance(data.get("options"),dict) or set(data["options"]) != set(ToolOptions.__dataclass_fields__):
        raise ValueError("Invalid release dimensions.")
    options = ToolOptions(**data["options"])
    identity = dict(operation=data["operation"], revision=1, geometry_hash=doc.project.geometry_hash(),
                    cad_pose_hash=cad_pose_hash(doc.project,doc.operating_point), options=asdict(options))
    if any(data.get(k)!=v for k,v in identity.items()) or fingerprint(identity)!=data.get("package_hash") or data.get("units")!="mm":
        raise ValueError("Release revision does not match the captured project.")
    return dict(package_hash=data["package_hash"],verified_files=len(files))
