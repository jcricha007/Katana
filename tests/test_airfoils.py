from dataclasses import replace
import os
from pathlib import Path
import tempfile
import unittest

from katana_app.airfoils import parametric_airfoil, blended_profiles, sampled_surfaces
from katana_app.model import Airfoil, AirfoilSection, Project, Station
from katana_app.planform import effective_stations
from katana_app.geometry import export_step, sample_sections
from katana_app.session import Document
from test_geometry import _cad_available


def blended_project():
    return replace(Project(), airfoil_sections=(AirfoilSection(0, parametric_airfoil(0)),
                    AirfoilSection(.5, parametric_airfoil(.04)), AirfoilSection(1, Airfoil.symmetric())))


class SpanwiseAirfoilTests(unittest.TestCase):
    def test_keyframes_insert_sections_and_all_rings_have_matching_topology(self):
        project = blended_project()
        stations = effective_stations(project)
        self.assertIn(.5, [s.radius_fraction for s in stations])
        self.assertEqual({len(ring) for ring in sample_sections(project)}, {81})
        self.assertEqual(Document.from_dict(Document(project).to_dict()).project, project)

    def test_camber_is_independent_of_station_thickness(self):
        project = replace(blended_project(), airfoil_sections=blended_project().airfoil_sections[:2])
        stations = (Station(.25, 30, .12), Station(.25, 30, .24))
        a, b = blended_profiles(project, stations)
        # Index 20 is x/c=.5. Matching lower index is 80-20.
        ai, bi = (a[20][1]+a[60][1])/2, (b[20][1]+b[60][1])/2
        self.assertAlmostEqual(ai, bi)
        self.assertGreater(ai, .015)
        self.assertAlmostEqual(b[20][1]-b[60][1], 2*(a[20][1]-a[60][1]))
        self.assertAlmostEqual(max(a[i][1]-a[80-i][1] for i in range(40)), .12)

    def test_winding_and_start_point_do_not_change_blended_profile(self):
        airfoil = parametric_airfoil(.025)
        x, expected = sampled_surfaces(airfoil)
        for points in (tuple(reversed(airfoil.coordinates)), airfoil.coordinates[17:]+airfoil.coordinates[:17]):
            self.assertEqual(sampled_surfaces(Airfoil("reordered", points)), (x, expected))

    def test_bad_keyframes_rejected_and_empty_set_preserves_older_hash(self):
        frame = AirfoilSection(.5, parametric_airfoil())
        with self.assertRaises(ValueError):
            replace(Project(), airfoil_sections=(frame, frame))
        with self.assertRaises(ValueError):
            parametric_airfoil(camber_position=0)
        record = Document().to_dict()
        expected = Document.from_dict(record).project.geometry_hash()
        for key in ("twist_axis_fraction", "root_offset_mm", "precone_deg", "azimuth_deg"):
            record["project"].pop(key)
        record["project"].pop("reference_image", None)
        record["project"].pop("tip_shape", None)
        record["project"].pop("hardware", None)
        record["project"].pop("polar_data", None)
        record["schema_version"] = 4
        record["project"].pop("airfoil_sections")
        self.assertEqual(Document.from_dict(record).project.geometry_hash(), expected)
        renamed = replace(blended_project(), airfoil_sections=(replace(frame, airfoil=replace(frame.airfoil, name="renamed")),))
        original = replace(renamed, airfoil_sections=(frame,))
        self.assertEqual(renamed.geometry_hash(), original.geometry_hash())

    @unittest.skipUnless(_cad_available(), "Native CAD required")
    def test_blended_swept_tip_exports_as_closed_solid(self):
        project = replace(blended_project(), planform_interpolation="smooth", tip_rake_deg=-20)
        with tempfile.TemporaryDirectory() as folder:
            report = export_step(project, Path(folder)/"sections.step")
            self.assertEqual(report["solid_count"], 1)
            self.assertGreater(report["volume_mm3"], 1000)


@unittest.skipUnless(os.environ.get("KATANA_UI_TESTS") == "1", "Native Tk required")
class AirfoilDesktopTests(unittest.TestCase):
    def test_assign_profile_save_reopen_and_undo(self):
        import tkinter as tk
        from katana_app.ui import KatanaWindow
        root = tk.Tk()
        root.withdraw()
        app = KatanaWindow(root)
        try:
            editor = app.open_airfoil_editor()
            editor.values["radius"].set("0.5")
            editor.values["camber"].set("0.035")
            self.assertTrue(editor.assign_parametric())
            self.assertTrue(editor.apply())
            self.assertEqual(len(app.document.project.airfoil_sections), 1)
            with tempfile.TemporaryDirectory() as folder:
                path = Path(folder)/"profiles.katana"
                app.document.save(path)
                self.assertEqual(Document.open(path).project, app.document.project)
            app.undo()
            self.assertEqual(app.document.project.airfoil_sections, ())
        finally:
            app.close()
            root.destroy()
