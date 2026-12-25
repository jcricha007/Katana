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

    def test_bonded_core_and_closeouts(self):
        from dataclasses import replace
        from katana_app.layup import Ply
        from katana_app.session import Document
        path = Path(__file__).resolve().parents[1]/"samples"/"layered-swept.katana"
        blade = Document.open(path).project
        self.project = blade
        with self.assertRaisesRegex(RuntimeError, "full-span adhesive"):
            self.run_tool("layer-bonded")
        film = Ply("Example adhesive", 1150, .05, kind="adhesive")
        self.project = replace(blade, layers=blade.layers+(film,))
        report = self.run_tool("layer-bonded")
        stats = report["laminate"]
        self.assertGreater(stats["normal_samples"], 0)
        self.assertEqual(stats["sections"]["unresolved"], 0)
        self.assertEqual(stats["sections"]["measured"], 152)
        self.assertLess(stats["sections"]["max_overlap_mm"], .001)
        # The refined probes must close even where the stack is locally compressed.
        self.assertGreater(stats["refinement"]["measured"],0)
        self.assertLess(stats["refinement"]["max_gap_mm"],.001)
        self.assertEqual(stats["refinement"]["unresolved"],0)
        self.assertGreater(stats["compressed_samples"],0)
        self.assertIn("HOLD",report["status"])
        self.assertIn("layer-refined.csv",report["files"])
        self.assertTrue({"layer-limits.csv", "layer-sections.csv", "material-balance.csv"} <= report["files"].keys())
        self.assertAlmostEqual(sum(m["measured_mass_g"] for m in stats["materials"]), stats["measured_mass_g"])
        self.assertAlmostEqual(sum(m["nominal_mass_g"] for m in stats["materials"]), stats["nominal_mass_g"])
        adhesive = next(m for m in stats["materials"] if m["material"] == "Example adhesive")
        self.assertAlmostEqual(adhesive["measured_mass_g"],stats["adhesive_mass_g"])
        self.assertGreater(stats["adhesive_mass_g"], 0)
        self.assertLess(stats["volume_error"], .01)
        for edge in ("leading", "trailing"):
            part = report["solids"][f"closeout-{edge}.step"]
            self.assertEqual(part["material"], film.material)
            self.assertGreater(part["mass_g"], 0)

    def test_ply_comparison(self):
        from katana_app.session import Document
        path = Path(__file__).resolve().parents[1]/"samples"/"layered-swept.katana"
        self.project = Document.open(path).project
        with self.assertRaisesRegex(RuntimeError, "Shorten"):
            self.run_tool("layer-solids", ToolOptions(drop_length_mm=250))
        report = self.run_tool("layer-solids")
        self.assertEqual(len(report["solids"]), 8)
        self.assertEqual(report["solids"]["ply-02-upper.step"]["angle_deg"], 0)
        self.assertGreater(report["laminate"]["compressed_samples"], 0)
        self.assertLess(report["laminate"]["volume_error"], .01)
        self.assertAlmostEqual(report["laminate"]["measured_mass_g"], 11.30, delta=.04)
        normal = self.run_tool("layer-normal")
        self.assertAlmostEqual(normal["laminate"]["measured_mass_g"], 11.42, delta=.04)
        self.assertLess(normal["laminate"]["volume_error"], .001)
        self.assertGreater(normal["laminate"]["measured_mass_g"],report["laminate"]["measured_mass_g"])
        self.assertIn("layers.csv", report["files"])
        for package in (report,normal):
            self.assertGreater(package["laminate"]["sections"]["measured"], 0)
            self.assertIn("material-balance.csv",package["files"])
            self.assertIn("layer-limits.csv",package["files"])

    def test_adaptive_swept_withdrawal(self):
        target = self.root/"sweep"
        export_design_bundle("mold-sweep", Project.default("curved-swept-blade"), target)
        data = json.loads((target/"manifest.json").read_text())
        self.assertEqual(data["revision"], 5)
        self.assertEqual(data["options"]["axial_gap_mm"], 0)
        self.assertTrue(data["status"].startswith("Study only"))
        mold = data["mold"]
        self.assertEqual(len(mold["pulls"]), 10)
        self.assertTrue(all(p["overlap_mm3"] <= 1.e-5 for p in mold["pulls"]))
        for name in ("blade", "lower", "upper"):
            stats = mold["withdrawal_mesh"][name]
            self.assertTrue(stats["closed"])
            self.assertGreater(stats["triangles"], stats["seed_triangles"])
            self.assertLessEqual(stats["final_midpoint_error_mm"], stats["interior_target_mm"])
            if name != "blade":
                result = mold["continuous"][name]
                self.assertEqual(result["half_triangles"], stats["triangles"])
                self.assertGreater(result["candidate_pairs"], 0)
                self.assertEqual(result["flagged_pairs"], 0)
                self.assertIsNone(result["last_contact_mm"])
                self.assertIsNone(result["first_pull_contact"])
                self.assertEqual(result["clearance_shortfall_mm"],0)
                self.assertGreater(result["closing_contact_mm"],0)

    def test_fitted_swept_master(self):
        target = self.root/"fit"
        export_design_bundle("mold-fit", Project.default("curved-swept-blade"), target)
        data = json.loads((target/"manifest.json").read_text())
        mold = data["mold"]
        self.assertEqual(len(mold["pulls"]), 10)
        self.assertTrue(all(p["overlap_mm3"] <= 1.e-5 for p in mold["pulls"]))
        self.assertLessEqual(mold["missed_volume_mm3"], 1.e-5)
        self.assertLess(mold["relative_volume_error"], .005)
        self.assertLess(mold["max_sample_gap_mm"], .1)
        self.assertNotIn("HOLD", data["status"])
        self.assertEqual(data["options"]["relief_mm"], .07)

    def test_swept_split_records_interference_and_probes(self):
        target = self.root/"split"
        report = export_design_bundle("mold-study", Project.default("curved-swept-blade"), target)
        data = json.loads((target/"manifest.json").read_text())
        self.assertEqual(set(data["solids"]), {"study-upper.step", "study-lower.step",
                                              "study-core.step", "finished-blade.step"})
        self.assertIn("HOLD", report["status"])
        self.assertEqual(len(data["mold"]["pulls"]), 8)
        self.assertLess(data["mold"]["relative_volume_error"], .005)
        self.assertLess(data["mold"]["max_sample_gap_mm"], .1)
        self.assertGreater(data["mold"]["sample_count"], 0)
        self.assertIn("deviations.csv", data["files"])

    def test_posed_blank_and_no_clobber(self):
        report = self.run_tool("blank",ToolOptions(1.25,5))
        self.assertAlmostEqual(report["blank"]["minimum_clearance_mm"],1.25,places=3)
        self.assertAlmostEqual(report["blank"]["stock_clearance_mm"],5,places=3)
        self.assertEqual(len(report["solids"]),3)
        with self.assertRaises(FileExistsError):
            self.run_tool("blank")

    def test_combined_release_and_tamper(self):
        from katana_app.release import verify_release
        report = self.run_tool("release-mold")
        folder = self.root/"release-mold"
        self.assertEqual(verify_release(folder)["package_hash"],report["package_hash"])
        self.assertEqual(len(report["files"]),19)
        (folder/"bom.csv").write_text("changed")
        with self.assertRaisesRegex(ValueError,"bom.csv"):
            verify_release(folder)

    def test_manifest_integrity_and_explicit_legacy_check(self):
        from copy import deepcopy
        from katana_app.model import fingerprint
        from katana_app.release import verify_release
        report = self.run_tool("release")
        folder = self.root / "release"
        path = folder / "manifest.json"
        self.assertTrue(verify_release(folder)["manifest_verified"])
        for area, key, value in (("setup", "origin", [100, 200, 300]),
                                 ("fixture", "guide_diameter_mm", 999),
                                 ("solids", "finished-blade.step", {}),
                                 ("drawing", "sections", [])):
            with self.subTest(area=area):
                changed = deepcopy(report)
                changed[area][key] = value
                path.write_text(json.dumps(changed))
                with self.assertRaisesRegex(ValueError, "checksum"):
                    verify_release(folder, allow_legacy=True)
        report.pop("manifest_sha256")
        path.write_text(json.dumps(report))
        with self.assertRaisesRegex(ValueError, "checksum"):
            verify_release(folder)
        report["revision"] = 1
        report["package_hash"] = fingerprint({k: report[k] for k in
            ("operation", "revision", "geometry_hash", "cad_pose_hash", "options")})
        path.write_text(json.dumps(report))
        with self.assertRaisesRegex(ValueError, "Legacy"):
            verify_release(folder)
        self.assertFalse(verify_release(folder, allow_legacy=True)["manifest_verified"])

    def test_drawing_uses_finished_sections(self):
        import ezdxf
        import xml.etree.ElementTree as xml
        report = self.run_tool("drawing")
        folder = self.root/"drawing"
        self.assertEqual([s["loops"] for s in report["drawing"]["sections"]],[2,1,1])
        dxf = ezdxf.readfile(folder/"physical-sections.dxf")
        self.assertEqual(dxf.units,4)
        self.assertTrue(all(p.closed for p in dxf.modelspace()))
        self.assertEqual(len(dxf.modelspace()),4)
        self.assertEqual(xml.parse(folder/"blade-sheet.svg").getroot().get("width"),"420mm")
        self.assertTrue((folder/"blade-sheet.pdf").read_bytes().startswith(b"%PDF-1.4"))

    def test_swept_drill_guide(self):
        self.project = Project.default("curved-swept-blade")
        report = self.run_tool("fixture")
        self.assertEqual(report["fixture"]["guide_center_xy_mm"], [0,self.project.root_bore_offset_mm])
        self.assertAlmostEqual(report["fixture"]["guide_diameter_mm"], self.project.bore_diameter_mm+.1)
        self.assertIn("tabbed-carrier.step",report["solids"])
        self.assertIn("drill-guide.step",report["solids"])

    def test_split_mold(self):
        report = self.run_tool("mold")
        self.assertEqual(len(report["mold"]["alignment_xy_mm"]),3)
        self.assertAlmostEqual(report["mold"]["guide_diameter_mm"],5.1)
        self.assertEqual(set(report["solids"]),{"finished-blade.step","mold-upper.step",
                                               "mold-lower.step","bore-core.step"})

    def test_undercut_preserves_destination(self):
        self.project = Project.default("curved-swept-blade")
        with self.assertRaisesRegex(RuntimeError, r"undercut on the (lower|upper) half at \d+% pull .*setup Z.*Overlap .*setup Y"):
            self.run_tool("mold")
        self.assertEqual(list(self.root.iterdir()), [])

    def test_worker_rejects_bad_inputs(self):
        with self.assertRaises(ValueError):
            restore_export_options("blank", {"allowance_mm":-1,"raw_margin_mm":1})
        self.project = Project.default("fpv-tri-blade")
        with self.assertRaises(ValueError):
            self.run_tool("blank")
        self.assertEqual(list(self.root.iterdir()), [])
