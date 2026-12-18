"""Manufacturing review sets tied to a single finished STEP and setup."""
import csv
from dataclasses import asdict
import hashlib
import json
from pathlib import Path

from .model import fingerprint
from .pose import cad_pose_hash
from .session import Document, read_record
from .tooling import ToolOptions, make_blank, make_fixture, make_drawings, make_mold, make_conformal


def make_release(stage, part, options, record, plane, project):
    from .manufacturing import ManufacturingOptions, construction_templates, _template_svg, _template_dxf
    for build in (make_blank,make_fixture,make_drawings):
        build(stage,part,options,record,plane,project)
    if record["operation"] == "release-mold":
        make_mold(stage,part,options,record,plane,project)
    elif record["operation"] == "release-conformal":
        make_conformal(stage,part,options,record,plane,project)
        for side, data in record["mold"]["halves"].items():
            record["solids"][f"mold-{side}.stl"] = data
    layout = construction_templates(project,ManufacturingOptions())
    (stage/"construction.svg").write_text(_template_svg(project,layout),encoding="utf8")
    (stage/"construction.dxf").write_text(_template_dxf(layout),encoding="ascii")
    revision = record["package_hash"]
    if project.layers or project.fill_material:
        from .layup import write_schedule
        record["layup"] = write_schedule(stage, project, record["solids"]["finished-blade.step"]["volume_mm3"])
    with (stage/"bom.csv").open("w",newline="",encoding="utf8") as stream:
        writer = csv.writer(stream)
        writer.writerow(("package","file","quantity","role","volume_mm3","material"))
        for name, data in record["solids"].items():
            role = {"finished-blade.step":"finished", "raw-stock.step":"plain stock alternative",
                    "machining-blank.step":"intermediate", "tabbed-carrier.step":"carrier stock alternative"}
            material = "UNSPECIFIED"
            if name == "finished-blade.step" and "layup" in record:
                material = project.fill_material or "Skin schedule in layers.csv"
            writer.writerow((revision,name,1,role.get(name,"tooling"),data["volume_mm3"],material))
        for ply in record.get("layup", {}).get("layers", []):
            writer.writerow((revision,"layers.csv",1,f"Skin layer {ply['order']} ({ply['side']})",
                             ply["area_mm2"]*ply["thickness_mm"],ply["material"]))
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
        + ("Nonplanar review meshes in mm. Check local deviations, pull and registration.\n"
           if record["operation"] == "release-conformal" else
           "Planar mold included. Review continuous release, vents and shrinkage.\n" if "mold" in record
           else "Machining route. No mold included.\n"),encoding="utf8")


def manifest_checksum(record):
    """Cover every recorded value except the checksum itself, independent of key order."""
    payload = {k: v for k, v in record.items() if k != "manifest_sha256"}
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(encoded.encode("utf8")).hexdigest()


def verify_release(folder, *, allow_legacy=False):
    folder = Path(folder)
    manifest = folder/"manifest.json"
    if manifest.is_symlink():
        raise ValueError("Use an original release manifest.")
    data = read_record(manifest)
    if not isinstance(data,dict) or data.get("operation") not in ("release","release-mold","release-conformal"):
        raise ValueError("Select a KATANA release folder.")
    revision = data.get("revision")
    if type(revision) is not int or revision not in (1, 2):
        raise ValueError("Unsupported release revision.")
    if revision == 1:
        if "manifest_sha256" in data or not allow_legacy:
            raise ValueError("Legacy release lacks manifest protection. Regenerate or use --allow-legacy for limited checks.")
    elif data.get("manifest_sha256") != manifest_checksum(data):
        raise ValueError("Release manifest checksum failed.")
    files = data.get("files")
    expected = {"project.katana","finished-blade.step","machining-blank.step","raw-stock.step",
                "fixture-base.step","tabbed-carrier.step","drill-guide.step","physical-sections.dxf",
                "blade-sheet.pdf","blade-sheet.svg","hole-table.csv","inspection.csv","bom.csv",
                "construction.dxf","construction.svg","README.txt"}
    if data["operation"] == "release-mold":
        expected.update(("mold-lower.step","mold-upper.step","bore-core.step"))
    elif data["operation"] == "release-conformal":
        expected.update(("mold-lower.stl","mold-upper.stl","bore-core.step"))
    if "layup_hash" in data:
        expected.add("layers.csv")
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
    if not isinstance(data.get("options"),dict) or set(data["options"]) != set(ToolOptions.__dataclass_fields__)-{"split_offset_mm", "drop_length_mm"}:
        raise ValueError("Invalid release dimensions.")
    options = ToolOptions(**data["options"])
    identity = dict(operation=data["operation"], revision=revision, geometry_hash=doc.project.geometry_hash(),
                    cad_pose_hash=cad_pose_hash(doc.project,doc.operating_point), options=asdict(options))
    identity["options"].pop("split_offset_mm")
    identity["options"].pop("drop_length_mm")
    if doc.project.layers or doc.project.fill_material:
        identity["layup_hash"] = doc.project.material_hash()
    elif "layup_hash" in data:
        raise ValueError("Release layers are absent from the project.")
    if any(data.get(k)!=v for k,v in identity.items()) or fingerprint(identity)!=data.get("package_hash") or data.get("units")!="mm":
        raise ValueError("Release revision does not match the captured project.")
    return dict(package_hash=data["package_hash"], verified_files=len(files),
                manifest_verified=revision == 2)
