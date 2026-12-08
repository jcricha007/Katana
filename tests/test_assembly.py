from dataclasses import replace
import json
import math
import os
from pathlib import Path
import tempfile
import unittest

from katana_app.model import Project, OperatingPoint, Station
from katana_app.geometry import export_step, sample_sections, preview_geometry, place_blade_point
from katana_app.session import Document
from katana_app.analysis import solve_hover, AnalysisError
from katana_app.cfd import export_cfd_bundle, import_cfd_result
from test_geometry import _cad_available


class AssemblyTests(unittest.TestCase):
    def test_twist_axis_keeps_selected_chord_point_fixed(self):
        project = replace(Project(), twist_axis_fraction=.5,
                          stations=(Station(0, 20, .12, 30), Station(1, 20, .12, 30)))
        ring = sample_sections(project)[0]
        # Midpoint of symmetric upper/lower surfaces at half chord.
        center = tuple((a+b)/2 for a,b in zip(ring[20],ring[60]))
        self.assertAlmostEqual(center[0], 5)
        self.assertAlmostEqual(center[2], 0)

    def test_precone_offset_azimuth_and_replication(self):
        project = replace(Project(), blade_count=3, root_offset_mm=25, precone_deg=10, azimuth_deg=90)
        tip = place_blade_point(project, (0, 325, 0))
        self.assertAlmostEqual(tip[0], -(25+325*math.cos(math.radians(10))))
        self.assertAlmostEqual(tip[1], 0)
        self.assertAlmostEqual(tip[2], 325*math.sin(math.radians(10)))
        mesh = preview_geometry(project)
        vertices = len(sample_sections(project))*81
        self.assertEqual(len(mesh.vertices), 3*(vertices+96))
        self.assertEqual(mesh.stats["blade_count"], 3)
        self.assertEqual(Document.from_dict(Document(project).to_dict()).project, project)
        with self.assertRaisesRegex(AnalysisError, "CAD-only"):
            solve_hover(project, OperatingPoint())

    def test_old_pose_defaults_preserve_hash(self):
        record = Document().to_dict()
        expected = Document.from_dict(record).project.geometry_hash()
        record["project"].pop("reference_image", None)
        record["project"].pop("tip_shape", None)
        record["project"].pop("hardware", None)
        record["project"].pop("polar_data", None)
        record["schema_version"] = 5
        for key in ("twist_axis_fraction", "root_offset_mm", "precone_deg", "azimuth_deg"):
            record["project"].pop(key)
        self.assertEqual(Document.from_dict(record).project.geometry_hash(), expected)
        with self.assertRaises(ValueError):
            replace(Project(), blade_count=3)
        with self.assertRaises(ValueError):
            replace(Project.default("fpv-tri-blade"), precone_deg=5)

    @unittest.skipUnless(_cad_available(), "Native CAD required")
    def test_assembly_step_has_distinct_closed_bodies_and_conserved_volume(self):
        with tempfile.TemporaryDirectory() as folder:
            base = export_step(Project(), Path(folder)/"blade.step")
            project = replace(Project(), blade_count=3, root_offset_mm=30, precone_deg=7, azimuth_deg=23)
            rotor = export_step(project, Path(folder)/"rotor.step")
            self.assertEqual(rotor["solid_count"], 3)
            self.assertEqual(len(rotor["bodies"]), 3)
            self.assertAlmostEqual(rotor["volume_mm3"]/base["volume_mm3"], 3, places=6)
            for body in rotor["bodies"]:
                self.assertAlmostEqual(body["volume_mm3"]/base["volume_mm3"], 1, places=6)

    @unittest.skipUnless(_cad_available(), "Native CAD required")
    def test_intersecting_blades_do_not_publish_step(self):
        project = Project()
        stations = (replace(project.stations[0], chord_mm=120, thickness_ratio=.08),)+project.stations[1:]
        project = replace(project, stations=stations, blade_count=4, root_offset_mm=8)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"collision.step"
            with self.assertRaisesRegex(ValueError, "intersect"):
                export_step(project, path)
            self.assertFalse(path.exists())

    @unittest.skipUnless(_cad_available(), "Native CAD required")
    def test_multibody_cfd_handoff_and_synthetic_result_identity(self):
        project = replace(Project(), blade_count=2, root_offset_mm=25, precone_deg=4)
        operating = OperatingPoint()
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder)/"handoff"
            manifest = export_cfd_bundle(project, operating, target)
            self.assertEqual(manifest["cad_validation"]["solid_count"], 2)
            record = json.loads((target/"cfd-result-template.json").read_text())
            record.update(converged=True, solver_name="Synthetic contract test, no CFD solve", solver_version="test",
                          thrust_n=10, torque_nm=1)
            path = target/"synthetic.json"
            path.write_text(json.dumps(record))
            imported = import_cfd_result(path, project, operating)
            self.assertEqual(imported["geometry_hash"], project.geometry_hash())


@unittest.skipUnless(os.environ.get("KATANA_UI_TESTS") == "1", "Native Tk required")
class AssemblyDesktopTests(unittest.TestCase):
    def test_numeric_assembly_controls_in_inches_and_undo(self):
        import tkinter as tk
        from katana_app.ui import KatanaWindow
        root = tk.Tk()
        root.withdraw()
        app = KatanaWindow(root, Document(replace(Project(), display_units="in")))
        try:
            app.vars["blade_count"].set("2")
            app.vars["root_offset_mm"].set("1")
            app.vars["precone_deg"].set("5")
            app.vars["azimuth_deg"].set("30")
            app.vars["twist_axis_fraction"].set("0.4")
            self.assertTrue(app.apply_inputs())
            self.assertEqual(app.document.project.root_offset_mm, 25.4)
            self.assertEqual(app.document.project.precone_deg, 5)
            app.undo()
            self.assertEqual(app.document.project.blade_count, 1)
        finally:
            app.close()
            root.destroy()
