"""Public CLI and cancellable worker contracts for design exchange."""
from dataclasses import FrozenInstanceError, asdict, replace
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

from katana_app.jobs import BackgroundJobs, perform
from katana_app.manufacturing import ManufacturingOptions
from katana_app.model import OperatingPoint, Project
from katana_app.session import Document


def wait(jobs):
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline:
        events = jobs.poll()
        if events:
            return events[-1]
        time.sleep(.02)
    raise AssertionError("Design export worker timed out")


def cad_available():
    try:
        import gmsh
        return True
    except (ImportError, OSError):
        if os.environ.get("KATANA_REQUIRE_CAD") == "1":
            raise RuntimeError("Manufacturing integration acceptance requires Gmsh.")
        return False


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
                for kind in ("openvsp", "manufacturing"):
                    with self.subTest(kind=kind):
                        target = Path(folder) / kind
                        jobs.submit(kind, Project.default(), output=target)
                        jobs.cancel()
                        self.assertFalse(target.exists())
                        self.assertFalse(jobs.busy)
                        self.assertEqual(jobs.poll()[0]["status"], "failed")
            finally:
                jobs.close()

    def test_manufacturing_cli_rejects_invalid_options_before_publication(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / "blade.katana"
            Document(Project.default()).save(source)
            for flag, value in (("--stock-margin-mm", "nan"), ("--template-spacing-mm", "0"),
                                ("--template-width-mm", "-1")):
                with self.subTest(flag=flag):
                    target = root / "invalid"
                    run = subprocess.run([sys.executable, "-m", "katana_app", "manufacturing", str(source),
                                          "--output", str(target), flag, value],
                                         capture_output=True, text=True, timeout=45)
                    self.assertEqual(run.returncode, 1, run.stderr)
                    self.assertIn("finite number", run.stderr)
                    self.assertFalse(target.exists())
            self.assertEqual(list(root.iterdir()), [source])

    def test_worker_rejects_unvalidated_or_misapplied_options(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "invalid"
            jobs = BackgroundJobs()
            try:
                for kind, options in (("manufacturing", {}), ("manufacturing", {"stock_margin_mm": 2}),
                                      ("openvsp", ManufacturingOptions())):
                    with self.subTest(kind=kind, options=options), self.assertRaises(ValueError):
                        jobs.submit(kind, Project.default(), output=target, options=options)
                    self.assertFalse(jobs.busy)
                request = {"kind": "manufacturing", "project": Project.default().to_dict(),
                           "operating_point": OperatingPoint().to_dict(), "output": str(target)}
                for options in ({"stock_margin_mm": -1}, {"untrusted_option": 1}, [], True):
                    with self.subTest(serialized_options=options), self.assertRaises(ValueError):
                        perform({**request, "options": options})
                self.assertFalse(target.exists())
            finally:
                jobs.close()


@unittest.skipUnless(cad_available(), "Gmsh is required for manufacturing integration acceptance")
class ManufacturingIntegrationTests(unittest.TestCase):
    def test_cli_options_are_canonical_mm_for_an_imperial_project(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / "curved.katana"
            project = replace(Project.default("curved-swept-blade"), display_units="in")
            Document(project).save(source)
            original = source.read_bytes()
            target = root / "manufacturing"
            run = subprocess.run([sys.executable, "-m", "katana_app", "manufacturing", str(source),
                                  "--output", str(target), "--stock-margin-mm", "6.35",
                                  "--template-spacing-mm", "12.7", "--template-width-mm", "254"],
                                 capture_output=True, text=True, timeout=45)
            self.assertEqual(run.returncode, 0, run.stderr)
            manifest = json.loads((target / "manifest.json").read_text())
            self.assertEqual(manifest["options"], {"stock_margin_mm": 6.35,
                             "template_spacing_mm": 12.7, "template_width_mm": 254})
            self.assertEqual(manifest["geometry_hash"], project.geometry_hash())
            self.assertEqual(manifest["units"], "mm")
            self.assertEqual(source.read_bytes(), original)
            self.assertEqual(manifest["finished"]["path"], "finished-blade.step")
            self.assertEqual(manifest["stock"]["path"], "stock-envelope.step")
            # OpenCASCADE may emit native STEP diagnostics before the JSON report.
            report = json.loads(run.stdout[run.stdout.rfind("\n{") + 1:])
            self.assertEqual(Path(report["output"]), target)
            self.assertTrue((target / "section-templates.dxf").is_file())

    def test_worker_captures_frozen_options_and_publishes_complete_manifest(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "manufacturing"
            project = replace(Project.default(), display_units="in")
            options = ManufacturingOptions(stock_margin_mm=4, template_spacing_mm=15, template_width_mm=240)
            captured = asdict(options)
            jobs = BackgroundJobs()
            try:
                jobs.submit("manufacturing", project, output=target, options=options)
                with self.assertRaises(FrozenInstanceError):
                    options.stock_margin_mm = 8
                request = json.loads((jobs._active["folder"] / "request.json").read_text())
                self.assertEqual(request["options"], captured)
                options = replace(options, stock_margin_mm=8)
                self.assertFalse(target.exists(), "Only poll may publish a completed worker export")
                event = wait(jobs)
                self.assertEqual(event["status"], "completed", event)
                self.assertTrue(Path(event["result"]["output"]).samefile(target))
                manifest = json.loads((target / "manifest.json").read_text())
                self.assertEqual(manifest["options"], captured)
                self.assertNotEqual(manifest["options"]["stock_margin_mm"], options.stock_margin_mm)
                self.assertEqual(manifest["geometry_hash"], project.geometry_hash())
                self.assertEqual(set(manifest["files"]), {p.name for p in target.iterdir()} - {"manifest.json"})
                self.assertEqual(manifest["stock"]["finished_outside_stock_mm3"], 0)
                with self.assertRaises(FileExistsError):
                    jobs.submit("manufacturing", project, output=target, options=options, overwrite=True)
            finally:
                jobs.close()
