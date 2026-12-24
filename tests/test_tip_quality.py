"""Septic planform derivatives and independent closing-surface readback."""
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
import tempfile
import unittest

from katana_app.geometry import export_step
from katana_app.model import OperatingPoint, Project
from katana_app.session import Document
from katana_app.shoulder import septic_points
from katana_app.tip_quality import compare
from katana_app.tips import TipShape
from test_geometry import _cad_available

SAMPLES = Path(__file__).resolve().parents[1]/"samples"


class TipReadback(unittest.TestCase):
    def test_endpoint_differences(self):
        for side in (-1,1):
            for slope in (0.,-.75):
                points = septic_points(4.,side,slope,.18)
                self.assertEqual(len(points),8)
                for end in (points[:4],points[4:]):
                    for column in zip(*end):
                        a,b,c,d = column
                        self.assertAlmostEqual(a-2*b+c,0)
                        self.assertAlmostEqual(b-2*c+d,0)

    def test_missing_or_changed_point_is_held(self):
        m = dict(normal=[0,0,1],point_mm=[0,0,0],principal_abs_per_mm=[0,.07],profile_error_mm=0)
        data = dict(samples=[dict(row=0,side="upper",index=1,measurement=m)])
        for kind,value,reason in (("normal",[0,1,0],"normal_change_deg"),
                                  ("principal_abs_per_mm",[0,.09],"curvature_change_per_mm"),
                                  ("point_mm",[.01,0,0],"move_mm")):
            other = deepcopy(data)
            other["samples"][0]["measurement"][kind] = value
            self.assertIn(reason,compare(data,other)["flags"])
        self.assertEqual(compare(data,dict(samples=[]))["status"],"HOLD")

    @unittest.skipUnless(_cad_available(), "Native CAD required")
    def test_steep_and_short_custom_and_rounded(self):
        p = Document.open(SAMPLES/"surfaces"/"septic-custom.katana").project
        tail = Document.open(SAMPLES/"tail-rotor.katana").project.local_blade()
        short = replace(tail,loft_mode="C2",shoulder_style="septic",shoulder_radius_mm=.3,
                        root_fillet_mm=.15,tip_shape=replace(p.tip_shape,length_mm=2.),tip_rake_deg=0.)
        variants = (replace(p,shoulder_radius_mm=.18),replace(p,shoulder_radius_mm=1.),
                    short,replace(Project.default(),tip_shape=p.tip_shape),replace(p,tip_shape=TipShape()))
        with tempfile.TemporaryDirectory() as folder:
            for i,blade in enumerate(variants):
                with self.subTest(i=i):
                    report = export_step(blade,Path(folder)/f"cap{i}.step",
                                         operating_point=OperatingPoint(collective_deg=5.))
                    self.assertEqual(report["solid_count"],1)
                    result = report["tip_comparison"]
                    self.assertFalse(result["flags"])
                    self.assertEqual(result["matched"],10*len(blade.tip_shape.rows()))
                    self.assertGreater(result["worst"]["peak_per_mm"]["peak_per_mm"],0.)
