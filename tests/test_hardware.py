from dataclasses import replace
from pathlib import Path
import tempfile
import os
import unittest
from katana_app.hardware import RotorHardware
from katana_app.model import Project, OperatingPoint
from katana_app.geometry import export_step, preview_geometry, expected_solid_count
from katana_app.session import Document
from katana_app.cfd import export_cfd_bundle
from test_geometry import _cad_available


def hardware_project():
    return replace(Project(), blade_count=2,root_offset_mm=25,precone_deg=5,azimuth_deg=17,hardware=RotorHardware())


class HardwareTests(unittest.TestCase):
    def test_project_roundtrip_preview_and_invalid_dimensions(self):
        project=hardware_project()
        self.assertEqual(Document.from_dict(Document(project).to_dict()).project,project)
        self.assertEqual(expected_solid_count(project),5)
        self.assertGreater(len(preview_geometry(project).vertices),len(preview_geometry(replace(project,hardware=None)).vertices))
        with self.assertRaises(ValueError): replace(project,hardware=RotorHardware(shaft_bore_mm=20))
        with self.assertRaises(ValueError): replace(project,root_offset_mm=8)

    @unittest.skipUnless(_cad_available(), "Native CAD required")
    def test_complete_hardware_assembly_step_and_cfd_counts(self):
        with tempfile.TemporaryDirectory() as folder:
            project=hardware_project()
            report=export_step(project,Path(folder)/"hardware.step")
            self.assertEqual(report["solid_count"],5)
            self.assertTrue(all(body["volume_mm3"]>0 for body in report["bodies"]))
            manifest=export_cfd_bundle(project,OperatingPoint(),Path(folder)/"cfd")
            self.assertEqual(manifest["cad_validation"]["solid_count"],5)

    @unittest.skipUnless(_cad_available(), "Native CAD required")
    def test_narrow_grip_interference_prevents_publication(self):
        project=replace(hardware_project(),hardware=RotorHardware(grip_gap_mm=1))
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"invalid.step"
            with self.assertRaisesRegex(ValueError,"intersect"):
                export_step(project,path)
            self.assertFalse(path.exists())

    @unittest.skipUnless(os.environ.get("KATANA_UI_TESTS")=="1", "Native Tk required")
    def test_editor_units_and_undo(self):
        import tkinter as tk
        from katana_app.ui import KatanaWindow
        root=tk.Tk();root.withdraw()
        project=replace(hardware_project(),hardware=None,display_units="in")
        app=KatanaWindow(root,Document(project))
        try:
            editor=app.open_hardware_editor()
            editor.enabled.set(True)
            editor.values["grip_gap_mm"].set("0.4")
            self.assertIs(editor.winfo_toplevel(), root)
            self.assertIsNone(root.grab_current())
            self.assertEqual(app.notebook.tab("current", "text"), "Hardware")
            self.assertTrue(app.apply_inputs())
            self.assertAlmostEqual(app.document.project.hardware.grip_gap_mm,10.16)
            app.undo()
            self.assertIsNone(app.document.project.hardware)
            self.assertFalse(editor.enabled.get())
            app.redo()
            self.assertTrue(editor.enabled.get())
            self.assertEqual(editor.values["grip_gap_mm"].get(), "0.4")
            accepted = app.document.project
            editor.values["grip_gap_mm"].set("invalid")
            app.show_page("blade")
            self.assertFalse(app.apply_inputs())
            self.assertIs(app.document.project, accepted)
            self.assertIs(app.open_hardware_editor(), editor)
            self.assertEqual(editor.values["grip_gap_mm"].get(), "invalid")
            app.discard_draft()
            self.assertEqual(editor.values["grip_gap_mm"].get(), "0.4")
            app.unit_var.set("mm")
            app._units_changed()
            self.assertEqual(editor.values["grip_gap_mm"].get(), "10.16")
            editor.enabled.set(False)
            self.assertTrue(app.apply_inputs())
            self.assertIsNone(app.document.project.hardware)
        finally:
            app.close();root.destroy()
