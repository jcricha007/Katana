import copy
from dataclasses import replace
import json
import os
from pathlib import Path
import tempfile
import tkinter as tk
import unittest
from unittest.mock import patch

from katana_app.model import Project
from katana_app.reference_inspector import (
    _STLUnitsDialog, choose_reference_request, format_reference_report,
    save_reference_report, show_reference_report,
)


def mesh_report():
    return {
        "schema_version": 1, "source_name": "reference.stl", "source_sha256": "a" * 64,
        "source_bytes": 684, "format": "binary_stl", "source_units": "in", "units": "mm",
        "bounds_mm": [0, -25.4, 0, 25.4, 0, 25.4], "extents_mm": [25.4, 25.4, 25.4],
        "triangle_count": 12, "unique_vertex_count": 8, "surface_area_mm2": 3870.96,
        "topology": {"all_edges_paired": True, "boundary_edges": 0, "nonmanifold_edges": 0,
                     "inconsistent_winding_edges": 0, "degenerate_triangles": 0, "duplicate_triangles": 0},
        "warnings": ["Mesh inspection is not a manufacturing approval."],
        "comparison": {"project_extents_mm": [20, 30, 10], "extents_delta_mm": [5.4, -4.6, 15.4],
                       "project_bounds_mm": [0, -30, 0, 20, 0, 10],
                       "bounds_delta_mm": [0, 4.6, 0, 5.4, 0, 15.4],
                       "collective_deg": 14},
    }


class ReferenceInspectorTests(unittest.TestCase):
    def test_report_explains_units_deltas_and_limits_without_solid_claim(self):
        report = mesh_report()
        before = copy.deepcopy(report)
        rendered = format_reference_report(report)
        self.assertIn("Source units: in", rendered)
        self.assertIn("Reported dimensions: millimetres (mm)", rendered)
        self.assertIn("X: 25.4", rendered)
        self.assertIn("Y: -25.4", rendered)
        self.assertIn("Reference minus design size (mm)    X: 5.4  |  Y: -4.6  |  Z: 15.4", rendered)
        self.assertIn("Reference minus design minimum (mm)    X: 0  |  Y: 4.6  |  Z: 0", rendered)
        self.assertIn("Collective: 14°", rendered)
        self.assertIn("same origin and axes are assumed", rendered)
        self.assertIn("Edge checks do not establish a valid manufacturing solid", rendered)
        self.assertIn("Every edge has two incident triangles: Yes", rendered)
        self.assertNotIn("Solid volume", rendered)
        self.assertEqual(report, before)

    def test_step_report_distinguishes_solid_and_surface_only_imports(self):
        report = mesh_report()
        report.update(format="step_brep", source_units="embedded STEP units", solid_count=1,
                      face_count=6, volume_mm3=24)
        del report["comparison"]
        rendered = format_reference_report(report)
        self.assertIn("Source units: embedded STEP units", rendered)
        self.assertIn("Solids: 1  |  Faces: 6", rendered)
        self.assertIn("Solid volume (mm³): 24", rendered)
        self.assertNotIn("STL MESH", rendered)
        self.assertIn("No current-design comparison", rendered)
        report.update(solid_count=0, volume_mm3=None)
        self.assertIn("Solid volume: unavailable (no solids)", format_reference_report(report))

    def test_stl_units_are_requested_independently_of_project_units_and_cancel_stops(self):
        project = replace(Project.default(), display_units="in")
        before = project.geometry_hash()
        parent = object()
        with patch("katana_app.reference_inspector.filedialog.askopenfilename", return_value="blade.STL"), \
                patch("katana_app.reference_inspector._choose_stl_units", return_value=None) as units:
            self.assertIsNone(choose_reference_request(parent, project))
            units.assert_called_once_with(parent, "blade.STL")
        for unit in ("mm", "in", "m"):
            with self.subTest(unit=unit), \
                    patch("katana_app.reference_inspector.filedialog.askopenfilename", return_value="blade.STL"), \
                    patch("katana_app.reference_inspector._choose_stl_units", return_value=unit):
                self.assertEqual(choose_reference_request(parent, project), {"source": "blade.STL", "units": unit})
        self.assertEqual(project.geometry_hash(), before)

    def test_step_embedded_units_and_cancelled_file_picker_skip_stl_units(self):
        for source in ("blade.STEP", "blade.stp", ""):
            with self.subTest(source=source), \
                    patch("katana_app.reference_inspector.filedialog.askopenfilename", return_value=source), \
                    patch("katana_app.reference_inspector._choose_stl_units") as units:
                request = choose_reference_request(object(), Project.default())
                self.assertEqual(request, {"source": source, "units": "mm"} if source else None)
                units.assert_not_called()

    def test_unsupported_files_are_rejected_before_units_prompt(self):
        with patch("katana_app.reference_inspector.filedialog.askopenfilename", return_value="blade.x_t"), \
                patch("katana_app.reference_inspector._choose_stl_units") as units, \
                patch("katana_app.reference_inspector.messagebox.showerror") as error:
            self.assertIsNone(choose_reference_request(object(), Project.default()))
            units.assert_not_called()
            error.assert_called_once()

    def test_json_save_never_replaces_a_source_or_an_existing_report(self):
        report = mesh_report()
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "inspection.json"
            save_reference_report(report, target)
            self.assertEqual(json.loads(target.read_bytes()), report)
            original = target.read_bytes()
            with self.assertRaises(FileExistsError):
                save_reference_report({"changed": True}, target)
            self.assertEqual(target.read_bytes(), original)
            source = Path(folder) / "reference.stl"
            source.write_bytes(b"source bytes")
            with self.assertRaises(FileExistsError):
                save_reference_report(report, source)
            self.assertEqual(source.read_bytes(), b"source bytes")
            self.assertEqual({p.name for p in Path(folder).iterdir()}, {"inspection.json", "reference.stl"})


@unittest.skipUnless(os.environ.get("KATANA_UI_TESTS") == "1", "Set KATANA_UI_TESTS=1 for desktop tests")
class ReferenceInspectorDesktopTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)

    def test_unit_dialog_cannot_accept_without_an_explicit_choice(self):
        dialog = _STLUnitsDialog(self.root, "blade.stl")
        self.assertEqual(dialog.units.get(), "")
        self.assertIn("disabled", dialog.inspect_button.state())
        dialog._accept()
        self.assertTrue(dialog.winfo_exists())
        self.assertIsNone(dialog.result)
        dialog.units.set("in")
        dialog._selection_changed()
        self.assertNotIn("disabled", dialog.inspect_button.state())
        dialog._accept()
        self.assertEqual(dialog.result, "in")

    def test_unit_dialog_close_cancels_and_report_saves_its_read_only_snapshot(self):
        dialog = _STLUnitsDialog(self.root, "blade.stl")
        dialog.destroy()
        self.assertIsNone(dialog.result)
        report = mesh_report()
        original = copy.deepcopy(report)
        window = show_reference_report(self.root, report)
        self.assertEqual(str(window.text.cget("state")), "disabled")
        report["source_name"] = "later.stl"
        report["comparison"]["collective_deg"] = 42
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "inspection.json"
            self.assertTrue(window.save_report(target))
            self.assertEqual(json.loads(target.read_bytes()), original)
            self.assertFalse(window.save_report(target))
            self.assertIn("existing file was kept", window.status.get())
            with patch("katana_app.reference_inspector.filedialog.asksaveasfilename", return_value=""):
                self.assertFalse(window.save_report())
        window.destroy()


if __name__ == "__main__":
    unittest.main()
