"""Static stationary interfaces and compatibility with the original linked rotor."""
from dataclasses import replace
import importlib.util
import json
import math
import os
from pathlib import Path
import tempfile
import unittest

from katana_app.design_exports import capture_export_options, restore_export_options
from katana_app.geometry import (cad_preview_geometry, expected_solid_count, export_step,
                                 export_swashplate_step, plate_bodies)
from katana_app.linked_head import Ball, layout
from katana_app.model import Project
from katana_app.session import Document
from katana_app.swashplate import GUIDED_HEAD, THREE_BLADE, Swashplate
from test_geometry import _cad_available


SAMPLES = Path(__file__).resolve().parents[1] / "samples"


class GuidedHeadTests(unittest.TestCase):
    def test_static_mounts_and_actual_guide_gap(self):
        for phase, gap in ((0, .25), (31, .05), (-75, 1.5)):
            plate = replace(GUIDED_HEAD, servo_phase_deg=phase, guide_gap_mm=gap,
                            servo_pcd_mm=60, lower_link_mm=41)
            parts = layout(plate, drop=54)
            self.assertEqual(tuple(p.name for p in parts), plate_bodies(plate))
            base = parts[-1]
            self.assertEqual(base, layout(plate, drop=54, azimuth=73)[-1])
            balls = [s.center for s in base.solids if isinstance(s, Ball)]
            eyes = [p.cuts[1].center for p in parts if p.name.startswith("Control link")]
            self.assertEqual(len(balls), 3)
            self.assertEqual(balls, eyes)
            stop = next(p for p in parts if p.name.startswith("Stationary")).solids[-1]
            for post in base.solids[-2:]:
                self.assertLess(post.start[2], stop.center[2])
                self.assertGreater(post.end[2], stop.center[2])
                distance = math.dist(post.start[:2], stop.center[:2])
                self.assertAlmostEqual(distance - post.radius - stop.radius, gap)
            self.assertEqual(len(base.cuts), 4)

    def test_dimensions_and_worker_roundtrip(self):
        for change in (dict(base_thickness_mm=2), dict(guide_gap_mm=0),
                       dict(guide_gap_mm=2), dict(guide_gap_mm=float("nan"))):
            with self.assertRaises(ValueError):
                replace(GUIDED_HEAD, **change)
        edited = replace(GUIDED_HEAD, base_thickness_mm=6, guide_gap_mm=.4)
        self.assertNotEqual(edited.geometry_hash(), GUIDED_HEAD.geometry_hash())
        options = capture_export_options("plate-step", edited)
        self.assertEqual(restore_export_options("plate-step", options), edited)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test.swashplate"
            edited.save(path)
            self.assertEqual(Swashplate.load(path), edited)
            data = json.loads(path.read_text())
            data["schema_version"] = 2
            path.write_text(json.dumps(data))
            with self.assertRaises(ValueError):
                Swashplate.load(path)

    def test_old_and_new_projects_keep_distinct_geometry(self):
        old = Document.open(SAMPLES / "three-blade-linked-head.katana").project
        new = Document.open(SAMPLES / "guided-three-blade-head.katana")
        self.assertEqual(old.swashplate.plate, THREE_BLADE)
        self.assertEqual(new.project.swashplate.plate, GUIDED_HEAD)
        self.assertEqual(expected_solid_count(old), 27)
        self.assertEqual(expected_solid_count(new.project), 28)
        self.assertNotEqual(old.geometry_hash(), new.project.geometry_hash())
        data = new.to_dict()
        self.assertEqual(Document.from_dict(data).project, new.project)
        data["schema_version"] = 12
        with self.assertRaisesRegex(ValueError, "guided head"):
            Document.from_dict(data)

    @unittest.skipUnless(_cad_available(), "Native CAD required")
    def test_guided_step_and_preview(self):
        project = Document.open(SAMPLES / "guided-three-blade-head.katana").project
        with tempfile.TemporaryDirectory() as folder:
            plate = export_swashplate_step(GUIDED_HEAD, Path(folder) / "plate.step")
            self.assertEqual(plate["solid_count"], 18)
            rotor = export_step(replace(project, azimuth_deg=17), Path(folder) / "rotor.step")
            self.assertEqual(rotor["solid_count"], 28)
            self.assertIn("anti-rotation guide", rotor["body_layout"])
            if importlib.util.find_spec("cadquery"):
                import cadquery as cq
                parts = cq.importers.importStep(str(Path(folder) / "rotor.step")).solids().vals()
                self.assertEqual(len(parts), 28)
                self.assertTrue(all(p.isValid() and p.Volume() > 0 for p in parts))
                # The deck is the lowest part of this sample. STEP body order may change.
                base = min(parts, key=lambda p: p.BoundingBox().zmin)
                nearby = [p for p in parts if p is not base and p.BoundingBox().zmin < -55]
                gaps = sorted(base.distance(p) for p in nearby)
                self.assertEqual(len([d for d in gaps if d < 1]), 4)
                for measured, nominal in zip(gaps, (.13, .13, .13, GUIDED_HEAD.guide_gap_mm)):
                    self.assertAlmostEqual(measured, nominal, places=4)
            self.assertEqual(cad_preview_geometry(project).stats["solid_count"], 28)

    @unittest.skipUnless(os.environ.get("KATANA_UI_TESTS") == "1", "Native Tk required")
    def test_inch_editor_pair_reopen_and_undo(self):
        import tkinter as tk
        from katana_app.ui import KatanaWindow
        root = tk.Tk()
        root.withdraw()
        blade = replace(Project.default("curved-swept-blade"), display_units="in")
        app = KatanaWindow(root, Document(blade))
        try:
            editor = app.show_page("swashplate")
            editor.preset.set(GUIDED_HEAD.name)
            editor.choose_preset()
            self.assertEqual(editor.plate(), GUIDED_HEAD)
            editor.values["guide_gap_mm"].set("0.01")
            editor.values["base_thickness_mm"].set("0.25")
            editor.refresh()
            self.assertEqual(editor.error.get(), "")
            self.assertTrue(editor.apply())
            plate = app.document.project.swashplate.plate
            self.assertAlmostEqual(plate.guide_gap_mm, .254)
            self.assertAlmostEqual(plate.base_thickness_mm, 6.35)
            editor = app.show_page("rotor")
            self.assertEqual(editor.candidate(), app.document.project)
            editor.destroy()
            app.undo()
            self.assertEqual(app.document.project, blade)
        finally:
            app.close()
            root.destroy()
