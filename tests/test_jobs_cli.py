from dataclasses import replace
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

from katana_app.jobs import BackgroundJobs
from katana_app.model import Project, OperatingPoint
from katana_app.session import Document


def wait_for_job(jobs,timeout=30):
    deadline=time.monotonic()+timeout
    while time.monotonic()<deadline:
        events=jobs.poll()
        if events:
            return events[-1]
        time.sleep(.02)
    jobs.close()
    raise AssertionError("Background worker did not complete in time.")


class JobTests(unittest.TestCase):
    def setUp(self):
        self.jobs=BackgroundJobs(timeout=30)
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)

    def tearDown(self):
        self.jobs.close()
        self.temp.cleanup()

    def test_analysis_uses_captured_revision_and_reports_real_errors(self):
        original=Project.default("fpv-tri-blade")
        self.jobs.submit("bemt",original,OperatingPoint())
        changed=replace(original,span_mm=70)
        with self.assertRaises(RuntimeError):
            self.jobs.submit("bemt",changed)
        result=wait_for_job(self.jobs)
        self.assertEqual(result["status"],"completed",result)
        self.assertEqual(result["result"]["geometry_hash"],original.geometry_hash())
        self.assertNotEqual(result["result"]["geometry_hash"],changed.geometry_hash())
        self.jobs.submit("bemt",Project.default())
        failure=wait_for_job(self.jobs)
        self.assertEqual(failure["status"],"failed")
        self.assertIn("single blade",failure["error"])

    def test_cancel_retains_preexisting_output(self):
        target=self.root/"export.step"
        target.write_bytes(b"previous export")
        self.jobs.submit("step",Project.default(),output=target,overwrite=True)
        self.jobs.cancel()
        self.assertFalse(self.jobs.busy)
        self.assertEqual(self.jobs.poll()[0]["status"],"failed")
        self.assertEqual(target.read_bytes(),b"previous export")

    def test_step_final_filename_is_checked_before_worker_start(self):
        with self.assertRaises(ValueError):
            self.jobs.submit("step",Project.default(),output=self.root/"not-a-step.txt")
        self.assertFalse(self.jobs.busy)

    def test_timeout_does_not_publish(self):
        self.jobs.timeout=-1
        self.jobs.submit("bemt",Project.default("fpv-tri-blade"))
        event=self.jobs.poll()[0]
        self.assertEqual(event["status"],"failed")
        self.assertIn("exceeded",event["error"])
        self.assertFalse(self.jobs.busy)

    def test_step_worker_exclusive_publish_and_readback(self):
        if importlib.util.find_spec("gmsh") is None:
            if os.environ.get("KATANA_REQUIRE_CAD")=="1":
                self.fail("CAD runtime required but Gmsh is missing")
            self.skipTest("Gmsh is not installed")
        target=self.root/"blade.step"
        self.jobs.submit("step",Project.default(),output=target)
        event=wait_for_job(self.jobs)
        self.assertEqual(event["status"],"completed",event)
        self.assertTrue(target.read_bytes().startswith(b"ISO-10303-21;"))
        self.assertEqual(event["result"]["solid_count"],1)
        target2=self.root/"collision.step"
        self.jobs.submit("step",Project.default(),output=target2)
        target2.write_bytes(b"external writer")
        event=wait_for_job(self.jobs)
        self.assertEqual(event["status"],"failed")
        self.assertEqual(target2.read_bytes(),b"external writer")


class CLITests(unittest.TestCase):
    def test_launcher_routes_modern_export_and_legacy_block_separately(self):
        if importlib.util.find_spec("gmsh") is None:
            self.skipTest("Gmsh is not installed")
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            doc=Document()
            project=root/"blade.katana"
            doc.save(project)
            for args in (["export",str(project),"--step",str(root/"blade.step")],
                         ["--step",str(root/"block.step"),"--length","100"]):
                run=subprocess.run([sys.executable,"katana.py",*args],capture_output=True,text=True,timeout=30)
                self.assertEqual(run.returncode,0,run.stderr)

    def test_cli_project_lifecycle(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            project=root/"tri.katana"
            result=root/"hover.json"
            env=dict(os.environ,KATANA_STATE_DIR=str(root/"state"))
            for args in (["doctor"],["sample","--preset","fpv-tri-blade","--units","in","--output",str(project)],
                         ["validate",str(project)],["analyze",str(project),"--output",str(result)]):
                run=subprocess.run([sys.executable,"-m","katana_app",*args],env=env,
                                   capture_output=True,text=True,timeout=30)
                self.assertEqual(run.returncode,0,run.stderr)
            doc=Document.open(project)
            self.assertEqual(doc.project.display_units,"in")
            payload=json.loads(result.read_text())
            self.assertEqual(payload["geometry_hash"],doc.project.geometry_hash())
            self.assertTrue(payload["converged"])
            again=subprocess.run([sys.executable,"-m","katana_app","sample","--output",str(project)],
                                 env=env,capture_output=True,text=True,timeout=30)
            self.assertEqual(again.returncode,1)
            self.assertEqual(Document.open(project).project,doc.project)


if __name__=="__main__":
    unittest.main()
