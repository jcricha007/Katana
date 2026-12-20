"""Tail rotor editing, common construction geometry and checked exchange."""
from dataclasses import replace
import math
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from katana_app.design_exports import capture_export_options, restore_export_options
from katana_app.geometry import (cad_preview_geometry, expected_solid_count, export_step,
                                 export_swashplate_step, plate_bodies, preview_geometry)
from katana_app.model import OperatingPoint, Project
from katana_app.session import Document
from katana_app.swashplate import Swashplate, TailSlider
from katana_app.tail_rotor import layout
from test_geometry import _cad_available


def rotor(count=2):
    project = Project.default("tail-rotor")
    return replace(project, blade_count=count, swashplate=replace(
        project.swashplate, plate=TailSlider(pitch_count=count)))


class TailRotorTests(unittest.TestCase):
    def test_fixed_eye_and_rotating_pickups(self):
        for count in range(2, 9):
            project = rotor(count)
            mount = project.swashplate
            plate = mount.plate
            parts = layout(plate, mount.drop_mm, 0, project)
            turned = layout(plate, mount.drop_mm, 31, project)
            self.assertEqual(turned, layout(plate, mount.drop_mm, 31, replace(project, azimuth_deg=31)))
            self.assertEqual(tuple(p.name for p in parts), plate_bodies(plate, paired=True))
            self.assertEqual(parts[3], turned[3])
            self.assertNotEqual(parts[1], turned[1])
            self.assertEqual(expected_solid_count(project), 5 + 4*count)
            self.assertEqual(plate.pitch_phase_deg, max(-40, -180/count))
            self.assertEqual(Document.from_dict(Document(project).to_dict()).project, project)
            for i in range(count):
                link, horn = parts[4+2*i:6+2*i]
                lower, upper = link.cuts
                self.assertAlmostEqual(math.dist(lower.start, upper.start),
                                       plate.link_length(project, mount.drop_mm))
                self.assertEqual(lower.start[2], parts[1].solids[2+2*i].start[2])
                self.assertEqual(upper.start[2], horn.solids[-1].start[2])
            self.assertTrue(preview_geometry(project).faces)

    def test_persistence_and_legacy_records(self):
        sample = Path(__file__).resolve().parents[1] / "samples" / "tail-rotor.katana"
        self.assertEqual(Document.open(sample).project, rotor())
        self.assertEqual(Document.open(sample.with_name("eight-blade-tail-rotor.katana")).project, rotor(8))
        record = Document(rotor(4)).to_dict()
        self.assertEqual(Document.from_dict(record).project, rotor(4))
        with self.assertRaisesRegex(ValueError, "tail slider"):
            Document.from_dict(dict(record, schema_version=23))
        old = Document(Project.default()).to_dict()
        self.assertEqual(Document.from_dict(dict(old, schema_version=23)).project, Project.default())
        slider = TailSlider(input_phase_deg=40)
        self.assertNotEqual(slider.geometry_hash(), TailSlider().geometry_hash())
        options = capture_export_options("plate-step", slider)
        self.assertEqual(restore_export_options("plate-step", options), slider)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "tail.swashplate"
            slider.save(path)
            self.assertEqual(Swashplate.load(path), slider)

    def test_clearance_and_count_checks(self):
        for edits in (dict(shaft_mm=5.4), dict(pitch_count=1), dict(pitch_count=9),
                      dict(pitch_count=3.5), dict(sleeve_od_mm=7),
                      dict(outer_mm=12), dict(input_radius_mm=10), dict(pitch_pcd_mm=24)):
            with self.subTest(edits=edits), self.assertRaises(ValueError):
                TailSlider(**edits)
        project = rotor()
        for edits in (dict(blade_count=3), dict(hardware=None), dict(root_offset_mm=10),
                      dict(swashplate=replace(project.swashplate, drop_mm=15))):
            with self.subTest(edits=edits), self.assertRaises(ValueError):
                replace(project, **edits)

    @unittest.skipUnless(_cad_available(), "Gmsh required")
    def test_checked_bodies_and_posed_export(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder)
            self.assertEqual(cad_preview_geometry(rotor()).stats["solid_count"], 13)
            slider = export_swashplate_step(TailSlider(), target / "slider.step")
            self.assertEqual(slider["solid_count"], 4)
            for n in range(2, 9):
                project = replace(rotor(n), azimuth_deg=25)
                report = export_step(project, target / f"tail-{n}.step",
                                     operating_point=OperatingPoint(collective_deg=-8))
                self.assertEqual(report["solid_count"], expected_solid_count(project))


@unittest.skipUnless(os.environ.get("KATANA_UI_TESTS") == "1", "Native Tk required")
class TailDesktopTests(unittest.TestCase):
    def setUp(self):
        import tkinter as tk
        from katana_app.ui import KatanaWindow
        self.root = tk.Tk()
        self.root.withdraw()
        self.app = KatanaWindow(self.root)
        self.addCleanup(self.root.destroy)
        self.addCleanup(self.app.close)
        self.addCleanup(self.app.progress.stop)

    def test_starter_edits_and_reopen(self):
        app = self.app
        original = app.document
        editor = app.show_page("tail")
        self.root.update()
        self.assertIs(app.document, original)
        self.assertIs(app.active_view(), editor.viewport)
        with patch("katana_app.ui.messagebox.askyesnocancel", return_value=None):
            self.assertFalse(app.new_project("tail-rotor"))
        self.assertIs(app.document, original)
        with patch("katana_app.ui.messagebox.askyesnocancel", return_value=False):
            self.assertTrue(app.new_project("tail-rotor"))
        self.root.update()
        whole = editor.viewport._fit_span
        app.vars["blade_count"].set("3")
        editor.selector.current(2)
        editor._select_station(None)
        app.station_vars["chord_mm"].set("23")
        editor.tabs.select(editor.control)
        self.root.update()
        self.assertEqual(editor.viewport.orientation.get(), "Under hub")
        self.assertLess(editor.viewport._fit_span[0], whole[0])
        editor.values["drop_mm"].set("32")
        self.assertTrue(app.apply_inputs(), app.warning.get())
        project = app.document.project
        self.assertEqual(project.stations[2].chord_mm, 23)
        self.assertEqual(project.swashplate.plate.pitch_count, 3)
        self.assertEqual(project.swashplate.drop_mm, 32)
        app.undo()
        self.assertEqual(app.document.project.swashplate.drop_mm, 30)
        app.redo()
        app.unit_var.set("in")
        app._units_changed()
        self.assertAlmostEqual(float(editor.values["drop_mm"].get()), 32/25.4)
        editor.values["drop_mm"].set("0")
        self.assertFalse(app.apply_inputs())
        self.assertFalse(app.export_step("invalid.step"))
        app.show_page("hardware")
        self.assertIs(app.show_page("tail"), editor)
        self.assertEqual(editor.values["drop_mm"].get(), "0")
        app.discard_draft()
        self.assertEqual(app.document.project.geometry_hash(), project.geometry_hash())
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "tail.katana"
            self.assertTrue(app.save_project(path))
            self.assertTrue(app.new_project())
            self.assertEqual(app.workspace.select(), str(app.design_tab))
            with patch("katana_app.ui.messagebox.askyesnocancel", return_value=False):
                self.assertTrue(app.open_project(path))
            self.assertEqual(app.workspace.select(), str(app.tail_tab))
            self.assertEqual(app.document.project, replace(project, display_units="in"))

    def test_typed_blade_count_updates_pickups_phase_and_history(self):
        app = self.app
        with patch("katana_app.ui.messagebox.askyesnocancel", return_value=False):
            self.assertTrue(app.new_project("tail-rotor"))
        editor = app.tail_editor
        self.assertEqual(editor.blade_count.winfo_class(), "TEntry")
        for invalid in ("", "abc", "1", "3.5", "9"):
            editor.blade_count.delete(0, "end")
            editor.blade_count.insert(0, invalid)
            self.assertFalse(app.apply_inputs())
            self.assertEqual(app.document.project, rotor(2))
            self.assertEqual(editor.blade_count.get(), invalid)
            self.assertTrue(editor.solid.instate(["disabled"]))
        for count in (3, 4, 5, 6, 7, 8, 2):
            editor.blade_count.delete(0, "end")
            editor.blade_count.insert(0, str(count))
            self.assertTrue(app.apply_inputs(), app.warning.get())
            self.root.update()
            self.assertEqual(app.document.project, rotor(count))
            self.assertAlmostEqual(float(editor.values["pitch_phase_deg"].get()), max(-40, -180/count))
            self.assertIn(f"{count} links", editor.link_note.get())
            self.assertIn(f"{360/count:.2f}°", editor.summary.get())
        app.undo()
        self.assertEqual(app.document.project, rotor(8))
        self.assertEqual(editor.blade_count.get(), "8")
        self.assertEqual(editor.fitted_count, 8)
        app.redo()
        self.assertEqual(app.document.project, rotor(2))
        editor.values["pitch_phase_deg"].set("-24")
        app.vars["blade_count"].set("6")
        self.assertTrue(app.apply_inputs())
        self.assertEqual(app.document.project.swashplate.plate.pitch_phase_deg, -24)

    def test_component_exports_leave_document_unchanged(self):
        app = self.app
        with patch("katana_app.ui.messagebox.askyesnocancel", return_value=False):
            self.assertTrue(app.new_project("tail-rotor"))
        original = app.document.project
        with patch("katana_app.tail_editor.filedialog.asksaveasfilename", return_value="part.step"), \
                patch.object(app.jobs, "submit", return_value="test") as submit:
            self.assertTrue(app.tail_editor.export_part("blade"))
            blade = submit.call_args.args[1]
            self.assertEqual(expected_solid_count(blade), 1)
            self.assertEqual(blade.stations, original.stations)
            self.assertTrue(app.tail_editor.export_part("slider"))
            self.assertEqual(submit.call_args.kwargs["options"], original.swashplate.plate)
        self.assertEqual(app.document.project, original)
