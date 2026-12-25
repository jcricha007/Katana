"""Full-depth loop bend checks on independently constructed test solids."""
import importlib.util
import unittest

from katana_app.bend_clearance import measure
from katana_app.tooling import kernel


@unittest.skipUnless(importlib.util.find_spec("cadquery"),"Install tooling")
class BendClearance(unittest.TestCase):
    def setUp(self):
        self.cq = kernel()
        box = self.cq.Solid.makeBox
        # A 5 mm wide window and a closure at Y=8. The right side projects
        # another 1.75 mm into the window above the mid-plane.
        self.frame = box(1,7,4,(-3,2,-2)).fuse(box(1,7,4,(3,2,-2)),
                                               box(7,1,4,(-3,8,-2)),
                                               box(2,4.6,.25,(1.25,3.5,1.)))
        self.assertTrue(self.frame.isValid())

    def check(self,extra=None):
        shape = self.frame if extra is None else self.cq.Compound.makeCompound([self.frame,extra])
        rotated = shape.rotate((0,0,0),(0,0,1),37.)
        return measure(rotated,37.,1.,4.,8.,2.,40.)

    def test_offset_wall_and_rotated_axes(self):
        result = self.check()
        self.assertAlmostEqual(result["closure_radius_mm"],8.,places=5)
        self.assertAlmostEqual(result["verified_to_mm"],7.96,places=5)
        self.assertEqual(len(result["sections"]),7)
        for row in result["sections"]:
            self.assertAlmostEqual(row["opening_mm"],3.25,places=5)
            self.assertAlmostEqual(row["centered_mm"],2.5,places=5)
        self.assertAlmostEqual(result["verified_passage_mm"],2.,places=5)
        for a,b in zip(result["strips"],result["strips"][1:]):
            self.assertEqual(a["end_mm"],b["start_mm"])

    def test_obstruction_between_samples_and_above_midplane(self):
        hidden = self.cq.Solid.makeBox(.2,.1,.2,(.4,4.5,.5))
        with self.assertRaisesRegex(ValueError,"obstructed between sections"):
            self.check(hidden)

    def test_centerline_obstruction_below_midplane(self):
        hidden = self.cq.Solid.makeBox(.4,.1,.1,(-.2,5.3,-1.))
        with self.assertRaisesRegex(ValueError,"centerline"):
            self.check(hidden)

    def test_rejects_inconsistent_closure(self):
        with self.assertRaisesRegex(ValueError,"closure"):
            measure(self.frame,0.,1.,4.,7.,2.,40.)
