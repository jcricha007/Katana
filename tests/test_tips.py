from dataclasses import replace
from pathlib import Path
import tempfile
import unittest
from katana_app.model import Project
from katana_app.tips import TipShape, import_tip
from katana_app.planform import effective_stations
from katana_app.geometry import export_step
from katana_app.session import Document
from test_geometry import _cad_available


class TipTests(unittest.TestCase):
    def test_rounded_tip_preserves_span_and_reduces_closing_chord(self):
        project = replace(Project(), tip_shape=TipShape(length_mm=12))
        stations = effective_stations(project)
        self.assertEqual(stations[-1].radius_fraction,1)
        self.assertAlmostEqual(stations[-1].chord_mm,project.stations[-1].chord_mm*.02)
        self.assertTrue(all(b.radius_fraction>a.radius_fraction for a,b in zip(stations,stations[1:])))
        center = project.stations[-1].sweep_mm+.25*project.stations[-1].chord_mm
        for station in stations[-13:]:
            self.assertAlmostEqual(station.sweep_mm+.25*station.chord_mm,center)
        self.assertEqual(Document.from_dict(Document(project).to_dict()).project,project)

    def test_custom_rows_and_invalid_controls(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"tip.csv"
            path.write_text("fraction,chord_scale,sweep_mm\n0,1,0\n0.5,0.7,2\n1,0.2,3\n")
            tip=TipShape(mode="custom",custom_points=import_tip(path))
            project=replace(Project(),tip_shape=tip)
            self.assertAlmostEqual(effective_stations(project)[-1].chord_mm,1.28)
            with self.assertRaises(ValueError): replace(project,tip_rake_deg=5)
            with self.assertRaises(ValueError): replace(project,tip_shape=replace(tip,length_mm=100))
            with self.assertRaises(ValueError): TipShape(mode="custom",custom_points=((0,1,0),(.5,0,0),(1,.2,0)))

    @unittest.skipUnless(_cad_available(), "Native CAD required")
    def test_rounded_and_custom_step_readback(self):
        with tempfile.TemporaryDirectory() as folder:
            for i,tip in enumerate((TipShape(),TipShape(mode="custom",custom_points=((0,1,0),(.4,.8,1),(1,.2,3))))):
                report=export_step(replace(Project(),tip_shape=tip),Path(folder)/f"tip{i}.step")
                self.assertEqual(report["solid_count"],1)
                self.assertGreater(report["volume_mm3"],1000)
