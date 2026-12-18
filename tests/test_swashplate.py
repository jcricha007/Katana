from dataclasses import replace
import json
import math
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from katana_app.geometry import (cad_preview_geometry, expected_solid_count, export_step,
                                 export_swashplate_step, preview_geometry)
from katana_app.hardware import RotorHardware
from katana_app.model import Project
from katana_app.session import Document
from katana_app.swashplate import Swashplate, SwashplateMount, preview_plate
from test_geometry import _cad_available


def sample_plate():
    return Swashplate(name="Test part", bore_mm=8, rotating_od_mm=23, fixed_id_mm=27,
                      outer_mm=40, height_mm=5, pitch_count=2, pitch_pcd_mm=16,
                      pitch_hole_mm=2, pitch_phase_deg=0, servo_count=3,
                      servo_pcd_mm=33, servo_hole_mm=2, servo_phase_deg=15)


def rotor():
    return Project(blade_count=2, root_offset_mm=25, azimuth_deg=17,
                   swashplate=SwashplateMount(sample_plate(), 20))


class SwashplateTests(unittest.TestCase):
    def test_hole_patterns_follow_rotating_and_fixed_frames(self):
        plate = sample_plate()
        rings = plate.rings()
        turned = plate.rings(90)
        self.assertEqual(rings[0][2][0], (0, 8, 2))
        self.assertAlmostEqual(turned[0][2][0][0], -8)
        self.assertAlmostEqual(turned[0][2][0][1], 0)
        self.assertEqual(turned[1:], rings[1:])
        self.assertEqual(replace(plate, pitch_phase_deg=90).rings(), turned)
        self.assertAlmostEqual(rings[2][2][0][0], -16.5 * math.sin(math.radians(15)))
        vertices, edges, faces = preview_plate(plate, 20, 17)
        self.assertEqual({p[2] for p in vertices}, {-22.5, -17.5})
        self.assertTrue(all(0 <= i < len(vertices) for item in edges + faces for i in item))
        self.assertEqual(preview_geometry(rotor()).vertices[-len(vertices):], tuple(vertices))

    def test_rejects_bad_rings_and_patterns(self):
        for inputs in (dict(bore_mm=True), dict(height_mm=float("nan")), dict(name=" "),
                       dict(pitch_count=1), dict(servo_count=3.0), dict(pitch_count=9),
                       dict(fixed_id_mm=23), dict(servo_phase_deg=float("inf")),
                       dict(pitch_hole_mm=7), dict(servo_hole_mm=6),
                       dict(bore_mm=1, pitch_count=8, pitch_pcd_mm=12, pitch_hole_mm=5)):
            with self.subTest(inputs=inputs), self.assertRaises(ValueError):
                replace(sample_plate(), **inputs)

    def test_pairing_guards_and_revision_identity(self):
        project = rotor()
        mount = project.swashplate
        with self.assertRaisesRegex(ValueError, "pitch pickup"):
            replace(project, blade_count=3)
        with self.assertRaisesRegex(ValueError, "shaft bore"):
            replace(project, hardware=RotorHardware(shaft_bore_mm=9))
        with self.assertRaisesRegex(ValueError, "rotor plane"):
            replace(mount, drop_mm=2.5)
        with self.assertRaisesRegex(ValueError, "helicopter"):
            replace(Project.default("fpv-tri-blade"), swashplate=mount)
        renamed = replace(mount, plate=replace(mount.plate, name="New name"))
        self.assertEqual(project.geometry_hash(), replace(project, swashplate=renamed).geometry_hash())
        for change in (None, replace(mount, drop_mm=25),
                       replace(mount, plate=replace(mount.plate, servo_phase_deg=0))):
            self.assertNotEqual(project.geometry_hash(), replace(project, swashplate=change).geometry_hash())

    def test_component_and_project_roundtrip_independently(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "part.swashplate"
            sample_plate().save(path)
            self.assertEqual(Swashplate.load(path), sample_plate())
            with self.assertRaises(FileExistsError):
                sample_plate().save(path)
            record = json.loads(path.read_text())
            record["units"] = "in"
            path.write_text(json.dumps(record))
            with self.assertRaises(ValueError):
                Swashplate.load(path)
            path.write_text('{"plate": {}, "plate": {}}')
            with self.assertRaisesRegex(ValueError, "Duplicate"):
                Swashplate.load(path)
            project_path = Path(folder) / "rotor.katana"
            Document(rotor()).save(project_path)
            path.unlink()
            self.assertEqual(Document.open(project_path).project, rotor())

    def test_legacy_and_invalid_project_data(self):
        record = Document().to_dict()
        record["schema_version"] = 11
        record["project"].pop("swashplate")
        self.assertEqual(Document.from_dict(record).project, Project())
        malformed = Document(rotor()).to_dict()
        malformed["project"]["swashplate"]["unknown"] = 0
        with self.assertRaises(ValueError):
            Document.from_dict(malformed)
        malformed["schema_version"] = 11
        with self.assertRaises(ValueError):
            Document.from_dict(malformed)

    @unittest.skipUnless(_cad_available(), "Native CAD required")
    def test_plate_boolean_volume_and_complete_rotor_readback(self):
        with tempfile.TemporaryDirectory() as folder:
            plate = sample_plate()
            report = export_swashplate_step(plate, Path(folder) / "plate.step")
            self.assertEqual(report["solid_count"], 3)
            expected = [math.pi * plate.height_mm / 4 * (outer**2 - inner**2 - sum(
                diameter**2 for _, _, diameter in holes)) for inner, outer, holes in plate.rings()]
            actual = [body["volume_mm3"] for body in report["bodies"]]
            for measured, goal in zip(sorted(actual), sorted(expected)):
                self.assertAlmostEqual(measured, goal, places=5)
            for project, count in ((rotor(), 5), (replace(rotor(), hardware=RotorHardware()), 8)):
                self.assertEqual(expected_solid_count(project), count)
                report = export_step(project, Path(folder) / f"rotor-{count}.step")
                self.assertEqual(report["solid_count"], count)
                self.assertIn("bearing envelope", report["body_layout"])
                self.assertAlmostEqual(report["bounds_mm"][2], -22.5, places=4)
            self.assertTrue(cad_preview_geometry(project).faces)

    @unittest.skipUnless(_cad_available(), "Native CAD required")
    def test_interference_cannot_replace_export(self):
        project = replace(rotor(), hardware=RotorHardware(), swashplate=SwashplateMount(sample_plate(), 3))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "rotor.step"
            path.write_bytes(b"prior")
            with self.assertRaisesRegex(ValueError, "intersect"):
                export_step(project, path, overwrite=True)
            self.assertEqual(path.read_bytes(), b"prior")

    @unittest.skipUnless(_cad_available() and os.environ.get("KATANA_UI_TESTS") == "1", "Tk and CAD required")
    def test_custom_plate_file_and_isolated_step_without_pairing(self):
        import tkinter as tk
        from katana_app.ui import KatanaWindow
        root = tk.Tk()
        root.withdraw()
        app = KatanaWindow(root, Document())
        try:
            editor = app.show_page("swashplate")
            editor.new()
            for key, number in vars(sample_plate()).items():
                editor.values[key].set(str(number))
            self.assertEqual(editor.values["blade_count"].get(), "2")
            with tempfile.TemporaryDirectory() as directory:
                component = Path(directory) / "custom.swashplate"
                step = Path(directory) / "custom.step"
                with patch("tkinter.filedialog.asksaveasfilename", side_effect=[str(component), str(step)]):
                    editor.save_plate()
                    editor.export_plate()
                self.assertEqual(Swashplate.load(component), sample_plate())
                self.assertTrue(app.jobs.busy, editor.error.get())
                editor.values["servo_count"].set("4")
                end = time.monotonic() + 30
                while app.jobs.busy and time.monotonic() < end:
                    root.update()
                    time.sleep(.02)
                self.assertTrue(step.is_file(), app.status.get())
                self.assertTrue(step.read_bytes().startswith(b"ISO-10303-21;"))
                self.assertIn(sample_plate().geometry_hash()[:12], app.export_details.get())
                self.assertEqual(app.document.project, Project())
        finally:
            app.close()
            root.destroy()

    @unittest.skipUnless(os.environ.get("KATANA_UI_TESTS") == "1", "Native Tk required")
    def test_editor_pair_detach_and_history(self):
        import tkinter as tk
        from katana_app.ui import KatanaWindow
        root = tk.Tk()
        root.withdraw()
        original = replace(Project.default("curved-swept-blade"), display_units="in")
        app = KatanaWindow(root, Document(original))
        try:
            editor = app.show_page("swashplate")
            editor.new()
            self.assertEqual(editor.values["bore_mm"].get(), "")
            self.assertFalse(editor.apply())
            self.assertEqual(app.document.project, original)
            with tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "opened.swashplate"
                sample_plate().save(path)
                with patch("tkinter.filedialog.askopenfilename", return_value=str(path)):
                    editor.open_plate()
                editor.refresh()
                self.assertTrue(editor.viewport.vertices)
                self.assertEqual(editor.plate(), sample_plate())
                editor.tabs.select(editor.rotor)
                editor.values["root_offset_mm"].set("1.25")
                editor.values["drop_mm"].set("1")
                editor.values["blade_count"].set("3")
                self.assertFalse(editor.apply())
                self.assertIn("pitch pickup", editor.error.get())
                editor.values["blade_count"].set("2")
                editor.refresh()
                self.assertEqual(editor.error.get(), "")
                self.assertTrue(editor.apply())
            paired = app.document.project
            self.assertEqual(paired.swashplate, SwashplateMount(sample_plate(), 25.4))
            self.assertEqual(paired.root_offset_mm, 31.75)
            self.assertEqual(paired.stations, original.stations)
            app.undo()
            self.assertEqual(app.document.project, original)
            app.redo()
            self.assertEqual(app.document.project, paired)
            editor = app.show_page("rotor")
            self.assertEqual(editor.candidate(), paired)
            self.assertTrue(editor.detach())
            self.assertEqual(app.document.project, replace(paired, swashplate=None))
            app.undo()
            self.assertEqual(app.document.project, paired)
        finally:
            app.close()
            root.destroy()
