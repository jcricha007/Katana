"""Captured, cancellable worker processes; Tk is never touched by a worker."""
from __future__ import annotations

from dataclasses import asdict
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import uuid

from .model import Project, OperatingPoint
from .session import atomic_write, json_bytes, read_record, read_bounded_json

MAX_PREVIEW_BYTES = 96 * 1024 * 1024
from .design_exports import (BUNDLE_EXPORTS, export_design_bundle,
                             capture_export_options, restore_export_options)

BUNDLE_KINDS = {"cfd"} | set(BUNDLE_EXPORTS)
STEP_KINDS = {"step", "plate-step"}
KINDS = {"preview","bemt","reference","motion-check"} | STEP_KINDS | BUNDLE_KINDS

KINDS.add("verify-mold")


def perform(request):
    """Execute a single immutable request in a CLI or a fresh worker process."""
    if not isinstance(request,dict) or request.get("kind") not in KINDS:
        raise ValueError("Unknown Katana job type.")
    if request["kind"]=="verify-mold":
        from .mold_return import inputs, verify
        return verify(**inputs(request.get("options")))
    project=Project.from_dict(request["project"])
    operating=OperatingPoint(**request["operating_point"])
    kind=request["kind"]
    if kind=="motion-check":
        from .motion import sweep, study_options
        return sweep(project,solids=True,preview=True,**study_options(request.get("options")))
    options=restore_export_options(kind,request.get("options"))
    if kind=="reference":
        from .reference_geometry import inspect_reference_geometry
        return inspect_reference_geometry(request["source"], units=request["units"],
                                          project=project, operating_point=operating)
    if kind=="bemt":
        from .analysis import solve_hover
        return solve_hover(project,operating).to_dict()
    if kind=="preview":
        from .geometry import cad_preview_geometry
        return asdict(cad_preview_geometry(project,operating))
    if kind == "plate-step":
        from .geometry import export_swashplate_step
        return export_swashplate_step(options, request["output"])
    if kind=="step":
        from .geometry import export_step
        return export_step(project,request["output"],overwrite=False,operating_point=operating)
    if kind in BUNDLE_EXPORTS:
        return export_design_bundle(kind, project, request["output"], operating, options=options)
    from .cfd import export_cfd_bundle
    return export_cfd_bundle(project,operating,request["output"])


def _perform_reported(request,response_path):
    if not isinstance(request,dict) or request.get("kind") not in ("layer-edge","layer-insert") or request.get("report_progress") is not True:
        return perform(request)
    from .finished_layers import volume_progress
    progress = Path(response_path).with_suffix(".progress.json")

    def notify(done,total,phase):
        try:
            atomic_write(progress,json_bytes(dict(done=done,total=total,phase=phase)))
        except OSError:
            # A locked progress file must never invalidate a successful CAD check.
            pass

    token = volume_progress.set(notify)
    try:
        return perform(request)
    finally:
        volume_progress.reset(token)


def worker_main(request_path,response_path):
    try:
        result=_perform_reported(read_record(request_path),response_path)
        response={"status":"completed","result":result}
        code=0
    except Exception as exc:
        response={"status":"failed","error":f"{type(exc).__name__}: {exc}"}
        code=1
    data = json.dumps(response, separators=(",", ":"), allow_nan=False).encode("utf-8")
    if len(data) > MAX_PREVIEW_BYTES:
        data = json_bytes(dict(status="failed", error="Worker result exceeds 96 MiB. Reduce preview density."))
        code = 1
    atomic_write(response_path, data)
    return code


class BackgroundJobs:
    """One isolated kernel job at a time, with publication owned by the UI process.

    Exports remain private to a temporary workspace until poll accepts completion.
    Cancelling a running job cannot replace a user's existing export.
    """
    def __init__(self,timeout=300):
        self.timeout=timeout
        self._active=None
        self._events=[]

    @property
    def busy(self):
        return self._active is not None

    def submit(self,kind,project,operating_point=None,output=None,overwrite=False,options=None,
               source=None,units=None):
        if self.busy:
            raise RuntimeError("A job is already running. Wait or cancel it first.")
        if kind not in KINDS:
            raise ValueError("Unknown job type.")
        if kind=="verify-mold" and (output is not None or overwrite):
            raise ValueError("Save the mold report after inspection.")
        if not isinstance(project,Project):
            raise ValueError("Job needs an accepted Katana project.")
        operating=operating_point if operating_point is not None else OperatingPoint()
        if not isinstance(operating,OperatingPoint):
            raise ValueError("Use an accepted OperatingPoint.")
        if kind=="motion-check":
            from .motion import study_options
            if output is not None or overwrite:
                raise ValueError("Save the motion report from the study window.")
            captured_options=study_options(options)
        else:
            captured_options=capture_export_options(kind,options)
        if kind=="reference":
            if source is None or units not in ("mm","in","m"):
                raise ValueError("Choose a reference file and its units.")
            source=Path(source).resolve()
            if not source.is_file() or source.suffix.lower() not in (".stl",".step",".stp"):
                raise ValueError("Choose an existing STL or STEP reference.")
            if source.suffix.lower()!=".stl" and units!="mm":
                raise ValueError("STEP uses embedded units; do not apply an STL unit override.")
            if output is not None or overwrite:
                raise ValueError("Reference inspection returns a report; save it after inspection.")
        elif source is not None or units is not None:
            raise ValueError("Reference inputs are only valid for reference inspection.")
        if kind in (STEP_KINDS | BUNDLE_KINDS) and output is None:
            raise ValueError("Choose an output destination.")
        target=Path(output).resolve() if output is not None else None
        if kind in STEP_KINDS and target.suffix.lower() not in (".step", ".stp"):
            raise ValueError("Use a .step or .stp output filename.")
        if target is not None:
            if not target.parent.is_dir():
                raise ValueError("The output parent folder does not exist.")
            if target.exists() and (not overwrite or kind in BUNDLE_KINDS):
                raise FileExistsError(f"Choose a new output: {target}")
        folder=Path(tempfile.mkdtemp(prefix="katana-job-"))
        job_id=uuid.uuid4().hex
        staged=folder/("geometry.step" if kind in STEP_KINDS else "export-bundle")
        request={"kind":kind,"project":project.to_dict(),"operating_point":operating.to_dict(),
                 "output":str(staged) if target is not None else None}
        if captured_options is not None:
            request["options"]=captured_options
        if kind=="reference":
            request.update(source=str(source),units=units)
        from .availability import detailed
        extended = kind.startswith("layer-") and detailed(project) and self.timeout==300
        if extended and kind in ("layer-edge","layer-insert"):
            request["report_progress"] = True
        request_path=folder/"request.json"
        atomic_write(request_path,json_bytes(request))
        command=([sys.executable,"worker"] if getattr(sys,"frozen",False) else
                 [sys.executable,"-m","katana_app","worker"])
        command += [str(request_path),str(folder/"response.json")]
        log=(folder/"worker.log").open("wb")
        try:
            process=subprocess.Popen(command,stdin=subprocess.DEVNULL,stdout=log,stderr=log,
                                     creationflags=subprocess.CREATE_NO_WINDOW if os.name=="nt" else 0)
        except Exception:
            log.close()
            shutil.rmtree(folder)
            raise
        self._active={"id":job_id,"kind":kind,"folder":folder,"process":process,"log":log,
                      "timeout":1200 if extended else self.timeout,
                      "progress":0 if request.get("report_progress") else None,
                      "started":time.monotonic(),"target":target,"staged":staged,
                      "overwrite":overwrite,
                      "geometry_hash":(options if kind == "plate-step" else project).geometry_hash()}
        return job_id

    def _cleanup(self,job):
        job["log"].close()
        shutil.rmtree(job["folder"],ignore_errors=True)
        self._active=None

    @staticmethod
    def _volume_event(job,now):
        if job.get("progress") is None:
            return
        try:
            data = read_bounded_json(job["folder"]/"response.progress.json",1024,"Study progress")
            done,total,phase = data["done"],data["total"],data["phase"]
        except (OSError,ValueError,KeyError,TypeError):
            return
        if (type(done) is not int or type(total) is not int or not job["progress"] < done <= total
                or total != job.get("total",total) or phase not in ("Removal","Overlap","Excess")):
            return
        job.update(progress=done,total=total,last_progress=now)
        return dict(id=job["id"],kind=job["kind"],status="progress",
                    message=f"STEP volume checks    {done} of {total}    {phase}")

    def poll(self):
        events,self._events=self._events,[]
        job=self._active
        if job is None:
            return events
        process=job["process"]
        if process.poll() is None:
            limit = job["timeout"]
            now = time.monotonic()
            event = self._volume_event(job,now)
            if event:
                events.append(event)
            if now-job.get("last_progress",job["started"])>limit:
                activity = " without progress" if job.get("progress") is not None else ""
                self.cancel(reason=f"Job exceeded {limit:g} seconds{activity}. No export was published.")
                events.extend(self._events)
                self._events=[]
            return events
        event={"id":job["id"],"kind":job["kind"],"geometry_hash":job["geometry_hash"]}
        try:
            response_path=job["folder"]/"response.json"
            if not response_path.exists():
                job["log"].flush()
                tail=(job["folder"]/"worker.log").read_bytes()[-3000:].decode("utf-8",errors="replace")
                raise RuntimeError(f"Worker exited with code {process.returncode}: {tail}")
            # Only generated meshes get the higher budget. Project and request
            # JSON, including imported files, retain their independent limit.
            response = (read_bounded_json(response_path, MAX_PREVIEW_BYTES, "Preview")
                        if job["kind"] == "preview" else read_record(response_path))
            if process.returncode or response.get("status")!="completed":
                raise RuntimeError(response.get("error","Worker did not complete."))
            result=response["result"]
            if job["kind"] in STEP_KINDS:
                atomic_write(job["target"],job["staged"].read_bytes(),overwrite=job["overwrite"])
                result["output"]=str(job["target"])
                if "path" in result:
                    result["path"]=str(job["target"])
            elif job["kind"] in BUNDLE_KINDS:
                from .cfd import _publish_directory
                if job["target"].exists():
                    raise FileExistsError(f"Export destination already exists: {job['target']}")
                # Move across volumes through a hidden sibling; publish only the complete bundle.
                with tempfile.TemporaryDirectory(prefix=f".{job['target'].name}.",dir=job["target"].parent) as folder:
                    sibling=Path(folder)
                    shutil.copytree(job["staged"],sibling,dirs_exist_ok=True)
                    _publish_directory(sibling,job["target"])
                result["output"]=str(job["target"])
                result["path"]=str(job["target"])
                if "directory" in result:
                    result["directory"]=str(job["target"])
            event.update(status="completed",result=result)
        except Exception as exc:
            event.update(status="failed",error=str(exc))
        finally:
            self._cleanup(job)
        events.append(event)
        return events

    def cancel(self,reason="Cancelled. No export was published."):
        if self._active is None:
            return
        job=self._active
        process=job["process"]
        if process.poll() is None:
            process.kill()
        process.wait(timeout=10)
        self._events.append({"id":job["id"],"kind":job["kind"],"status":"failed","error":reason})
        self._cleanup(job)

    def close(self):
        self.cancel()
