import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from katana_app.design_exports import export_design_bundle, restore_export_options
from katana_app.tooling import ToolOptions
from katana_app.model import Project, OperatingPoint


@unittest.skipUnless(importlib.util.find_spec("cadquery"), "Install the tooling extra")
class ToolTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.project = Project.default()

    def run_tool(self, name, options=None):
        target = self.root/name
        export_design_bundle(name, self.project, target, OperatingPoint(collective_deg=8), options)
        manifest = json.loads((target/"manifest.json").read_text())
        self.assertEqual(manifest["geometry_hash"], self.project.geometry_hash())
        return manifest

    def test_posed_blank_and_no_clobber(self):
        report = self.run_tool("blank",ToolOptions(1.25,5))
        self.assertAlmostEqual(report["blank"]["minimum_clearance_mm"],1.25,places=3)
        self.assertAlmostEqual(report["blank"]["stock_clearance_mm"],5,places=3)
        self.assertEqual(len(report["solids"]),3)
        with self.assertRaises(FileExistsError):
            self.run_tool("blank")

    def test_worker_rejects_bad_inputs(self):
        with self.assertRaises(ValueError):
            restore_export_options("blank", {"allowance_mm":-1,"raw_margin_mm":1})
        self.project = Project.default("fpv-tri-blade")
        with self.assertRaises(ValueError):
            self.run_tool("blank")
        self.assertEqual(list(self.root.iterdir()), [])
