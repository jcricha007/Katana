import importlib.util
import unittest


@unittest.skipUnless(importlib.util.find_spec("cadquery"),"Tooling required")
class WithdrawalTests(unittest.TestCase):
    def test_closed_shell_and_actual_interference(self):
        import cadquery as cq
        from katana_app.withdrawal import triangles, sweep
        from katana_app.withdrawal_mesh import _check_shell
        solid = cq.Solid.makeCylinder(1, 1)
        fixed = triangles(solid)
        moving = triangles(solid.translate((0,0,1.01)))
        self.assertEqual(sweep(fixed,moving,1,2)["flagged_pairs"], 0)
        self.assertGreater(sweep(fixed,moving,1,2,.02)["flagged_pairs"], 0)
        self.assertGreater(sweep(fixed,moving,-1,2)["flagged_pairs"], 0)
        with self.assertRaisesRegex(ValueError, "seam"):
            _check_shell(fixed[1:])
        reversed_face = fixed.copy()
        reversed_face[0] = reversed_face[0,::-1]
        with self.assertRaisesRegex(ValueError, "seam"):
            _check_shell(reversed_face)

    def test_between_positions_and_wrong_direction(self):
        import numpy as np
        from katana_app.withdrawal import sweep
        a = np.array([[(0.,0.,0.),(1.,0.,0.),(0.,1.,0.)]])
        # Contact occurs between 1% and 5% of a ten millimetre pull.
        moving = a-[0,0,.27]
        r = sweep(a,moving,1,10.)
        self.assertEqual(r["flagged_pairs"],1)
        self.assertAlmostEqual(r["last_contact_mm"],.27)
        self.assertEqual(sweep(a,moving,-1,10.)["flagged_pairs"],0)
        self.assertEqual(sweep(a,moving,1,.25)["flagged_pairs"],0)
        self.assertEqual(sweep(a,moving+[.75,.75,0],1,10.)["flagged_pairs"],0)
        self.assertEqual(sweep(a,a+[0,0,.05],1,10.,.06)["flagged_pairs"],1)
        self.assertEqual(sweep(a,a+[0,0,.05],1,10.,.04)["flagged_pairs"],0)

    def test_vertical_sliding_and_multiple_leaves(self):
        import numpy as np
        from katana_app.withdrawal import sweep
        v = np.array([[(0.,0.,0.),(1.,0.,0.),(0.,0.,1.)]])
        fixed = np.concatenate([v+[i*2,0,0] for i in range(7)])
        report = sweep(fixed,v+[12,0,-.2],1,2.)
        self.assertAlmostEqual(report["last_contact_mm"],1.2)
        self.assertEqual(report["flagged_pairs"],1)
        with self.assertRaises(ValueError):
            sweep(fixed,v,0,1.)
