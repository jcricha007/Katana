"""Local CAD evidence, pose-independent design controls and regression cases."""
from dataclasses import replace
import importlib.util
import json
import math
import os
from pathlib import Path
import tempfile
import unittest

from katana_app.geometry import export_step, preview_geometry
from katana_app.layer_audit import compare_intervals, materials
from katana_app.model import Project, OperatingPoint
from katana_app.session import Document
from katana_app.toroidal import sections
from test_geometry import _cad_available


class DesignQuality(unittest.TestCase):
    def test_tail_sweep_uses_smaller_relief_and_honors_override(self):
        import contextlib
        import io
        from unittest.mock import patch
        from katana_app.cli import main
        from katana_app.tooling import initial_options
        self.assertEqual(initial_options("mold-sweep",Project.default()).relief_mm,.07)
        path = Path(__file__).resolve().parents[1]/"samples"/"tail-rotor.katana"
        with patch("katana_app.cli.export_design_bundle",return_value={}) as export, \
                contextlib.redirect_stdout(io.StringIO()):
            for extra,value in (([],.045),(["--relief-mm",".06"],.06)):
                self.assertEqual(main(["mold-sweep",str(path),"--blade-only","--output","out",*extra]),0)
                self.assertEqual(export.call_args.kwargs["options"].relief_mm,value)

    def test_material_sources_and_closeouts(self):
        film = dict(material="Film", density_kg_m3=1200, source="Test", revision="B")
        schedule = dict(layers=[dict(film, area_mm2=20, thickness_mm=.1)],
                        fill_material="Foam", fill_density_kg_m3=100)
        solids = {"blade":dict(volume_mm3=10),
                  "film":dict(film,volume_mm3=1.5),
                  "band":dict(film,volume_mm3=.6),
                  "other":dict(film,revision="C",volume_mm3=.4),
                  "core":dict(material="Foam",density_kg_m3=100,volume_mm3=7.5)}
        rows = materials(solids,schedule,10)
        self.assertEqual(len(rows),3)
        self.assertAlmostEqual(sum(r["measured_volume_mm3"] for r in rows),10)
        self.assertAlmostEqual(sum(r["nominal_volume_mm3"] for r in rows),10)
        self.assertAlmostEqual(rows[0]["mass_change_g"],.1*1200e-6)
        self.assertAlmostEqual(rows[1]["mass_change_g"],-.5*100e-6)

    def test_overlaps_cannot_cancel_gaps(self):
        gap, overlap, excess = compare_intervals([(0,5)], {
            "skin":[(0,1),(4,5)],"core":[(.8,3.8)]})
        self.assertAlmostEqual(gap,.2)
        self.assertAlmostEqual(overlap,.2)
        self.assertEqual(excess,0)
        self.assertEqual(compare_intervals([(0,1),(2,3)], {"body":[(0,3)]}), (0,0,1))
        self.assertEqual(compare_intervals([(0,2)], {"skin":[(0,1)],"core":[(1,2)]}), (0,0,0))

    def test_bend_reach_preview_identity_and_legacy(self):
        p = replace(Project.default("prop-twin"), loop_spacing_mm=7, loop_chord_mm=3)
        old = Document(p).to_dict()
        old["schema_version"] = 24
        del old["project"]["loop_bend_mm"]
        self.assertEqual(Document.from_dict(old).project.geometry_hash(),p.geometry_hash())
        other = replace(p, loop_bend_mm=4.5)
        self.assertEqual(Document.from_dict(Document(other).to_dict()).project,other)
        self.assertNotEqual(p.geometry_hash(),other.geometry_hash())
        self.assertNotEqual(preview_geometry(p).vertices, preview_geometry(other).vertices)
        frames,_ = sections(other, other, 0)
        mid = len(frames)//2
        self.assertAlmostEqual(frames[mid][2][1],p.span_mm-1.5)
        self.assertAlmostEqual(frames[mid-10][2][1],p.span_mm-1.5-4.5)
        for _,_,_,t,d in frames:
            self.assertAlmostEqual(math.hypot(*t),1.)
            self.assertAlmostEqual(sum(x*y for x,y in zip(t,d)),0.)
        for reach in (-1., .5, 10., math.inf):
            with self.assertRaises(ValueError):
                replace(p, loop_bend_mm=reach)
        with self.assertRaises(ValueError):
            replace(Project.default(),loop_bend_mm=3)

    @unittest.skipUnless(importlib.util.find_spec("cadquery"), "Tooling extra required")
    def test_line_section_includes_both_sides_of_hole(self):
        import cadquery as cq
        from katana_app.cad_sections import LineSection
        shape = cq.Solid.makeBox(4,4,2,(-2,-2,-1)).cut(cq.Solid.makeCylinder(1,4,(0,0,-2)))
        reader = LineSection(shape)
        intervals = reader.intervals((0,0,0),(0,1,0),10)
        recovered = reader._recover((0,0,0),(0,1,0),10,[-2.,-1.,1.])
        self.assertEqual(len(recovered),2)
        with self.assertRaisesRegex(ValueError,"Conflicting"):
            reader._recover((0,0,0),(0,1,0),10,[.25])
        self.assertEqual(len(intervals),2)
        for row,expected in zip(intervals, [(-2,-1),(1,2)]):
            for got,want in zip(row,expected):
                self.assertAlmostEqual(got,want)

    @unittest.skipUnless(importlib.util.find_spec("cadquery") and _cad_available(), "Tooling required")
    def test_actual_trimmed_joint_samples(self):
        with tempfile.TemporaryDirectory() as folder:
            for mode in ("C1","C2"):
                p = replace(Project.default(),loft_mode=mode,shoulder_radius_mm=1,
                            shoulder_style="quintic",root_fillet_mm=.15)
                result = export_step(p,Path(folder)/(mode+".step"),operating_point=OperatingPoint(collective_deg=6))
                report = result["root_surface"]
                self.assertEqual(report["unresolved_samples"],0)
                self.assertGreater(report["bore_rim"]["samples"],0)
                strip = report["root_strip"]
                self.assertGreaterEqual(strip["samples"],8)
                self.assertLess(strip["worst_angle"]["tangent_break_deg"],1.e-5)
                curvature = strip["worst_curvature"]["curvature_jump_per_mm"]
                if mode == "C2":
                    self.assertLess(curvature,1.e-6)
                else:
                    self.assertGreater(curvature,1.e-6)
                json.dumps(report, allow_nan=False)

    @unittest.skipUnless(importlib.util.find_spec("cadquery") and _cad_available(), "Tooling required")
    def test_both_hands_and_all_windows(self):
        with tempfile.TemporaryDirectory() as folder:
            for name in ("prop-twin","fpv-tri-blade","prop-quad"):
                for hand in ("left","right"):
                    p = replace(Project.default(name),loop_spacing_mm=7,loop_chord_mm=3,
                                loop_bend_mm=4.25,prop_hand=hand,azimuth_deg=13,return_twist_deg=4)
                    result = export_step(p,Path(folder)/(name+hand+".step"),
                                         operating_point=OperatingPoint(collective_deg=3))
                    openings = result["loop_openings"]
                    self.assertEqual(len(openings["windows"]),p.blade_count)
                    self.assertGreater(openings["minimum_arm_opening_mm"],0.)
                    for row in openings["windows"]:
                        self.assertEqual(len(row["sections"]),19)
                        self.assertEqual(sum(s["region"]=="bend" for s in row["sections"]),3)
                        self.assertGreater(row["length_mm"],p.span_mm*.5)
                        turn = row["bend_clearance"]
                        self.assertEqual(len(turn["sections"]),7)
                        self.assertLessEqual(turn["closure_radius_mm"],turn["midplane_closure_mm"]+.001)
                        self.assertLess(turn["verified_to_mm"],turn["closure_radius_mm"])
                        self.assertLess(turn["sections"][-1]["opening_mm"],turn["sections"][0]["opening_mm"])
                        self.assertGreater(turn["verified_passage_mm"],0.)
                    self.assertLessEqual(openings["verified_bend_passage_mm"],openings["verified_passage_mm"])
                    self.assertIn(openings["smallest_sampled_bend"]["loop"],range(1,p.blade_count+1))

    @unittest.skipUnless(os.environ.get("KATANA_UI_TESTS")=="1", "Tk required")
    def test_reach_in_inches_and_summary(self):
        import tkinter as tk
        from katana_app.ui import KatanaWindow
        root = tk.Tk()
        root.withdraw()
        project = replace(Project.default("prop-twin"),display_units="in")
        app = KatanaWindow(root,Document(project))
        try:
            dialog = app.open_shape_editor()
            dialog.loop.set(True)
            dialog.dimensions["loop_bend_mm"].set(".16")
            dialog.apply()
            self.assertAlmostEqual(app.document.project.loop_bend_mm,4.064)
            self.assertIn("0.1",app._quality_summary({"loop_openings":{"minimum_arm_opening_mm":2.54}}))
            stats = {"minimum_arm_opening_mm":2.54,"verified_bend_passage_mm":.254,
                     "smallest_sampled_bend":{"loop":2,"opening_mm":.508,"radius_mm":50.8}}
            summary = app._quality_summary({"loop_openings":stats})
            self.assertIn("Loop 2",summary)
            self.assertIn("0.02",summary)
            self.assertIn("0.01",summary)
            app.undo()
            self.assertEqual(app.document.project,project)
        finally:
            app.close()
            root.destroy()
