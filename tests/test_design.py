from dataclasses import replace
import math
import os
from pathlib import Path
import tempfile
import unittest

from katana_app.model import Project, Station
from katana_app.planform import edge_positions, effective_stations, with_edges
from katana_app.geometry import sample_sections, export_step
from katana_app.session import Document
from test_geometry import _cad_available


class PlanformTests(unittest.TestCase):
    def test_edges_roundtrip_and_reject_crossing(self):
        station = Station(.5, 30, .12, sweep_mm=8)
        self.assertEqual(with_edges(station, *edge_positions(station)), station)
        changed = with_edges(station, -10, 35)
        self.assertEqual(changed.chord_mm, 45)
        self.assertEqual(changed.sweep_mm, 1.25)
        with self.assertRaises(ValueError):
            with_edges(station, 10, 9)

    def test_smooth_keeps_controls_and_stays_inside_each_interval(self):
        project = replace(Project(), planform_interpolation="smooth", curve_subdivisions=8)
        stations = effective_stations(project)
        self.assertEqual(stations[::8], project.stations)
        for i, (a, b) in enumerate(zip(project.stations, project.stations[1:])):
            for station in stations[i*8:(i+1)*8+1]:
                for key in ("chord_mm", "thickness_ratio", "sweep_mm", "twist_deg", "dihedral_mm"):
                    self.assertGreaterEqual(getattr(station, key)+1e-12, min(getattr(a, key), getattr(b, key)))
                    self.assertLessEqual(getattr(station, key)-1e-12, max(getattr(a, key), getattr(b, key)))

    def test_rake_caps_at_span_and_preserves_radial_order(self):
        for angle in (-40, 40):
            project = replace(Project(), planform_interpolation="smooth", tip_rake_deg=angle)
            sections = sample_sections(project)
            self.assertAlmostEqual(max(p[1] for p in sections[-1]), project.span_mm)
            for a, b in zip(sections, sections[1:]):
                self.assertTrue(all(q[1] > p[1] for p, q in zip(a, b)))
            self.assertGreater(max(p[1] for p in sections[-1])-min(p[1] for p in sections[-1]), 1)
        with self.assertRaises(ValueError):
            replace(Project(), stations=(Station(0, 20, .12), Station(.999, 20, .12), Station(1, 20, .12)), tip_rake_deg=30)

    def test_old_document_geometry_identity_is_preserved(self):
        record = Document().to_dict()
        original = Document.from_dict(record).project.geometry_hash()
        record["project"].pop("airfoil_sections")
        for key in ("twist_axis_fraction", "root_offset_mm", "precone_deg", "azimuth_deg"):
            record["project"].pop(key)
        record["project"].pop("reference_image", None)
        record["project"].pop("tip_shape", None)
        record["project"].pop("hardware", None)
        record["project"].pop("polar_data", None)
        record["schema_version"] = 3
        for key in ("planform_interpolation", "curve_subdivisions", "tip_rake_deg"):
            record["project"].pop(key)
        migrated = Document.from_dict(record)
        self.assertEqual(migrated.project.geometry_hash(), original)
        with self.assertRaises(ValueError):
            Project.from_dict(record["project"])

    @unittest.skipUnless(_cad_available(), "Native CAD required")
    def test_swept_raked_solid_survives_step_readback(self):
        project = Project()
        stations = tuple(replace(s, sweep_mm=18*max(0, s.radius_fraction-.65)/.35) for s in project.stations)
        project = replace(project, stations=stations, tip_rake_deg=30, planform_interpolation="smooth")
        with tempfile.TemporaryDirectory() as folder:
            report = export_step(project, Path(folder)/"raked.step")
            self.assertEqual(report["solid_count"], 1)
            self.assertGreater(report["volume_mm3"], 1000)


@unittest.skipUnless(os.environ.get("KATANA_UI_TESTS") == "1", "Native Tk required")
class PlanformDesktopTests(unittest.TestCase):
    def test_typed_station_position_and_sampling_are_one_draft(self):
        import tkinter as tk
        from katana_app.ui import KatanaWindow
        root = tk.Tk()
        root.withdraw()
        app = KatanaWindow(root, Document(replace(Project(), display_units="in")))
        self.addCleanup(root.destroy)
        self.addCleanup(app.close)
        original = app.document.project
        editor = app.open_planform_editor()
        self.assertEqual(editor.samples_entry.winfo_class(), "TEntry")
        self.assertTrue(editor.radius_entry.instate(["readonly"]))
        editor.table.selection_set("2")
        editor.select()
        self.assertTrue(editor.radius_entry.instate(["!readonly"]))

        def type_number(entry, text):
            entry.delete(0, "end")
            entry.insert(0, text)

        for bad in ("", "1", "2.5", "9"):
            type_number(editor.samples_entry, bad)
            self.assertFalse(editor.update_draft())
            self.assertEqual(editor.project, original)
        type_number(editor.samples_entry, "7")
        for bad in ("", "nan", "0.01", "0.95"):
            type_number(editor.radius_entry, bad)
            self.assertFalse(editor.update_draft())
            self.assertEqual(editor.project, original)
        type_number(editor.radius_entry, "0.23456789")
        self.assertTrue(editor.update_draft(), editor.error.get())
        self.assertEqual(editor.project.curve_subdivisions, 7)
        self.assertEqual(editor.project.stations[2], replace(original.stations[2], radius_fraction=.23456789))
        self.assertEqual(app.document.project, original)
        self.assertTrue(editor.apply())
        self.assertEqual(app.document.project.curve_subdivisions, 7)
        app.undo()
        self.assertEqual(app.document.project, original)

    def test_editor_uses_units_and_single_undo_then_rejects_bad_edges(self):
        import tkinter as tk
        from katana_app.ui import KatanaWindow
        root = tk.Tk()
        root.withdraw()
        app = KatanaWindow(root, Document(replace(Project(), display_units="in")))
        try:
            editor = app.open_planform_editor()
            editor.values["leading"].set("-0.2")
            editor.values["trailing"].set("0.7")
            editor.interpolation.set("smooth")
            editor.values["rake"].set("25")
            self.assertTrue(editor.apply())
            self.assertAlmostEqual(app.document.project.stations[0].chord_mm, .9*25.4)
            self.assertEqual(app.document.project.tip_rake_deg, 25)
            app.undo()
            self.assertEqual(app.document.project.tip_rake_deg, 0)
            editor = app.open_planform_editor()
            editor.values["leading"].set("10")
            editor.values["trailing"].set("1")
            self.assertFalse(editor.apply())
            self.assertTrue(editor.error.get())
            editor.destroy()
        finally:
            app.close()
            root.destroy()
