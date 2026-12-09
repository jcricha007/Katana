"""Native CLI/worker acceptance of the optional CAD-tool boundary."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from katana_app.jobs import BackgroundJobs
from katana_app.model import Project
from katana_app.session import Document
from tests.test_design_exports import cad_available, wait


@unittest.skipUnless(cad_available(), "Gmsh is required for CAD handoff acceptance")
class CADHandoffWorkflowTests(unittest.TestCase):
    def test_cli_and_worker_publish_checked_geometry_without_external_tools(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / "blade.katana"
            project = Project.default("curved-swept-blade")
            Document(project).save(source)
            original = source.read_bytes()
            target = root / "cli"
            run = subprocess.run([sys.executable, "-m", "katana_app", "cad-handoff", str(source),
                                  "--output", str(target)], capture_output=True, text=True, timeout=45)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertTrue((target / "geometry.brep").is_file())
            jobs = BackgroundJobs()
            try:
                target = root / "worker"
                jobs.submit("cad-handoff", project, output=target)
                event = wait(jobs)
                self.assertEqual(event["status"], "completed", event)
                self.assertTrue(Path(event["result"]["output"]).samefile(target))
                manifest = json.loads((target / "manifest.json").read_text())
                self.assertEqual(manifest["geometry_hash"], project.geometry_hash())
                self.assertTrue((target / "geometry.step").is_file())
                self.assertTrue((target / "convert_to_usd.py").is_file())
                with self.assertRaises(FileExistsError):
                    jobs.submit("cad-handoff", project, output=target)
                cancelled = root / "cancelled"
                jobs.submit("cad-handoff", project, output=cancelled)
                jobs.cancel()
                self.assertFalse(cancelled.exists())
            finally:
                jobs.close()
            self.assertEqual(source.read_bytes(), original)
