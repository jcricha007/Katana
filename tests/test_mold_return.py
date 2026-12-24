"""Return inspection measures STEP parts, including the posed guide locations."""
from contextlib import redirect_stdout
import importlib.util
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from katana_app.cli import main
from katana_app.model import OperatingPoint, Project
from katana_app.mold_return import inputs, verify, ROLES
from katana_app.session import Document
from katana_app.tooling import ToolOptions, export_tooling, package_options, read_single_step


class MoldInputs(unittest.TestCase):
    def test_tolerance_and_identity(self):
        self.assertNotIn("core_fit_mm",package_options(ToolOptions(),"mold-exact"))
        self.assertIn("core_fit_mm",package_options(ToolOptions(core_fit_mm=.02),"mold-exact"))
        self.assertNotIn("core_fit_mm",package_options(ToolOptions(core_fit_mm=.02),"mold-sweep"))
        for bad in (-.01,float("inf"),float("nan"),None):
            with self.assertRaises(ValueError):
                inputs(dict(source=".",returned=".",surface_mm=bad,exchange_mm=.001))

    @unittest.skipUnless(os.environ.get("KATANA_UI_TESTS")=="1","Windows desktop")
    def test_desktop_capture_and_cancel(self):
        import tkinter as tk
        from katana_app.ui import KatanaWindow
        from katana_app.mold_return_view import show
        root = tk.Tk()
        root.withdraw()
        with tempfile.TemporaryDirectory() as tmp:
            app = KatanaWindow(root,Document(Project.default()),preferences_path=Path(tmp)/"prefs.json")
            try:
                with patch("katana_app.ui.filedialog.askdirectory",return_value=tmp), \
                     patch("katana_app.ui.simpledialog.askfloat",side_effect=(.002,.001)), \
                     patch.object(app,"_submit",return_value=True) as submit:
                    app.check_returned_mold()
                    submit.assert_called_once_with("verify-mold",options=dict(source=tmp,returned=tmp,
                                                   surface_mm=.002,exchange_mm=.001))
                with patch("katana_app.ui.filedialog.askdirectory",return_value=""):
                    app.check_returned_mold()
                    self.assertFalse(app.jobs.busy)
                show(root,dict(status="HOLD",package_hash="test",surface_mm=.002,exchange_mm=.001,
                               required_reverse_mm=.014,flags=["Open guide"],exchange={},scope="Study")).destroy()
            finally:
                app.close()
                root.destroy()


@unittest.skipUnless(importlib.util.find_spec("cadquery") and importlib.util.find_spec("gmsh"),"Tooling")
class MoldReturn(unittest.TestCase):
    def test_posed_return_fit_hold_and_rejection(self):
        import gmsh
        from katana_app.geometry import _initialize
        p = Document.open(Path(__file__).resolve().parents[1]/"samples"/"tail-rotor.katana").project.local_blade()
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp)/"study"
            out = Path(tmp)/"returned"
            out.mkdir()
            opts = ToolOptions(cavity_allowance_mm=.020,core_fit_mm=.020,axial_gap_mm=.010)
            export_tooling(p,src,operating_point=OperatingPoint(collective_deg=5),operation="mold-exact",options=opts)
            try:
                _initialize(gmsh)
                for role in ROLES:
                    name = f"study-{role}.step"
                    gmsh.clear()
                    gmsh.model.occ.importShapes(str(src/name))
                    gmsh.model.occ.synchronize()
                    gmsh.write(str(out/name))
            finally:
                gmsh.finalize()
            path = Path(tmp)/"report.json"
            args = ["verify-mold",str(src),str(out),"--surface-mm",".002","--output",str(path)]
            with redirect_stdout(io.StringIO()):
                rc = main(args)
            r = json.loads(path.read_bytes())
            self.assertEqual(rc,0,r["flags"])
            self.assertEqual(len(r["guides"]),8)
            self.assertAlmostEqual(min(row["remaining_mm"] for row in r["guides"]),.006,places=6)
            self.assertTrue(all(row["sampled_margin_mm"]>0. for row in r["pulls"].values()))
            self.assertEqual(r["status"],"review")
            self.assertEqual(main(args),1)
            tight = verify(src,out,.007)
            self.assertEqual(tight["status"],"HOLD")
            self.assertTrue(any("core" in line for line in tight["flags"]))
            self.assertTrue(any("withdrawal" in line for line in tight["flags"]))
            core = out/"study-core.step"
            read_single_step(core).translate((.1,0,0)).exportStep(str(core))
            moved = verify(src,out,.002)
            self.assertIn("core dimensions, centroid or volume changed",moved["flags"])
            self.assertNotIn("pulls",moved)
            (src/"study-lower.step").write_bytes(b"corrupt")
            with self.assertRaisesRegex(ValueError,"Source mismatch"):
                verify(src,out,.002)
