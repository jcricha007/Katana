"""Undoable project sessions and crash-safe native project persistence."""
from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
import tempfile
import uuid

from .model import Project, OperatingPoint, fingerprint

SCHEMA_VERSION = 26
MAX_PROJECT_BYTES = 16*1024*1024


def atomic_write(path, data, *, overwrite=True):
    """Publish complete bytes. Failed writes never truncate an existing target."""
    path=Path(path)
    if not path.parent.is_dir():
        raise ValueError(f"The destination folder does not exist: {path.parent}")
    fd, temporary=tempfile.mkstemp(prefix=f".{path.name}.",suffix=".tmp",dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        if overwrite:
            os.replace(temporary,path)
        else:
            if os.name == "nt":
                # Windows rename refuses an existing target, without requiring link privileges.
                os.rename(temporary,path)
            else:
                os.link(temporary,path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def json_bytes(data):
    return (json.dumps(data,indent=2,allow_nan=False)+"\n").encode("utf-8")


def read_record(path):
    return read_bounded_json(path, MAX_PROJECT_BYTES, "Project")


def read_bounded_json(path, limit, label):
    with Path(path).open("rb") as stream:
        raw = stream.read(limit+1)
    if len(raw) > limit:
        raise ValueError(f"{label} exceeds the {limit // (1024*1024)} MiB input budget.")
    try:
        def unique_pairs(pairs):
            result={}
            for key,value in pairs:
                if key in result:
                    raise ValueError(f"Duplicate JSON field: {key}")
                result[key]=value
            return result
        record=json.loads(raw,object_pairs_hook=unique_pairs,
                          parse_constant=lambda v: (_ for _ in ()).throw(ValueError(f"Invalid number: {v}")))
    except (UnicodeError,json.JSONDecodeError) as exc:
        raise ValueError(f"Could not read project JSON: {exc}") from exc
    if not isinstance(record,dict):
        raise ValueError("A Katana project must be a JSON object.")
    return record


@dataclass(frozen=True)
class Snapshot:
    project: Project
    operating_point: OperatingPoint


class Document:
    def __init__(self,project=None,operating_point=None):
        self.project=project if project is not None else Project.default()
        self.operating_point=operating_point if operating_point is not None else OperatingPoint()
        self.project_id=str(uuid.uuid4())
        self.path=None
        self.results=[]
        self._undo=[]
        self._redo=[]
        self._saved=None
        self.source_schema = SCHEMA_VERSION
        self._recovery_id=uuid.uuid4().hex
        self._recovery_source=None

    @property
    def dirty(self):
        return self._saved!=fingerprint(self.to_dict())

    @property
    def can_undo(self):
        return bool(self._undo)

    @property
    def can_redo(self):
        return bool(self._redo)

    def apply(self,project=None,operating_point=None):
        accepted=Snapshot(project if project is not None else self.project,
                          operating_point if operating_point is not None else self.operating_point)
        if not isinstance(accepted.project,Project) or not isinstance(accepted.operating_point,OperatingPoint):
            raise ValueError("Invalid project or operating point.")
        previous=Snapshot(self.project,self.operating_point)
        if accepted==previous:
            return False
        self._undo.append(previous)
        self._undo=self._undo[-100:]
        self._redo.clear()
        self.project,self.operating_point=accepted.project,accepted.operating_point
        return True

    def undo(self):
        if not self._undo:
            return False
        self._redo.append(Snapshot(self.project,self.operating_point))
        previous=self._undo.pop()
        self.project,self.operating_point=previous.project,previous.operating_point
        return True

    def redo(self):
        if not self._redo:
            return False
        self._undo.append(Snapshot(self.project,self.operating_point))
        subsequent=self._redo.pop()
        self.project,self.operating_point=subsequent.project,subsequent.operating_point
        return True

    def to_dict(self):
        return {"schema_version":SCHEMA_VERSION,"application":"Katana","units":"mm",
                "project_id":self.project_id,"project":self.project.to_dict(),
                "operating_point":self.operating_point.to_dict(),"results":self.results}

    @classmethod
    def from_dict(cls,record):
        if not isinstance(record,dict):
            raise ValueError("Invalid project record.")
        if record.get("schema_version") in (1,2):
            return cls(Project.from_legacy(record))
        if record.get("schema_version") == 3:
            record = dict(record)
            record["project"] = dict(record["project"])
            for key, value in (("planform_interpolation", "linear"), ("curve_subdivisions", 4), ("tip_rake_deg", 0)):
                if key in record["project"]:
                    raise ValueError("Unexpected design control in schema 3.")
                record["project"][key] = value
            record["schema_version"] = 4
        if record.get("schema_version") == 4:
            record = dict(record)
            record["project"] = dict(record["project"])
            if "airfoil_sections" in record["project"]:
                raise ValueError("Unexpected airfoil keyframes in schema 4.")
            record["project"]["airfoil_sections"] = []
            record["schema_version"] = 5
        if record.get("schema_version") == 5:
            record = dict(record)
            record["project"] = dict(record["project"])
            for key, value in (("twist_axis_fraction", .25), ("root_offset_mm", 0), ("precone_deg", 0), ("azimuth_deg", 0)):
                if key in record["project"]:
                    raise ValueError("Unexpected assembly control in schema 5.")
                record["project"][key] = value
            record["schema_version"] = 6
        if record.get("schema_version") == 6:
            record = dict(record)
            record["project"] = dict(record["project"])
            if "reference_image" in record["project"]:
                raise ValueError("Unexpected reference in schema 6.")
            record["project"]["reference_image"] = None
            record["schema_version"] = 7
        if record.get("schema_version") == 7:
            record = dict(record)
            record["project"] = dict(record["project"])
            if "tip_shape" in record["project"]:
                raise ValueError("Unexpected tip shape in schema 7.")
            record["project"]["tip_shape"] = None
            record["schema_version"] = 8
        if record.get("schema_version") == 8:
            record = dict(record)
            record["project"] = dict(record["project"])
            if "hardware" in record["project"]:
                raise ValueError("Unexpected hardware in schema 8.")
            record["project"]["hardware"] = None
            record["schema_version"] = 9
        if record.get("schema_version") == 9:
            record = dict(record)
            record["project"] = dict(record["project"])
            if "polar_data" in record["project"]:
                raise ValueError("Unexpected polar data in schema 9.")
            record["project"]["polar_data"] = None
            record["schema_version"] = 10
        if record.get("schema_version") == 10:
            record = dict(record)
            record["project"] = dict(record["project"])
            if record["project"].get("loft_mode", "ruled") != "ruled":
                raise ValueError("Unexpected smooth loft in an earlier project.")
            record["project"]["loft_mode"] = "ruled"
            record["schema_version"] = 11
        if record.get("schema_version") == 11:
            record = dict(record)
            record["project"] = dict(record["project"])
            if record["project"].get("swashplate") is not None:
                raise ValueError("Unexpected swashplate in an earlier project.")
            record["project"]["swashplate"] = None
            record["schema_version"] = 12
        if type(record.get("schema_version")) is int and record["schema_version"] == 12:
            record = dict(record)
            if not isinstance(record.get("project"), dict):
                raise ValueError("Missing or invalid project data.")
            mount = record["project"].get("swashplate")
            plate = mount.get("plate") if isinstance(mount, dict) else None
            if isinstance(plate, dict) and {"guide_gap_mm", "base_thickness_mm"}.intersection(plate):
                raise ValueError("Unexpected guided head in an earlier project.")
            record["schema_version"] = 13
        if type(record.get("schema_version")) is int and record["schema_version"] == 13:
            if not isinstance(record.get("project"), dict):
                raise ValueError("Missing or invalid project data.")
            project = dict(record["project"])
            for key in ("layers", "fill_material", "fill_density_kg_m3", "root_fillet_mm", "tangent_scale", "boss_radius_mm",
                        "boss_height_mm", "bolt_count", "bolt_pcd_mm", "bolt_diameter_mm", "bolt_phase_deg"):
                default = Project.__dataclass_fields__[key].default
                if project.get(key, default) != default and not (key == "layers" and project[key] == []):
                    raise ValueError(f"Unexpected {key} in an earlier project.")
                project[key] = default
            record = dict(record, project=project, schema_version=14)
        if type(record.get("schema_version")) is int and record["schema_version"] == 14:
            project = record.get("project")
            if not isinstance(project, dict) or project.get("shoulder_radius_mm", 0) != 0:
                raise ValueError("Invalid earlier shoulder geometry.")
            record = dict(record, project=dict(project, shoulder_radius_mm=0), schema_version=15)
        if type(record.get("schema_version")) is int and record["schema_version"] == 15:
            project = record.get("project")
            if not isinstance(project, dict) or project.get("prop_hand", "right") != "right":
                raise ValueError("Invalid earlier propeller handedness.")
            record = dict(record, project=dict(project, prop_hand="right"), schema_version=16)
        if type(record.get("schema_version")) is int and record["schema_version"] == 16:
            from .layup import PROPERTIES
            project = record.get("project")
            if not isinstance(project,dict) or not isinstance(project.get("layers"), (tuple,list)) or any(
                    not isinstance(p,dict) or set(PROPERTIES).intersection(p) for p in project["layers"]):
                raise ValueError("Invalid earlier material record.")
            record = dict(record,schema_version=17)
        if type(record.get("schema_version")) is int and record["schema_version"] == 17:
            project = record.get("project")
            defaults = dict(loop_spacing_mm=0,loop_chord_mm=0,return_twist_deg=0)
            if not isinstance(project,dict) or any(project.get(k,0)!=0 for k in defaults):
                raise ValueError("Invalid earlier propeller loop settings.")
            record = dict(record,project=dict(project,**defaults),schema_version=18)
        if type(record.get("schema_version")) is int and record["schema_version"] == 18:
            project = record.get("project")
            if not isinstance(project, dict) or not isinstance(project.get("layers"), (tuple, list)) or any(
                    not isinstance(p, dict) or "kind" in p for p in project["layers"]):
                raise ValueError("Invalid earlier layer role.")
            record = dict(record, schema_version=19)
        if type(record.get("schema_version")) is int and record["schema_version"] == 19:
            project = record.get("project")
            if not isinstance(project, dict) or project.get("shoulder_style", "circular") != "circular":
                raise ValueError("Invalid earlier shoulder style.")
            record = dict(record, project=dict(project, shoulder_style="circular"), schema_version=20)
        if type(record.get("schema_version")) is int and record["schema_version"] == 20:
            from .model import LOOP_PROFILE_FIELDS
            project = record.get("project")
            defaults = dict.fromkeys(LOOP_PROFILE_FIELDS, 0)
            if not isinstance(project, dict) or any(project.get(k, 0) != 0 for k in defaults):
                raise ValueError("Invalid earlier loop profiles.")
            record = dict(record, project=dict(project, **defaults), schema_version=21)
        if type(record.get("schema_version")) is int and record["schema_version"] == 21:
            project = record.get("project")
            if not isinstance(project, dict):
                raise ValueError("Missing or invalid project data.")
            mount = project.get("swashplate")
            plate = mount.get("plate") if isinstance(mount, dict) else None
            if isinstance(plate, dict) and {"servo_height_mm", "servo_arm_mm"}.intersection(plate):
                raise ValueError("Unexpected servo head in an earlier project.")
            record = dict(record, schema_version=22)
        if type(record.get("schema_version")) is int and record["schema_version"] == 22:
            project = record.get("project")
            if not isinstance(project, dict):
                raise ValueError("Missing or invalid project data.")
            mount = project.get("swashplate")
            plate = mount.get("plate") if isinstance(mount, dict) else None
            if isinstance(plate, dict) and {"servo_width_mm", "servo_depth_mm", "rod_diameter_mm"}.intersection(plate):
                raise ValueError("Unexpected cyclic head in an earlier project.")
            record = dict(record, schema_version=23)
        if type(record.get("schema_version")) is int and record["schema_version"] == 23:
            project = record.get("project")
            if not isinstance(project, dict):
                raise ValueError("Missing or invalid project data.")
            mount = project.get("swashplate")
            plate = mount.get("plate") if isinstance(mount, dict) else None
            if isinstance(plate, dict) and "sleeve_od_mm" in plate:
                raise ValueError("Unexpected tail slider in an earlier project.")
            record = dict(record, schema_version=24)
        if type(record.get("schema_version")) is int and record["schema_version"] == 24:
            project = record.get("project")
            if not isinstance(project, dict) or project.get("loop_bend_mm", 0) != 0:
                raise ValueError("Unexpected loop bend in an earlier project.")
            record = dict(record, project=dict(project, loop_bend_mm=0), schema_version=25)
        if type(record.get("schema_version")) is int and record["schema_version"] == 25:
            project = record.get("project")
            defaults = dict(loop_profile="ellipse",loop_blend_mm=0,root_tangent=1,tip_tangent=1)
            if not isinstance(project, dict) or any(project.get(k,v)!=v for k,v in defaults.items()):
                raise ValueError("Unexpected geometry settings in an earlier project.")
            record = dict(record, project=dict(project, **defaults), schema_version=26)
        fields={"schema_version","application","units","project_id","project","operating_point","results"}
        if (set(record)!=fields or type(record["schema_version"]) is not int
                or record["schema_version"]!=SCHEMA_VERSION or record["application"]!="Katana"
                or record["units"]!="mm"):
            raise ValueError("Unsupported Katana project format or schema version.")
        try:
            identity=str(uuid.UUID(record["project_id"]))
            if not isinstance(record["operating_point"],dict) or set(record["operating_point"])!=set(OperatingPoint.__dataclass_fields__):
                raise ValueError("Operating point fields do not match the project schema.")
            operating=OperatingPoint(**record["operating_point"])
        except (TypeError,ValueError,AttributeError) as exc:
            raise ValueError(f"Invalid project metadata: {exc}") from exc
        result=cls(Project.from_dict(record["project"]),operating)
        result.project_id=identity
        if not isinstance(record["results"],list) or len(record["results"])>100:
            raise ValueError("Project results must be a list containing at most 100 records.")
        if not all(isinstance(v,dict) for v in record["results"]):
            raise ValueError("Invalid analysis result record.")
        # Copy values; caller edits must not bypass the document's dirty state.
        result.results=json.loads(json.dumps(record["results"],allow_nan=False))
        return result

    @classmethod
    def open(cls,path):
        record = read_record(path)
        result=cls.from_dict(record)
        result.source_schema = record.get('schema_version', 1)
        result.path=Path(path).resolve()
        result._saved=fingerprint(result.to_dict())
        return result

    def save(self,path=None,*,overwrite=True):
        target=Path(path) if path is not None else self.path
        if target is None:
            raise ValueError("Choose a project filename first.")
        if target.exists() and not overwrite:
            raise FileExistsError(f"Choose a new project filename: {target}")
        payload=json_bytes(self.to_dict())
        if len(payload)>MAX_PROJECT_BYTES:
            raise ValueError("Project exceeds 16 MiB. Remove old analysis results before saving.")
        # Only replace the backup with a readable project, preserving an earlier good backup.
        if target.exists():
            try:
                Document.from_dict(read_record(target))
            except (ValueError,OSError):
                pass
            else:
                atomic_write(Path(str(target)+".bak"),target.read_bytes())
        atomic_write(target,payload,overwrite=overwrite)
        self.path=target.resolve()
        self.source_schema = SCHEMA_VERSION
        self._saved=fingerprint(self.to_dict())
        self.remove_recovery()
        return self.path

    def add_result(self,result):
        if not isinstance(result,dict):
            raise ValueError("Analysis result must be a JSON object.")
        copied=json.loads(json.dumps(result,allow_nan=False))
        if len(json_bytes(copied))>4*1024*1024:
            raise ValueError("Analysis result exceeds 4 MiB.")
        self.results.append(copied)
        self.results=self.results[-100:]

    def result_status(self,result):
        if not isinstance(result,dict) or not result.get("geometry_hash") or not isinstance(result.get("operating_point"),dict):
            return "unverified"
        try:
            op=OperatingPoint(**result["operating_point"])
            if result.get("solver_name")=="Katana hover BEMT":
                from .analysis import AnalysisResult
                AnalysisResult.from_dict(result)
                active_polar=self.project.polar_data.data_hash if self.project.polar_data else None
                if result["settings"].get("polar_data_hash") != active_polar:
                    return "stale"
            elif result.get("result_type")=="katana.cfd-result":
                from .cfd import validate_cfd_result
                validate_cfd_result(result)
            else:
                return "unverified"
        except (TypeError,ValueError,KeyError):
            return "unverified"
        if result["geometry_hash"]!=self.project.geometry_hash() or op!=self.operating_point:
            return "stale"
        if result.get("converged") is not True:
            return "unverified"
        return "current"

    @staticmethod
    def recovery_path(slot=None):
        folder=os.environ.get("KATANA_STATE_DIR")
        base=Path(folder) if folder else Path(os.environ.get("LOCALAPPDATA",str(Path.home()/".local"/"state")))/"Katana"
        if slot is not None:
            if not isinstance(slot,str) or len(slot)!=32 or any(c not in "0123456789abcdef" for c in slot):
                raise ValueError("Invalid recovery slot.")
            return base/f"recovery-{slot}.katana"
        candidates=list(base.glob("recovery-*.katana")) if base.is_dir() else []
        legacy=base/"recovery.katana"
        if legacy.exists():
            candidates.append(legacy)
        return max(candidates,key=lambda p:p.stat().st_mtime_ns) if candidates else legacy

    def autosave(self):
        path=self.recovery_path(self._recovery_id)
        path.parent.mkdir(parents=True,exist_ok=True)
        payload=json_bytes(self.to_dict())
        if len(payload)>MAX_PROJECT_BYTES:
            raise ValueError("Recovery project exceeds 16 MiB.")
        atomic_write(path,payload)
        return path

    @classmethod
    def recover(cls):
        # Recovery deliberately requires Save As, preserving the original project.
        source=cls.recovery_path()
        document=cls.from_dict(read_record(source))
        document._recovery_source=source
        return document

    def remove_recovery(self):
        paths=[self.recovery_path(self._recovery_id)]
        if self._recovery_source is not None:
            paths.append(self._recovery_source)
        for path in paths:
            if not path.exists():
                continue
            try:
                if read_record(path).get("project_id")==self.project_id:
                    path.unlink()
            except (OSError,ValueError):
                pass
