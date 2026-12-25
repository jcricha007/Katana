"""The fabric map and lighter closeout retain the original design and reference mass."""
from dataclasses import replace
from pathlib import Path
import csv
import json
import os
import importlib.util
import tempfile
import unittest

from katana_app.drape import stagger, deformation
from katana_app.design_exports import export_design_bundle
from katana_app.session import Document


def sample(name="tapered"):
    file=Path(__file__).resolve().parents[1]/"samples"/"layup"/f"edge-fill-{name}.katana"
    return Document.open(file).project


class Stagger(unittest.TestCase):
    @unittest.skipUnless(os.environ.get("KATANA_UI_TESTS")=="1","Windows desktop")
    def test_stagger_draft_apply_and_undo(self):
        import tkinter as tk
        from katana_app.ui import KatanaWindow
        from katana_app.layup_editor import LayupEditor
        base = sample()
        skin,cap,film = base.layers
        p = replace(base,layers=(skin,cap,cap,film))
        root = tk.Tk()
        root.withdraw()
        with tempfile.TemporaryDirectory() as folder:
            app = KatanaWindow(root,Document(p),preferences_path=Path(folder)/"prefs.json")
            try:
                editor = LayupEditor(app)
                editor.spacing.set("80")
                editor.stagger()
                self.assertTrue(editor.error.get())
                self.assertEqual(editor.project,p)
                editor.spacing.set("7")
                editor.stagger()
                self.assertEqual(editor.error.get(),"")
                self.assertEqual(app.document.project,p)
                editor.apply()
                self.assertEqual(app.document.project,stagger(p,7))
                app.document.undo()
                self.assertEqual(app.document.project,p)
            finally:
                app.close()
                root.destroy()

    def test_terminations(self):
        base = sample()
        skin,cap,film = base.layers
        p = replace(base,layers=(skin,cap,replace(cap,side="upper"),replace(cap,side="lower"),film))
        adjusted = stagger(p,7)
        self.assertEqual(adjusted.layers[0],skin)
        self.assertEqual(adjusted.layers[-1],film)
        self.assertEqual(adjusted.layers[1],cap)
        for extra in adjusted.layers[2:4]:
            self.assertAlmostEqual((extra.start-cap.start)*p.span_mm,7)
            self.assertAlmostEqual((cap.end-extra.end)*p.span_mm,7)
        self.assertEqual(adjusted,stagger(adjusted,7))
        self.assertEqual(p.layers[2].start,cap.start)
        with self.assertRaises(ValueError):
            stagger(p,80)

    @unittest.skipUnless(importlib.util.find_spec("numpy"),"Tooling")
    def test_flat_blank_and_simple_shear(self):
        import numpy as np
        u,v = np.array([0,1,0]),np.array([1,0,0])
        for angle in (0,-45,90):
            a,b,g,f = deformation(u,v,angle)
            np.testing.assert_allclose([a,b,g],[1,1,0],atol=1.e-10)
            self.assertAlmostEqual(np.linalg.norm(f),1.)
        self.assertAlmostEqual(deformation(u+v,v,0)[2],45)
        with self.assertRaisesRegex(ValueError,"Degenerate"):
            deformation(v,v,0)


@unittest.skipUnless(importlib.util.find_spec("cadquery"),"Tooling")
class InsertTests(unittest.TestCase):
    def run_study(self,key,baseline):
        p = sample(key)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"insert"
            result = export_design_bundle("layer-insert",p,path)
            self.assertTrue(result["status"].startswith("Study only"),result)
            r = json.loads((path/"manifest.json").read_bytes())
            s = r["laminate"]
            v = s["insert"]
            self.assertAlmostEqual(v["baseline_mass_g"],baseline,delta=.003)
            self.assertGreater(v["mass_saved_g"],.1)
            self.assertGreater(v["cover_mm"],.05)
            self.assertEqual(v["matched_sections"],27)
            self.assertAlmostEqual(s["measured_mass_g"]+v["mass_saved_g"],baseline,delta=.003)
            self.assertEqual(r["solids"]["trailing-insert.step"]["density_kg_m3"],p.fill_density_kg_m3)
            for name in ("fiber-map.csv","insert-sections.csv","trailing-insert.step","ply-ends.csv"):
                self.assertIn(name,r["files"])
            with (path/"fiber-map.csv").open() as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual(len(rows),s["drape"]["cells"])
            self.assertGreater(len(rows),100)
            self.assertEqual({row["side"] for row in rows},{"upper","lower"})
            self.assertFalse(any(int(row["ply"])==len(p.layers) for row in rows))
            self.assertEqual(s["edge_fill"]["depth_screen"]["thin"],0)
            self.assertEqual(s["sections"]["unresolved"],0)
            if key=="tapered":
                for k in ("overlap_mm3","excess_mm3","missing_mm3"):
                    self.assertLessEqual(s["intersections"][k],1.e-5)
        return s

    def test_swept(self):
        self.run_study("swept",13.393)

    def test_c2(self):
        s = self.run_study("tapered",6.807)
        self.assertEqual(len(s["drape"]["ends"]),4)
