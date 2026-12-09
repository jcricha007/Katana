"""Public CLI and cancellable worker contracts for design exchange."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

from katana_app.jobs import BackgroundJobs
from katana_app.model import Project
from katana_app.session import Document


def wait(jobs):
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline:
        events = jobs.poll()
        if events:
            return events[-1]
        time.sleep(.02)
    raise AssertionError("Design export worker timed out")


class DesignExportTests(unittest.TestCase):
    def test_openvsp_cli_from_saved_curved_project(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / "curved.katana"
            Document(Project.default("curved-swept-blade")).save(source)
            target = root / "openvsp"
            run = subprocess.run([sys.executable, "-m", "katana_app", "openvsp", str(source),
                                  "--output", str(target)], capture_output=True, text=True, timeout=45)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertTrue(target.is_dir())
            self.assertEqual(Path(json.loads(run.stdout)["output"]), target)

    def test_worker_publishes_only_complete_new_bundle(self):
        with tempfile.TemporaryDirectory() as folder:
            jobs = BackgroundJobs()
            try:
                target = Path(folder) / "openvsp"
                jobs.submit("openvsp", Project.default(), output=target)
                event = wait(jobs)
                self.assertEqual(event["status"], "completed", event)
                self.assertTrue(any(target.iterdir()))
                self.assertTrue(Path(event["result"]["output"]).samefile(target))
                before = {str(p.relative_to(target)): p.read_bytes() for p in target.rglob("*") if p.is_file()}
                with self.assertRaises(FileExistsError):
                    jobs.submit("openvsp", Project.default(), output=target, overwrite=True)
                self.assertEqual(before, {str(p.relative_to(target)): p.read_bytes() for p in target.rglob("*") if p.is_file()})
                race = Path(folder) / "race"
                jobs.submit("openvsp", Project.default(), output=race)
                race.mkdir()
                (race / "keep.txt").write_text("external writer")
                self.assertEqual(wait(jobs)["status"], "failed")
                self.assertEqual((race / "keep.txt").read_text(), "external writer")
            finally:
                jobs.close()

    def test_cancel_does_not_publish_bundle(self):
        with tempfile.TemporaryDirectory() as folder:
            jobs = BackgroundJobs()
            try:
                target = Path(folder) / "cancelled"
                jobs.submit("openvsp", Project.default(), output=target)
                jobs.cancel()
                self.assertFalse(target.exists())
                self.assertEqual(jobs.poll()[0]["status"], "failed")
            finally:
                jobs.close()
