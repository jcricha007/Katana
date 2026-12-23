"""Released clearance must survive both STEP and continuous withdrawal."""
from dataclasses import replace
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

from katana_app.session import Document
from katana_app.tooling import ToolOptions, export_tooling

SAMPLES = Path(__file__).resolve().parents[1]/"samples"


@unittest.skipUnless(importlib.util.find_spec("cadquery"),"Install the tooling extra")
class FinishedMold(unittest.TestCase):
    def test_positive_gap_and_original_hold(self):
        tail = Document.open(SAMPLES/"tail-rotor.katana").project.local_blade()
        main = Document.open(SAMPLES/"two-blade-cyclic-head.katana").project.local_blade()
        blade = replace(main,loft_mode="C2",shoulder_style="quintic",
                        shoulder_radius_mm=1.,root_fillet_mm=.15)
        with tempfile.TemporaryDirectory() as tmp:
            for name,part in (("tail",tail),("detailed",blade)):
                folder = Path(tmp)/name
                options = ToolOptions(cavity_allowance_mm=.020,axial_gap_mm=.010)
                export_tooling(part,folder,operation="mold-exact",options=options)
                report = json.loads((folder/"manifest.json").read_bytes())
                self.assertTrue(report["status"].startswith("Study only"),report["status"])
                self.assertIn("relieved-master.step",report["solids"])
                mold = report["mold"]
                self.assertEqual(len(mold["reverse_pulls"]),2)
                self.assertEqual(len(mold["pulls"]),10)
                self.assertLessEqual(mold["missed_volume_mm3"],1.e-5)
                self.assertLess(mold["relative_volume_error"],.005)
                self.assertGreater(mold["excess_vs_blade_fraction"],0.)
                for row in mold["pulls"]+mold["reverse_pulls"]:
                    self.assertLessEqual(row["overlap_mm3"],1.e-5)
                for mesh in mold["withdrawal_mesh"].values():
                    self.assertTrue(mesh["closed"])
                    self.assertLessEqual(mesh["final_midpoint_error_mm"],.001)
                for result in mold["continuous"].values():
                    self.assertGreater(result["closing_contact_mm"],.010)
                    self.assertIsNone(result["first_pull_contact"])
                    self.assertEqual(result["flagged_pairs"],0)
            held = export_tooling(tail,Path(tmp)/"held",operation="mold-sweep",
                                  options=ToolOptions(relief_mm=.045,axial_gap_mm=.010))
            self.assertIn("HOLD",held["status"])
            self.assertIn("reverse stroke",held["study_summary"])
            nominal = export_tooling(blade,Path(tmp)/"nominal",operation="mold-exact")
            self.assertIn("HOLD",nominal["status"])
            self.assertNotIn("unresolved",nominal["status"])

    def test_invalid_allowance_keeps_destination_clean(self):
        part = Document.open(SAMPLES/"tail-rotor.katana").project.local_blade()
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)/"rejected"
            with self.assertRaisesRegex(RuntimeError,"allowance exceeds"):
                export_tooling(part,folder,operation="mold-exact",
                               options=ToolOptions(cavity_allowance_mm=.15,tolerance_mm=.1))
            self.assertFalse(folder.exists())
