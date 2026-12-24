"""Checks for the cyclic head, its three controls, and the neutral CAD bodies."""
from dataclasses import replace
import importlib.util
import math
import os
from pathlib import Path
import tempfile
import unittest

from katana_app.cyclic_rotor import NAMES, horn_station, layout as rotor_layout
from katana_app.design_exports import capture_export_options, restore_export_options
from katana_app.geometry import (cad_preview_geometry, export_step, export_swashplate_step,
                                 expected_solid_count, place_blade_point, plate_bodies)
from katana_app.hardware import RotorHardware
from katana_app.linked_head import Ball, Cylinder, INSPECTIONS, inspect_parts, layout, radial
from katana_app.model import Project
from katana_app.session import Document
from katana_app.swashplate import CYCLIC_HEAD, TWO_BLADE, Swashplate, SwashplateMount
from test_geometry import _cad_available


def mounted(plate=CYCLIC_HEAD):
    return replace(Project(), blade_count=2, azimuth_deg=17, root_offset_mm=42,
                   hardware=RotorHardware(shaft_bore_mm=plate.bore_mm, grip_width_mm=18),
                   swashplate=SwashplateMount(plate, plate.suggested_drop))


class CyclicHeadTests(unittest.TestCase):
    def test_three_horizontal_spindles_tangent_arms_and_seated_links(self):
        for p in (CYCLIC_HEAD, replace(CYCLIC_HEAD, servo_phase_deg=-29, servo_arm_mm=15,
                                     servo_height_mm=27, servo_depth_mm=19, servo_width_mm=17)):
            parts = {item.name: item for item in layout(p)}
            turned = {item.name: item for item in layout(p, azimuth=25)}
            self.assertEqual(tuple(parts), plate_bodies(p))
            self.assertEqual(len([name for name in parts if name.startswith("Servo housing")]), 3)
            self.assertEqual(len([name for name in parts if name.startswith("Pitch link")]), 2)
            for name, part in parts.items():
                if part.group == "Servo bank" or name in ("Stationary plate and control balls", "Bearing retainer"):
                    self.assertEqual(part, turned[name])
            self.assertNotEqual(parts["Pitch link 1"], turned["Pitch link 1"])
            for i in range(3):
                angle = p.servo_phase_deg + i*120
                arm = parts[f"Servo arm {i+1}"]
                ball, = [solid for solid in arm.solids if isinstance(solid, Ball)]
                link = parts[f"Control link {i+1}"]
                top, bottom = link.cuts
                self.assertEqual(ball.center, bottom.center)
                self.assertEqual(top.center[:2], bottom.center[:2])
                self.assertAlmostEqual(math.dist(top.center, bottom.center), p.lower_link_mm)
                self.assertAlmostEqual(bottom.radius - ball.radius, .13)
                self.assertIn(Ball(top.center, ball.radius), parts["Stationary plate and control balls"].solids)
                self.assertEqual(ball.center, radial(angle, p.servo_pcd_mm/2, -p.spacing_mm/2-p.lower_link_mm))
                # Distance from ball to the spindle axis, independent of stud length.
                shaft = next(item for item in parts[f"Servo housing {i+1}"].solids
                             if isinstance(item, Cylinder) and item.radius == 1.9)
                x, y, z = shaft.start
                dx, dy, dz = (a-b for a, b in zip(shaft.end, shaft.start))
                self.assertAlmostEqual(dz, 0)
                self.assertAlmostEqual(z, ball.center[2])
                self.assertAlmostEqual(dx*math.cos(math.radians(angle)) +
                                       dy*math.sin(math.radians(angle)), 0)
                length = abs(dx*(ball.center[1]-y) - dy*(ball.center[0]-x)) / math.hypot(dx, dy)
                self.assertAlmostEqual(length, p.servo_arm_mm)

    def test_two_blade_example_and_linkage(self):
        path = Path(__file__).resolve().parents[1]/"samples"/"two-blade-cyclic-head.katana"
        sample = Document.open(path).project
        self.assertEqual(sample.swashplate.plate, CYCLIC_HEAD)
        self.assertEqual(sample.blade_count, 2)
        self.assertEqual(expected_solid_count(sample), 48)
        for azimuth, collective in ((0, 0), (43, 6), (180, -4)):
            project = replace(sample, azimuth_deg=azimuth)
            yoke, *hardware = rotor_layout(project, collective)
            self.assertEqual([yoke.name]+[item.name for item in hardware], list(NAMES))
            head = {item.name: item for item in layout(CYCLIC_HEAD, sample.swashplate.drop_mm,
                                                      azimuth, project, collective)}
            centers = []
            for i in range(2):
                grip, pin = hardware[i], hardware[i+2]
                shaft = yoke.solids[-3+2*i]
                self.assertAlmostEqual(grip.cuts[0].radius-shaft.radius, .12)
                self.assertAlmostEqual(grip.cuts[1].radius-pin.solids[0].radius,
                                       project.hardware.pin_clearance_mm/2)
                horn = head[f"Pitch horn {i+1}"]
                post = horn.solids[0]
                h = project.hardware
                seat = (0, horn_station(project)-project.root_offset_mm, -h.grip_gap_mm/2-h.plate_thickness_mm)
                self.assertEqual(post.start, place_blade_point(project, seat, i, collective))
                tip = horn.solids[-1].center
                self.assertEqual(tip, head[f"Pitch link {i+1}"].cuts[1].center)
                centers.append(tip)
            self.assertAlmostEqual(math.dist(*centers), CYCLIC_HEAD.pitch_pcd_mm)
        with self.assertRaisesRegex(ValueError, "one pitch pickup"):
            replace(sample, blade_count=3)
        with self.assertRaisesRegex(ValueError, "cyclic grip"):
            replace(sample, hardware=replace(sample.hardware, grip_width_mm=7))
        with self.assertRaisesRegex(ValueError, "pin end margin"):
            replace(sample, hardware=replace(sample.hardware, pin_end_margin_mm=2))

    def test_legacy_and_edited_heads_roundtrip(self):
        old = mounted(TWO_BLADE)
        self.assertEqual(Document.from_dict(dict(Document(old).to_dict(), schema_version=22)).project, old)
        edited = replace(CYCLIC_HEAD, servo_arm_mm=17, rod_diameter_mm=2.2)
        project = mounted(edited)
        self.assertNotEqual(edited.geometry_hash(), CYCLIC_HEAD.geometry_hash())
        record = Document(project).to_dict()
        self.assertEqual(Document.from_dict(record).project, project)
        with self.assertRaisesRegex(ValueError, "cyclic"):
            Document.from_dict(dict(record, schema_version=22))
        options = capture_export_options("plate-step", edited)
        self.assertEqual(restore_export_options("plate-step", options), edited)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"cyclic.swashplate"
            edited.save(path)
            self.assertEqual(Swashplate.load(path), edited)

    def test_limits_and_clearances(self):
        for change in (dict(servo_height_mm=19), dict(servo_width_mm=12), dict(servo_depth_mm=40),
                       dict(rod_diameter_mm=0), dict(outer_mm=30), dict(lower_link_mm=12),
                       dict(mast_length_mm=114), dict(mast_mm=4, bore_mm=12)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                replace(CYCLIC_HEAD, **change)

    @unittest.skipUnless(_cad_available(), "Native CAD required")
    def test_step_readback_and_rotated_assembly(self):
        with tempfile.TemporaryDirectory() as folder:
            plate = Path(folder)/"cyclic.step"
            assembly = Path(folder)/"paired.step"
            project = mounted()
            report = export_swashplate_step(CYCLIC_HEAD, plate)
            self.assertEqual(report["solid_count"], 40)
            self.assertIn("Mast support bearing", report["body_layout"])
            paired = export_step(project, assembly)
            self.assertEqual(paired["solid_count"], 48)
            for name in NAMES:
                self.assertIn(name, paired["body_layout"])
            self.assertIn("Servo mounting bolt 6", paired["body_layout"])
            self.assertNotIn("Rotor yoke", paired["body_layout"])
            if importlib.util.find_spec("cadquery"):
                import cadquery as cq
                for path, expected in ((plate, 40), (assembly, 48)):
                    solids = cq.importers.importStep(str(path)).solids().vals()
                    self.assertEqual(len(solids), expected)
                    self.assertTrue(all(s.isValid() and s.Volume() > 0 and
                                        all(shell.Closed() for shell in s.Shells()) for s in solids))
            self.assertEqual(cad_preview_geometry(project).stats["solid_count"], 48)

    @unittest.skipUnless(os.environ.get("KATANA_UI_TESTS") == "1", "Native Tk required")
    def test_inspect_apply_undo_and_units(self):
        import tkinter as tk
        from katana_app.ui import KatanaWindow
        root = tk.Tk()
        root.withdraw()
        original = replace(Project(), display_units="in")
        app = KatanaWindow(root, Document(original))
        try:
            editor = app.show_page("swashplate")
            editor.values["servo_depth_mm"].set("0.9")
            candidate = editor.candidate()
            self.assertAlmostEqual(candidate.swashplate.plate.servo_depth_mm, 22.86)
            full_size = len(editor.viewport.vertices)
            for selection in INSPECTIONS[1:]:
                editor.inspection.set(selection)
                editor._inspect()
                self.assertTrue(inspect_parts(layout(CYCLIC_HEAD), selection))
                self.assertLess(0, len(editor.viewport.vertices))
                self.assertLess(len(editor.viewport.vertices), full_size)
                self.assertEqual(editor.candidate(), candidate)
                self.assertEqual(app.document.project, original)
            app.show_page("rotor")
            self.assertGreater(len(editor.viewport.vertices), full_size)
            self.assertTrue(editor.apply())
            self.assertEqual(app.document.project, candidate)
            app.undo()
            self.assertEqual(app.document.project, original)
        finally:
            app.close()
            root.destroy()
