"""Regression checks against the retained fixed-fork and unrelieved designs."""
from dataclasses import replace
import importlib.util
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from katana_app.components import components
from katana_app.motion import sweep
from katana_app.motion_pose import transforms,guide_capture,rigid
from katana_app.session import Document

SAMPLES = Path(__file__).resolve().parents[1]/"samples"
CASES = (("tail-rotor",[1],15),("eight-blade-tail-rotor",[1],45),("two-blade-cyclic-head",[5,-5,3],48))


def travel(name):
    return Document.open(SAMPLES/"travel"/(name+".katana")).project


class TravelHardware(unittest.TestCase):
    def test_detach_clears_mount_specific_option(self):
        from types import SimpleNamespace
        from katana_app.swashplate_editor import SwashplateEditor
        for name,_,_ in CASES:
            source=travel(name)
            editor=SimpleNamespace(original=source,discard=lambda *_:True,commit=lambda p:p)
            detached=SwashplateEditor.detach(editor)
            self.assertIsNone(detached.swashplate)
            self.assertFalse(detached.hardware.travel_fit)
            self.assertTrue(source.hardware.travel_fit)

    def test_explicit_design_and_legacy_identity(self):
        for name,_,count in CASES:
            old = Document.open(SAMPLES/(name+".katana")).project
            new = travel(name)
            self.assertNotIn("travel_fit",old.to_dict()["hardware"])
            self.assertTrue(new.to_dict()["hardware"]["travel_fit"])
            self.assertNotEqual(old.geometry_hash(),new.geometry_hash())
            self.assertEqual(old.geometry_hash(),replace(new,hardware=old.hardware).geometry_hash())
            self.assertEqual(len(components(new)),count)
            self.assertEqual(len(set(c["id"] for c in components(new))),count)
            with self.assertRaises(ValueError):
                replace(old.hardware,travel_fit="false")

    @unittest.skipUnless(importlib.util.find_spec("cadquery"),"Install tooling")
    def test_travel_and_mounts(self):
        import numpy as np
        for name,cmds,count in CASES:
            with self.subTest(sample=name):
                pr=travel(name)
                report=sweep(pr,cmds,12,solids=True)
                meta=report["solids"]
                self.assertEqual(len(meta["body_ids"]),count)
                self.assertEqual(meta["tested_poses"],60)
                for key in ("interference_poses","new_contact_poses","guide_limit_poses",
                            "unresolved_poses","unreachable_poses"):
                    self.assertEqual(meta[key],0,key)
                self.assertIsNone(report["first_issue"])
                if len(cmds)==3:
                    self.assertGreater(meta["minimum_guide_margin_mm"],.5)
                poses=transforms(pr,report["rows"][28])
                for i in range(1,pr.blade_count+1):
                    for part in ("blade-grip","retention-pin"):
                        np.testing.assert_allclose(poses[f"{part}-{i}"],poses[f"blade-{i}"])

    @unittest.skipUnless(importlib.util.find_spec("cadquery"),"Install tooling")
    def test_limits_still_flag(self):
        pr=travel("two-blade-cyclic-head")
        poses={"stationary-plate-and-control-balls":rigid(None,(0,0,0),(0,0,5.1))}
        self.assertLess(guide_capture(pr,poses),0.)
        report=sweep(travel("eight-blade-tail-rotor"),[2.5],4,solids=True)
        self.assertGreater(report["solids"]["interference_poses"],0)
        self.assertGreater(report["solids"]["unreachable_poses"],0)

    @unittest.skipUnless(os.environ.get("KATANA_UI_TESTS")=="1","Native desktop")
    def test_edit_undo_reopen(self):
        import tkinter as tk
        from katana_app.ui import KatanaWindow
        root=tk.Tk()
        root.withdraw()
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,KATANA_STATE_DIR=tmp):
            app=KatanaWindow(root,Document.open(SAMPLES/"tail-rotor.katana"),preferences_path=Path(tmp)/"prefs.json")
            try:
                previous=app.document.project.geometry_hash()
                app.hardware_editor.travel.invoke()
                self.assertTrue(app.apply_inputs())
                self.assertTrue(app.document.project.hardware.travel_fit)
                path=Path(tmp)/"edited.katana"
                app.document.save(path,overwrite=False)
                self.assertEqual(Document.open(path).project,app.document.project)
                app.document.undo()
                self.assertEqual(app.document.project.geometry_hash(),previous)
            finally:
                app.close()
                root.destroy()
