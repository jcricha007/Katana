"""Kinematic mapping, neutral references and independent CAD volume checks."""
import importlib.util
import os
from pathlib import Path
import time
from types import SimpleNamespace
import unittest

from katana_app.motion import sweep, study_options
from katana_app.motion_pose import transforms, point
from katana_app.session import Document

SAMPLES = Path(__file__).resolve().parents[1]/"samples"


def sample(name):
    return Document.open(SAMPLES/(name+".katana"))


@unittest.skipUnless(importlib.util.find_spec("cadquery"),"Install tooling")
class MotionSolids(unittest.TestCase):
    def test_feather_and_servo(self):
        import numpy as np
        from katana_app.geometry import place_blade_point
        from katana_app.linked_head import radial
        for name,commands,count in (("tail-rotor",[1],13),("eight-blade-tail-rotor",[1],37),
                                     ("two-blade-cyclic-head",[5,-5,3],48)):
            pr = sample(name).project
            data = sweep(pr,commands,4)
            origin = transforms(pr,data["rows"][0])
            self.assertEqual(len(origin),count)
            for pose in origin.values():
                np.testing.assert_allclose(pose,np.eye(4),atol=1.e-8)
            row = data["rows"][9]
            frames = transforms(pr,row)
            from dataclasses import replace
            spun = replace(pr,azimuth_deg=row["azimuth_deg"])
            test = (2.,5.,-.4)
            expected = place_blade_point(spun,test,0,row["pitch_deg"][0])
            actual = point(frames["blade-1"],place_blade_point(pr,test))
            np.testing.assert_allclose(actual,expected,atol=1.e-7)
            if len(commands)==3:
                p = pr.swashplate.plate
                for i,rod in enumerate(row["rods"][:3]):
                    start = radial(p.servo_phase_deg+120*i,p.servo_pcd_mm/2,
                                   -pr.swashplate.drop_mm-p.spacing_mm/2-p.lower_link_mm)
                    np.testing.assert_allclose(point(frames[f"servo-arm-{i+1}"],start),rod["start_mm"],atol=1.e-7)

    def test_touch_inside_and_separation(self):
        import numpy as np
        from katana_app.motion_solids import ContactStudy
        from katana_app.tooling import kernel
        box = kernel().Solid.makeBox
        study = ContactStudy({"a":box(4,4,4),"b":box(1,1,1)})
        poses = {"a":np.eye(4),"b":np.eye(4)}
        with self.assertRaisesRegex(ValueError,"Unmapped"):
            study.contacts({"a":poses["a"]})
        for x,volume in ((6,None),(1,1.),(3.5,.5),(4,0.),(6,None)):
            poses["b"][:3,3] = (x,1,1)
            hits = study.contacts(poses)
            if volume is None:
                self.assertEqual(hits,[])
            else:
                self.assertAlmostEqual(hits[0]["overlap_mm3"],volume,places=6)
        with self.assertRaises(ValueError):
            study_options(dict(commands=[float("nan")],steps=4,rod_limit_deg=None))

    def test_real_cyclic_interference(self):
        pr = sample("two-blade-cyclic-head").project
        before = pr.geometry_hash()
        report = sweep(pr,[5,-5,3],4,solids=True)
        self.assertEqual(pr.geometry_hash(),before)
        self.assertEqual(report["solids"]["tested_poses"],20)
        self.assertEqual(report["solids"]["unresolved_poses"],0)
        self.assertEqual(len(report["solids"]["body_ids"]),48)
        self.assertEqual(report["rows"][0]["new_contacts"],0)
        self.assertGreater(report["solids"]["interference_poses"],0)
        self.assertTrue(report["first_solid_contact"])
        pairs = {tuple(c["pair"]) for row in report["rows"] for c in row["contacts"] if c["increased"]}
        self.assertIn(("mast","rotating-plate-and-pitch-balls"),pairs)
        self.assertIn(("control-base-and-anti-rotation-guide","stationary-plate-and-control-balls"),pairs)
        self.assertNotIn("_wireframes",report)

    @unittest.skipUnless(os.environ.get("KATANA_UI_TESTS")=="1","Native desktop")
    def test_desktop_cancel_and_rerun(self):
        import tkinter as tk
        from tkinter import ttk
        from katana_app.study_view import motion_view
        from katana_app.viewport import ModelViewport
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        win = motion_view(SimpleNamespace(root=root,document=sample("tail-rotor")))
        win.withdraw()
        def widgets(w):
            yield w
            for kid in w.winfo_children():
                yield from widgets(kid)
        button = next(w for w in widgets(win) if isinstance(w,ttk.Button) and w["text"]=="Check moving solids")
        table = next(w for w in widgets(win) if isinstance(w,ttk.Treeview))
        combo = next(w for w in widgets(win) if isinstance(w,ttk.Combobox) and w["width"]==74)
        view = next(w for w in widgets(win) if isinstance(w,ModelViewport))
        button.invoke()
        self.assertIn("Cancel",button["text"])
        button.invoke()
        button.invoke()
        deadline = time.monotonic()+150
        while "Cancel" in button["text"] and time.monotonic()<deadline:
            root.update()
            time.sleep(.08)
        root.update()
        self.assertEqual(len(table.get_children()),60,
                         [w["text"] for w in widgets(win) if isinstance(w,ttk.Label)])
        self.assertIn("retention-pin",combo.get())
        self.assertGreater(len(view.vertices),20)
        self.assertIn("interference",table.item(table.selection()[0],"values"))
