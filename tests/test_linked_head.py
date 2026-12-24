"""Checks for the three-blade reference layout and its two CAD paths."""
from dataclasses import replace
import json
import math
import os
from pathlib import Path
import tempfile
import unittest

from katana_app.design_exports import capture_export_options, restore_export_options
from katana_app.geometry import (cad_preview_geometry, expected_solid_count, export_step,
                                 export_swashplate_step, preview_geometry)
from katana_app.linked_head import layout, part_names
from katana_app.hardware import RotorHardware
from katana_app.model import Project
from katana_app.swashplate import SwashplateMount
from katana_app.session import Document
from katana_app.swashplate import CYCLIC_HEAD, PRESETS, THREE_BLADE, TWO_BLADE, Swashplate, preview_plate
from test_geometry import _cad_available


def example():
    return Document.open(Path(__file__).parents[1] / "samples" / "three-blade-linked-head.katana").project


def servo_project():
    return replace(Project(), blade_count=2, root_offset_mm=42, azimuth_deg=17,
                   hardware=RotorHardware(shaft_bore_mm=TWO_BLADE.bore_mm, grip_width_mm=18),
                   swashplate=SwashplateMount(TWO_BLADE, TWO_BLADE.suggested_drop))


class LinkedHeadTests(unittest.TestCase):
    def test_servo_head_frames_and_reopen(self):
        parts = {part.name: part for part in layout(TWO_BLADE)}
        turned = {part.name: part for part in layout(TWO_BLADE, azimuth=27)}
        self.assertEqual(tuple(parts), part_names(False, guided=True, servo_head=True))
        self.assertNotIn("Pitch link 3", parts)
        for name in ("Control link 3", "Servo housing 2", "Servo arm 1", "Stationary plate and control balls"):
            self.assertEqual(parts[name], turned[name])
        for name in ("Pitch link 2", "Upper scissor opposite", "Rotor yoke and pitch horns"):
            self.assertNotEqual(parts[name], turned[name])
        project = servo_project()
        data = Document(project).to_dict()
        self.assertEqual(Document.from_dict(data).project, project)
        with self.assertRaisesRegex(ValueError, "servo head"):
            Document.from_dict(dict(data, schema_version=21))
        edited = replace(TWO_BLADE, servo_height_mm=24, servo_arm_mm=12)
        self.assertNotEqual(edited.geometry_hash(), TWO_BLADE.geometry_hash())
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "two.swashplate"
            edited.save(path)
            self.assertEqual(Swashplate.load(path), edited)
        with self.assertRaises(ValueError):
            replace(edited, servo_arm_mm=4)

    @unittest.skipUnless(_cad_available(), "Native CAD required")
    def test_servo_head_step_and_paired_solid_preview(self):
        project = servo_project()
        with tempfile.TemporaryDirectory() as folder:
            head = export_swashplate_step(TWO_BLADE, Path(folder) / "head.step")
            self.assertEqual(head["solid_count"], 29)
            rotor = export_step(project, Path(folder) / "paired.step")
            self.assertEqual(rotor["solid_count"], 35)
            self.assertIn("Pitch horn 2", rotor["body_layout"])
            self.assertNotIn("Rotor yoke", rotor["body_layout"])
            self.assertEqual(cad_preview_geometry(project).stats["solid_count"], 35)

    def test_reference_centers_and_phase(self):
        p = PRESETS["Three-blade linked head"]
        parts = layout(p)
        self.assertEqual(tuple(part.name for part in parts), part_names(False))
        for item in parts:
            if item.name.startswith(("Pitch link", "Control link")):
                a, b = [cut.center for cut in item.cuts]
                pitch = item.name.startswith("Pitch")
                self.assertAlmostEqual(math.hypot(*a[:2]) * 2, 57 if pitch else 55)
                self.assertAlmostEqual(math.dist(a, b), 36 if pitch else 40.35)
        turned = {item.name: item for item in layout(p, azimuth=90)}
        for item in parts:
            if item.name.startswith(("Control", "Stationary", "Mast", "Gimbal")):
                self.assertEqual(turned[item.name], item)
            if item.name.startswith(("Pitch link", "Rotating", "Lower scissor", "Upper scissor")):
                self.assertNotEqual(turned[item.name], item)
        self.assertEqual(p.mast_length_mm, 118.4)
        self.assertEqual(p.ball_mm, 5.5)

    def test_sample_and_component_reopen_without_stl_files(self):
        project = example()
        self.assertEqual(project.swashplate.plate, THREE_BLADE)
        self.assertEqual(expected_solid_count(project), 27)
        self.assertEqual(Document.from_dict(Document(project).to_dict()).project, project)
        edited = replace(THREE_BLADE, upper_link_mm=35, pitch_phase_deg=-28)
        options = capture_export_options("plate-step", edited)
        self.assertEqual(restore_export_options("plate-step", options), edited)
        self.assertNotEqual(edited.geometry_hash(), THREE_BLADE.geometry_hash())
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "head.swashplate"
            edited.save(path)
            self.assertEqual(Swashplate.load(path), edited)
            data = json.loads(path.read_text())
            data["schema_version"] = 1
            path.write_text(json.dumps(data))
            with self.assertRaises(ValueError):
                Swashplate.load(path)

    def test_guards_for_incompatible_placement_and_dimensions(self):
        rotor = example()
        for change in (dict(bore_mm=7), dict(mast_length_mm=50), dict(pitch_pcd_mm=33),
                       dict(servo_pcd_mm=33), dict(spacing_mm=4), dict(upper_link_mm=1),
                       dict(lower_link_mm=float("nan")), dict(ball_mm=0)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                replace(THREE_BLADE, **change)
        for change in (dict(hardware=None), dict(blade_count=2), dict(root_offset_mm=20),
                       dict(hardware=replace(rotor.hardware, shaft_bore_mm=6)),
                       dict(swashplate=replace(rotor.swashplate, drop_mm=38))):
            with self.subTest(change=change), self.assertRaises(ValueError):
                replace(rotor, **change)

    def test_preview_matches_placed_assembly(self):
        project = replace(example(), azimuth_deg=17)
        vertices, edges, faces = preview_plate(THREE_BLADE, project.swashplate.drop_mm,
                                              project.azimuth_deg, project)
        self.assertTrue(all(0 <= i < len(vertices) for item in edges + faces for i in item))
        self.assertEqual(preview_geometry(project).vertices[-len(vertices):], tuple(vertices))
        self.assertAlmostEqual(min(p[2] for p in vertices), -112.4)
        self.assertAlmostEqual(max(p[2] for p in vertices), 6)

    @unittest.skipUnless(_cad_available(), "Native CAD required")
    def test_standalone_and_rotated_assembly_step(self):
        with tempfile.TemporaryDirectory() as folder:
            plate = export_swashplate_step(THREE_BLADE, Path(folder) / "head.step")
            self.assertEqual(plate["solid_count"], 17)
            self.assertAlmostEqual(plate["bounds_mm"][5] - plate["bounds_mm"][2], 118.4, places=4)
            self.assertIn("Knee pivot", plate["body_layout"])
            project = replace(example(), azimuth_deg=17)
            report = export_step(project, Path(folder) / "rotor.step")
            self.assertEqual(report["solid_count"], 27)
            self.assertTrue(all(body["volume_mm3"] > 0 for body in report["bodies"]))
            self.assertIn("Pitch horn 3", report["body_layout"])
            self.assertEqual(cad_preview_geometry(project).stats["solid_count"], 27)

    @unittest.skipUnless(os.environ.get("KATANA_UI_TESTS") == "1", "Native Tk required")
    def test_choose_edit_pair_and_detach(self):
        import tkinter as tk
        from katana_app.ui import KatanaWindow
        from katana_app.model import Project
        root = tk.Tk()
        root.withdraw()
        blade = replace(Project.default("curved-swept-blade"), display_units="in")
        app = KatanaWindow(root, Document(blade))
        try:
            editor = app.show_page("swashplate")
            self.assertEqual(editor.plate(), CYCLIC_HEAD)
            self.assertEqual(editor.candidate().blade_count, 2)
            self.assertTrue(editor.cyclic_form.grid_info())
            editor.preset.set(TWO_BLADE.name)
            editor.choose_preset()
            self.assertEqual(editor.plate(), TWO_BLADE)
            self.assertFalse(editor.cyclic_form.grid_info())
            self.assertTrue(editor.servo_form.grid_info())
            editor.new()
            self.assertFalse(editor.servo_form.grid_info())
            self.assertEqual(editor.preset.get(), "Custom")
            editor.preset.set(THREE_BLADE.name)
            editor.choose_preset()
            editor.values["servo_phase_deg"].set("12")
            self.assertEqual(editor.plate().servo_phase_deg, 12)
            editor.tabs.select(editor.rotor)
            editor.refresh()
            self.assertEqual(editor.error.get(), "")
            full = editor.viewport._fit_span
            editor.head_detail()
            self.assertLess(max(editor.viewport._fit_span), max(full))
            self.assertTrue(editor.apply())
            project = app.document.project
            self.assertEqual(project.blade_count, 3)
            self.assertEqual(project.hardware.shaft_bore_mm, 7.3)
            self.assertEqual(project.stations, blade.stations)
            self.assertEqual(project.swashplate.plate.servo_phase_deg, 12)
            editor = app.show_page("rotor")
            self.assertEqual(editor.candidate(), project)
            self.assertTrue(editor.detach())
            app.undo()
            self.assertEqual(app.document.project, project)
            app.undo()
            self.assertEqual(app.document.project, blade)
        finally:
            app.close()
            root.destroy()
