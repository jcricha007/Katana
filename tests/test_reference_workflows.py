"""CLI and isolated-worker acceptance for read-only reference inspection."""
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from katana_app.jobs import BackgroundJobs
from katana_app.model import OperatingPoint, Project
from katana_app.pose import cad_pose_hash
from katana_app.session import Document
from tests.test_design_exports import wait
from tests.test_reference_geometry import binary_stl, cube_triangles


class ReferenceWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        self.source = self.root / "cube.stl"
        self.payload = binary_stl(cube_triangles())
        self.source.write_bytes(self.payload)

    def test_cli_requires_explicit_stl_units_and_never_overwrites_report(self):
        output = self.root / "report.json"
        command = [sys.executable, "-m", "katana_app", "reference", str(self.source),
                   "--output", str(output)]
        rejected = subprocess.run(command, capture_output=True, text=True, timeout=30)
        self.assertEqual(rejected.returncode, 1, rejected.stderr)
        self.assertIn("--units", rejected.stderr)
        self.assertFalse(output.exists())
        run = subprocess.run(command + ["--units", "in"], capture_output=True, text=True, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        report = json.loads(output.read_text())
        self.assertEqual(report["extents_mm"], [25.4] * 3)
        self.assertNotIn("comparison", report)
        saved = output.read_bytes()
        repeated = subprocess.run(command + ["--units", "mm"], capture_output=True, text=True, timeout=30)
        self.assertEqual(repeated.returncode, 1, repeated.stderr)
        self.assertEqual(output.read_bytes(), saved)
        self.assertEqual(self.source.read_bytes(), self.payload)

    def test_cli_and_worker_compare_captured_pose_without_mutation(self):
        project = Project.default("curved-swept-blade")
        operating = replace(OperatingPoint(), collective_deg=7)
        document = Document(project, operating_point=operating)
        project_path = self.root / "blade.katana"
        document.save(project_path)
        original = project_path.read_bytes()
        run = subprocess.run([sys.executable, "-m", "katana_app", "reference", str(self.source),
                              "--units", "mm", "--project", str(project_path)],
                             capture_output=True, text=True, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        cli_report = json.loads(run.stdout)
        jobs = BackgroundJobs()
        self.addCleanup(jobs.close)
        jobs.submit("reference", project, operating_point=operating, source=self.source, units="mm")
        event = wait(jobs)
        self.assertEqual(event["status"], "completed", event)
        self.assertEqual(event["result"], cli_report)
        self.assertEqual(event["result"]["comparison"]["cad_pose_hash"], cad_pose_hash(project, operating))
        self.assertEqual(event["result"]["source_sha256"], hashlib.sha256(self.payload).hexdigest())
        self.assertEqual(project_path.read_bytes(), original)
        self.assertEqual(self.source.read_bytes(), self.payload)

    def test_invalid_reference_requests_and_cancellation_do_not_publish(self):
        jobs = BackgroundJobs()
        self.addCleanup(jobs.close)
        for kwargs in ({}, {"source": self.source}, {"source": self.source, "units": "cm"},
                       {"source": self.source, "units": "mm", "output": self.root / "bad.json"}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                jobs.submit("reference", Project.default(), **kwargs)
            self.assertFalse(jobs.busy)
        jobs.submit("reference", Project.default(), source=self.source, units="mm")
        jobs.cancel()
        self.assertEqual(jobs.poll()[0]["status"], "failed")
        self.assertEqual(list(self.root.iterdir()), [self.source])
