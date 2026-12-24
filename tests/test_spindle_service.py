"""Service hardware, physical pitch stops and bounded path regressions."""
from dataclasses import replace
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest

from katana_app.continuous_motion import interval, trajectory
from katana_app.components import components
from katana_app.session import Document
from katana_app.motion import sweep,study_options

SAMPLES = Path(__file__).resolve().parents[1]/"samples"


def rotor():
    return Document.open(SAMPLES/"bushed"/"tail-rotor.katana").project


class ServiceTests(unittest.TestCase):
    def test_legacy_and_mechanical_limits(self):
        old = Document.open(SAMPLES/"travel"/"tail-rotor.katana").project
        self.assertNotIn("stop_deg",old.to_dict()["hardware"])
        p = rotor()
        self.assertEqual(len(components(p)),21)
        self.assertEqual(replace(p,hardware=old.hardware).geometry_hash(),old.geometry_hash())
        self.assertNotEqual(p.geometry_hash(),old.geometry_hash())
        with self.assertRaises(ValueError):
            replace(p.hardware,stop_deg=-1)
        with self.assertRaises(ValueError):
            replace(p.hardware,travel_fit=False)
        with self.assertRaises(ValueError):
            study_options(dict(steps=4,rod_limit_deg=None,commands=[1],pair=["a","a"]))
        with self.assertRaises(ValueError):
            sweep(p,[1],4,pair=["blade-1","blade-2"])

    def test_interior_collision_and_uncertain_interval(self):
        # Both end poses clear. A narrow obstacle lies inside the path.
        distance = lambda t: max(0.,abs(t-.375)-.012)
        self.assertEqual(interval(distance,1.,0.)["status"],"contact")
        self.assertEqual(interval(distance,1.,0.,depth=0)["status"],"unresolved")
        free = interval(lambda t:distance(t)+.05,1.,.02)
        self.assertEqual(free["status"],"clear")
        self.assertGreater(free["lower_bound_mm"],.02)
        self.assertLessEqual(free["lower_bound_mm"],.05)

    @unittest.skipUnless(importlib.util.find_spec("scipy"),"Tooling required")
    def test_paths_and_tolerance_envelopes(self):
        import numpy as np
        from katana_app.motion_pose import rigid,turn,point
        start = rigid()
        end = rigid(turn((0,0,1),90),(1,0,0),(1,0,2))
        path,speed = trajectory(start,end,np.array([[2,0,0],[1,0,0]]))
        np.testing.assert_allclose(point(path(.5),(2,0,0)),[1+2**-.5,2**-.5,1.])
        self.assertAlmostEqual(speed,np.hypot(np.pi/2,2))
        p = rotor()
        self.assertEqual(sweep(p,[1],4,surface_tolerance_mm=.04)["spindle_fit"]["status"],"HOLD")
        short = replace(p,hardware=replace(p.hardware,stop_deg=5))
        self.assertEqual(sweep(short,[1],4)["first_issue"]["status"],"stop")

    @unittest.skipUnless(importlib.util.find_spec("cadquery"),"Tooling required")
    def test_reopened_stop_faces_and_paths(self):
        import cadquery as cq
        from katana_app.motion_solids import assembly,Mesh
        from katana_app.motion_pose import rigid,turn
        from katana_app.continuous_motion import inspect
        from katana_app.linked_head import radial
        from OCP.gp import gp_Trsf
        p = rotor()
        pair = ["spindle-stop-1","journal-bushing-1"]
        bodies = assembly(p)
        self.assertEqual(set(bodies),{c["id"] for c in components(p)})
        meshes = {k:Mesh(bodies[k]) for k in pair}
        rows = sweep(p,[1],4)["rows"]
        result = inspect(p,rows,meshes,pair,.02)
        self.assertEqual(result["status"],"clear")
        self.assertEqual(len(result["intervals"]),36)
        self.assertEqual(inspect(p,rows,meshes,pair,.02,budget=0)["status"],"HOLD")
        json.dumps(result,allow_nan=False)
        axis = radial(p.azimuth_deg,1,0)
        a,b = [bodies[k] for k in pair]
        for sign in (-1,1):
            def moved(deg):
                move = gp_Trsf()
                move.SetValues(*rigid(turn(axis,sign*deg))[:3].ravel())
                return b.moved(cq.Location(move))
            self.assertGreater(a.distance(moved(19)),.01)
            self.assertLess(a.distance(moved(20)),.00001)
            self.assertGreater(a.intersect(moved(21)).Volume(),.00001)

    @unittest.skipUnless(os.environ.get("KATANA_UI_TESTS")=="1","Desktop")
    def test_edit_stop_reopen_undo(self):
        import tkinter as tk
        from katana_app.ui import KatanaWindow
        from katana_app.study_view import motion_view
        root=tk.Tk()
        root.withdraw()
        with tempfile.TemporaryDirectory() as tmp:
            app=KatanaWindow(root,Document(rotor()),preferences_path=Path(tmp)/"settings.json")
            try:
                var=app.hardware_editor.stop["stop_deg"]
                var.set("14")
                self.assertTrue(app.apply_inputs())
                path=Path(tmp)/"service.katana"
                app.document.save(path)
                self.assertEqual(Document.open(path).project.hardware.stop_deg,14)
                motion_view(app).destroy()
                app.document.undo()
                self.assertEqual(app.document.project.hardware.stop_deg,20)
            finally:
                app.close()
                root.destroy()
