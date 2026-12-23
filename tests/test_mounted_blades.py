"""Mounted root geometry, measured CAD clearances and isolated blade exports."""
import contextlib
from dataclasses import replace
import importlib.util
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from katana_app import cli
from katana_app.design_exports import BUNDLE_EXPORTS
from katana_app.geometry import (_initialize, _load_gmsh, _validate_assembly,
                                 cad_preview_geometry, export_step)
from katana_app.hardware import RotorHardware, root_fit
from katana_app.model import OperatingPoint, Project
from katana_app.pose import cad_pose_hash
from katana_app.session import Document
from katana_app.tooling import ToolOptions
from test_geometry import _cad_available

SAMPLES = Path(__file__).resolve().parents[1]/"samples"


class MountedInputs(unittest.TestCase):
    def test_local_blade_keeps_station_stack_and_root_detail(self):
        blade = Document.open(SAMPLES/"layered-swept.katana").project
        detail = replace(blade, shoulder_radius_mm=1, shoulder_style="quintic", root_fillet_mm=.15)
        mounted = replace(detail, hardware=RotorHardware(), blade_count=3, azimuth_deg=37,
                          precone_deg=3, root_offset_mm=30)
        self.assertEqual(mounted.local_blade(), detail)
        self.assertEqual(mounted.material_hash(), mounted.local_blade().material_hash())
        self.assertEqual(Document.from_dict(Document(mounted).to_dict()).project, mounted)
        with self.assertRaisesRegex(ValueError, "helicopter"):
            Project.default("prop-quad").local_blade()
        with self.assertRaisesRegex(ValueError, "inboard"):
            replace(mounted, shoulder_radius_mm=mounted.root_bore_offset_mm)

    def test_clearance_mapping_and_bad_kernel_result(self):
        project = Document.open(SAMPLES/"two-blade-cyclic-head.katana").project
        seen = []

        class Kernel:
            def getDistance(self, dim1, a, dim2, b):
                seen.append((a, b))
                return b, 0, 0, 0, b, 0, 0

        solids = [(3, tag) for tag in range(1, 49)]
        kernel = Kernel()
        root_fit(kernel, project, solids)
        self.assertEqual(seen, [(1, 4), (1, 6), (2, 5), (2, 7)])
        seen.clear()
        root_fit(kernel, Project.default("tail-rotor"), solids)
        self.assertEqual(seen, [(1, 3), (1, 4), (2, 3), (2, 5)])
        with patch.object(kernel, "getDistance", return_value=(-1, 0, 0, 0, 0, 0, 0)):
            with self.assertRaisesRegex(ValueError, "separation"):
                root_fit(kernel, project, solids)

    def test_cli_local_scope_for_tooling_and_step(self):
        path = SAMPLES/"eight-blade-tail-rotor.katana"
        snapshot = Document.open(path)
        with patch("katana_app.cli.export_design_bundle", return_value={}) as bundle, \
                patch("katana_app.geometry.export_step", return_value={}) as step, \
                contextlib.redirect_stdout(io.StringIO()):
            for tool in ("mold-sweep", "layer-bonded", "manufacturing"):
                self.assertEqual(cli.main([tool, str(path), "--blade-only", "--output", "out"]), 0)
                self.assertEqual(bundle.call_args.args[1], snapshot.project.local_blade())
                self.assertEqual(bundle.call_args.args[3], snapshot.operating_point)
            args = ["export", str(path), "--step", "check.step"]
            self.assertEqual(cli.main(args), 0)
            self.assertEqual(step.call_args.args[0], snapshot.project)
            self.assertEqual(cli.main(args+["--blade-only"]), 0)
            self.assertEqual(step.call_args.args[0], snapshot.project.local_blade())

    @unittest.skipUnless(os.environ.get("KATANA_UI_TESTS") == "1", "Native Tk required")
    def test_scope_drafts_and_stale_clearances(self):
        import tkinter as tk
        from katana_app.ui import KatanaWindow
        root = tk.Tk()
        root.withdraw()
        project = replace(Project.default("tail-rotor"), display_units="in")
        doc = Document(project, OperatingPoint(collective_deg=7))
        app = KatanaWindow(root, doc)
        try:
            app.show_page("hardware")
            app.vars["shoulder_radius_mm"].set("0.02")
            self.assertTrue(app.apply_inputs())
            self.assertAlmostEqual(doc.project.shoulder_radius_mm, .508)
            original = doc.to_dict()
            stats = dict(cad_pose_hash=cad_pose_hash(doc.project, doc.operating_point),
                         root_fit=dict(grip_body="hub with integrated forks", blades=[
                             dict(blade=i, grip_gap_mm=.50, pin_gap_mm=.05) for i in (1, 2)]))
            app._show_fit(stats)
            table = app.hardware_editor.distances
            self.assertEqual(len(table.get_children()), 2)
            self.assertIn("0.00197", app.fit_summary.get())
            with patch.object(app.jobs, "submit", return_value="test") as submit:
                self.assertTrue(app.export_step("blade.step", blade_only=True))
                self.assertEqual(submit.call_args.args[1], doc.project.local_blade())
                self.assertEqual(submit.call_args.kwargs["operating_point"], doc.operating_point)
                self.assertTrue(app.export_step("full.step"))
                self.assertEqual(submit.call_args.args[1], doc.project)
                app.design_package_var.set(BUNDLE_EXPORTS["mold-sweep"]["label"])
                self.assertIn("finished-surface", app.package_scope.get())
                self.assertFalse(app.export_design_package("mold-sweep","study",ToolOptions()))
                app.design_package_var.set(BUNDLE_EXPORTS["mold-exact"]["label"])
                self.assertIn("One blade", app.package_scope.get())
                self.assertTrue(app.export_design_package("mold-exact", "study", ToolOptions()))
                self.assertEqual(submit.call_args.args[1], doc.project.local_blade())
                self.assertTrue(app.export_design_package("cad-handoff", "handoff"))
                self.assertEqual(submit.call_args.args[1], doc.project)
                self.assertEqual(doc.to_dict(), original)
                app.operating_vars["collective_deg"].set("invalid")
                self.assertFalse(app.export_step("new.step", blade_only=True))
                app._show_fit(stats)
                self.assertFalse(table.get_children())
                app.operating_vars["collective_deg"].set("5")
                self.assertTrue(app.apply_inputs())
                app._show_fit(stats)
                self.assertFalse(table.get_children())
        finally:
            app.close()
            root.destroy()


@unittest.skipUnless(_cad_available(), "Native CAD required")
class MountedCad(unittest.TestCase):
    def test_touching_containment_and_partial_overlap(self):
        g = _load_gmsh()
        _initialize(g)
        try:
            key = "Geometry.OCCBooleanNonDestructive"
            g.option.setNumber(key, 0)
            for x in (2, 1.5, .5):
                with self.subTest(x=x):
                    g.model.add(str(x))
                    occ = g.model.occ
                    solids = [(3, occ.addBox(0,0,0,2,2,2)), (3, occ.addBox(x,.5,.5,1,1,1))]
                    if x == 2:
                        self.assertEqual(_validate_assembly(g,solids), solids)
                    else:
                        with self.assertRaisesRegex(ValueError, "intersect"):
                            _validate_assembly(g,solids)
                    self.assertEqual(g.option.getNumber(key), 0)
                    self.assertEqual([round(occ.getMass(*s),6) for s in solids], [8, 1])
        finally:
            g.finalize()

    @unittest.skipUnless(importlib.util.find_spec("cadquery"), "Tooling extra required")
    def test_posed_mounted_shoulder_and_clearance(self):
        with tempfile.TemporaryDirectory() as folder:
            for file, style, loft, radius, fillet in (
                    ("hardware-rotor", "circular", "C2", 1, .15),
                    ("two-blade-cyclic-head", "quintic", "C2", 1, .15),
                    ("tail-rotor", "quintic", "C1", .5, .08)):
                doc = Document.open(SAMPLES/(file+".katana"))
                project = replace(doc.project, shoulder_radius_mm=radius, shoulder_style=style,
                                  root_fillet_mm=fillet, loft_mode=loft)
                with self.subTest(file=file):
                    result = export_step(project, Path(folder)/(file+".step"), operating_point=doc.operating_point)
                    rows = result["root_fit"]["blades"]
                    self.assertEqual(len(rows), 2)
                    self.assertEqual(result["shoulder_style"], style)
                    self.assertIn("closed shells", result["fillet_readback"])
                    for row in rows:
                        self.assertAlmostEqual(row["grip_gap_mm"], .5, delta=.001)
                        self.assertAlmostEqual(row["pin_gap_mm"], .05, delta=.001)
            mesh = cad_preview_geometry(project, doc.operating_point)
            self.assertEqual(len(mesh.stats["root_fit"]["blades"]), 2)
            self.assertEqual(mesh.stats["solid_count"], 13)

    def test_conflict_does_not_replace_destination(self):
        with tempfile.TemporaryDirectory() as folder:
            rotor = Project.default("tail-rotor")
            bad = replace(rotor, hardware=replace(rotor.hardware, grip_gap_mm=1), shoulder_radius_mm=.5)
            path = Path(folder)/"previous.step"
            path.write_bytes(b"existing")
            with self.assertRaisesRegex(ValueError, "intersect"):
                export_step(bad, path, overwrite=True)
            self.assertEqual(path.read_bytes(), b"existing")
