from dataclasses import replace, asdict
import json
import math
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from katana_app.model import Project, OperatingPoint
from katana_app.hardware import RotorHardware
from katana_app.geometry import sample_sections, preview_geometry, export_step
from katana_app.pose import pitch_point, root_axis, cad_pose_hash
from katana_app.cfd import export_cfd_bundle, import_cfd_result, CFDError
from test_geometry import _cad_available


class CollectiveTests(unittest.TestCase):
    def test_rigid_rotation_preserves_radius_about_root_axis(self):
        project=Project()
        op=OperatingPoint(collective_deg=15)
        before,after=sample_sections(project),sample_sections(project,op)
        ax,az=root_axis(project)
        for a_ring,b_ring in zip(before,after):
            for a,b in zip(a_ring,b_ring):
                self.assertEqual(a[1],b[1])
                self.assertAlmostEqual((a[0]-ax)**2+(a[2]-az)**2,(b[0]-ax)**2+(b[2]-az)**2)
        self.assertNotEqual(cad_pose_hash(project),cad_pose_hash(project,op))
        self.assertEqual(cad_pose_hash(project,op),cad_pose_hash(project,replace(op,rpm=9000)))

    @unittest.skipUnless(_cad_available(), "Native CAD required")
    def test_pitched_blade_step_preserves_volume_and_hardware_survives_pose(self):
        with tempfile.TemporaryDirectory() as folder:
            a=export_step(Project(),Path(folder)/"zero.step")
            b=export_step(Project(),Path(folder)/"pitch.step",operating_point=OperatingPoint(collective_deg=12))
            self.assertAlmostEqual(a["volume_mm3"],b["volume_mm3"],places=5)
            self.assertNotEqual(a["bounds_mm"],b["bounds_mm"])
            self.assertEqual(b["collective_deg"],12)
            project=replace(Project(),blade_count=2,root_offset_mm=25,hardware=RotorHardware())
            c=export_step(project,Path(folder)/"hardware.step",operating_point=OperatingPoint(collective_deg=8))
            self.assertEqual(c["solid_count"],5)

    @unittest.skipUnless(_cad_available(), "Native CAD required")
    def test_pitched_propeller_cfd_handoff_matches_pose_and_rejects_other_collective(self):
        project=Project.default("fpv-tri-blade")
        op=OperatingPoint(collective_deg=7)
        with tempfile.TemporaryDirectory() as folder:
            target=Path(folder)/"cfd"
            manifest=export_cfd_bundle(project,op,target)
            self.assertEqual(manifest["cad_validation"]["cad_pose_hash"],cad_pose_hash(project,op))
            record=json.loads((target/"cfd-result-template.json").read_text())
            record.update(converged=True,solver_name="Synthetic matching fixture",solver_version="test",thrust_n=10,torque_nm=1)
            path=target/"result.json";path.write_text(json.dumps(record))
            self.assertEqual(import_cfd_result(path,project,op)["operating_point"]["collective_deg"],7)
            with self.assertRaises(CFDError): import_cfd_result(path,project,OperatingPoint())

    @unittest.skipUnless(os.environ.get("KATANA_UI_TESTS")=="1", "Native Tk required")
    def test_collective_updates_preview_and_stale_solid_preview_is_ignored(self):
        import tkinter as tk
        from katana_app.ui import KatanaWindow
        root=tk.Tk();root.withdraw();app=KatanaWindow(root)
        try:
            old=preview_geometry(app.document.project,app.document.operating_point)
            app._job_sources["old"]=old.stats["cad_pose_hash"]
            app.operating_vars["collective_deg"].set("10")
            self.assertTrue(app.apply_inputs())
            accepted=app.viewport.vertices
            self.assertNotEqual(accepted,old.vertices)
            app.after_cancel(app._poll_timer)
            app._poll_timer=None
            with patch.object(app.jobs,"poll",return_value=[{"status":"completed","kind":"preview","id":"old","result":asdict(old)}]):
                app._poll_jobs()
            self.assertEqual(app.viewport.vertices,accepted)
            self.assertIn("earlier design",app.status.get())
        finally:
            app.close();root.destroy()
