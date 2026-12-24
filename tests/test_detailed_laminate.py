"""Verify reopened layers, drops, closeouts and retained thickness separately."""
from dataclasses import replace
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

from katana_app.availability import reason
from katana_app.layup import Ply
from katana_app.session import Document
from katana_app.tooling import export_tooling, ToolOptions

SAMPLES = Path(__file__).resolve().parents[1]/"samples"


@unittest.skipUnless(importlib.util.find_spec("cadquery"), "Install tooling")
class DetailedLaminate(unittest.TestCase):
    def setUp(self):
        blade = Document.open(SAMPLES/"two-blade-cyclic-head.katana").project.local_blade()
        self.blade = replace(blade, loft_mode="C2", shoulder_radius_mm=1, shoulder_style="quintic",
                             root_fillet_mm=.15, fill_material="Example core", fill_density_kg_m3=75,
                             layers=(Ply("Skin",1500,.08,45), Ply("Cap",1500,.04,0,start=.25,end=.7),
                                     Ply("Film",1150,.05,kind="adhesive")))

    def check(self,blade,operation):
        self.assertFalse(reason(blade,operation))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/operation
            export_tooling(blade,path,operation=operation)
            report = json.loads((path/"manifest.json").read_bytes())
            self.assertTrue((path/"layer-limits.csv").exists())
            self.assertTrue((path/"material-balance.csv").exists())
        study = report["laminate"]
        self.assertEqual(study["sections"]["unresolved"],0)
        for metric in ("gap","overlap","excess"):
            self.assertLess(study["sections"][f"max_{metric}_mm"],.001)
        for metric in ("missing","overlap","excess"):
            self.assertLessEqual(study["intersections"][f"{metric}_mm3"],1.e-5)
        self.assertLess(study["volume_error"],1.e-5)
        self.assertGreater(study["compressed_samples"],0)
        self.assertTrue(report["status"].startswith("HOLD"))
        return report

    def test_partial_bonded_c2(self):
        result = self.check(self.blade,"layer-bonded")
        self.assertGreater(result["laminate"]["adhesive_mass_g"],0)
        self.assertGreater(result["laminate"]["sections"]["measured"],141)
        self.assertEqual(len(result["solids"]),10)
        for side in ("upper","lower"):
            box = result["solids"][f"ply-02-{side}.step"]["bounds_mm"]
            self.assertAlmostEqual(box[1],.25*self.blade.span_mm,delta=.01)
            self.assertAlmostEqual(box[4],.70*self.blade.span_mm,delta=.01)
        for end in ("leading","trailing"):
            self.assertGreater(result["solids"][f"closeout-{end}.step"]["volume_mm3"],0.)

    def test_asymmetric_normal_c1(self):
        blade = replace(self.blade,loft_mode="C1",layers=(self.blade.layers[0],
                          replace(self.blade.layers[1],side="lower")))
        result = self.check(blade,"layer-normal")
        self.assertIn("ply-02-lower.step", result["solids"])
        self.assertNotIn("ply-02-upper.step", result["solids"])
        self.assertGreater(result["laminate"]["normal_samples"],0)

    def test_dense_raked_panel_reaches_the_true_tip(self):
        from katana_app.geometry import export_step
        from katana_app.skin_partitions import panels
        from katana_app.tooling import read_single_step
        sample = Document.open(SAMPLES/"layered-swept.katana").project
        blade = replace(sample,loft_mode="C2",shoulder_radius_mm=1,shoulder_style="quintic",
                        root_fillet_mm=.15)
        self.assertLess(blade.tip_rake_deg,0)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"rake.step"
            export_step(blade,path)
            strips = list(panels(read_single_step(path),blade.span_mm,[.7]))
        top,bottom,rs = strips[-1]
        self.assertAlmostEqual(rs[-1],1.)
        self.assertTrue(any(abs(x-.7)<1.e-8 for x in rs))
        self.assertEqual(top.NbVPoles(),bottom.NbVPoles())

    def test_bad_taper(self):
        from katana_app.skin_partitions import partition
        with self.assertRaisesRegex(ValueError,"Shorten"):
            partition(None,self.blade,ToolOptions(drop_length_mm=80),{},False,{},[])
        self.assertTrue(reason(replace(self.blade,loft_mode="ruled"),"layer-bonded"))
