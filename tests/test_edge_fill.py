"""Full-depth edge fill must replace compression with actual reopened material."""
import csv
from dataclasses import replace
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from katana_app.availability import reason
from katana_app.design_exports import export_design_bundle
from katana_app.edge_fill import classify_limits, depth_audit, plan
from katana_app.finished_layers import volume_check
from katana_app.session import Document

SAMPLES = Path(__file__).resolve().parents[1]/"samples"/"layup"


def sample(name="tapered"):
    return Document.open(SAMPLES/f"edge-fill-{name}.katana").project


def rows(path):
    with path.open(encoding="utf8",newline="") as stream:
        return list(csv.DictReader(stream))


class EdgeDesign(unittest.TestCase):
    def test_desktop_only_renews_on_new_completed_checks(self):
        from katana_app.jobs import BackgroundJobs
        with tempfile.TemporaryDirectory() as tmp, patch("katana_app.jobs.subprocess.Popen") as start:
            jobs = BackgroundJobs()
            start.return_value.poll.return_value = None
            target = Path(tmp)/"study"
            jobs.submit("layer-edge",sample(),output=target)
            self.addCleanup(jobs.close)
            job = jobs._active
            self.assertEqual(job["timeout"],1200)
            self.assertTrue(json.loads((job["folder"]/"request.json").read_bytes())["report_progress"])
            progress = job["folder"]/"response.progress.json"
            progress.write_text(json.dumps(dict(phase="Removal",done=1,total=54)))
            with patch("katana_app.jobs.time.monotonic",return_value=job["started"]+1180):
                event, = jobs.poll()
                self.assertEqual(event["status"],"progress")
                self.assertIn("1 of 54",event["message"])
            with patch("katana_app.jobs.time.monotonic",return_value=job["started"]+1250):
                self.assertFalse(jobs.poll())
                self.assertTrue(jobs.busy)
                progress.write_text(json.dumps(dict(phase="Overlap",done=2,total=56)))
                self.assertFalse(jobs.poll())
                progress.write_text("{")
                self.assertFalse(jobs.poll())
            with patch("katana_app.jobs.time.monotonic",return_value=job["started"]+2381):
                failure, = jobs.poll()
                self.assertIn("without progress",failure["error"])
                self.assertFalse(jobs.busy)
                self.assertFalse(target.exists())
                self.assertFalse(job["folder"].exists())

    def test_explicit_short_deadline_is_preserved(self):
        from katana_app.jobs import BackgroundJobs
        with tempfile.TemporaryDirectory() as tmp, patch("katana_app.jobs.subprocess.Popen") as start:
            jobs = BackgroundJobs(timeout=25)
            start.return_value.poll.return_value = None
            try:
                jobs.submit("layer-edge",sample(),output=Path(tmp)/"study")
                self.assertEqual(jobs._active["timeout"],25)
                self.assertIsNone(jobs._active["progress"])
            finally:
                jobs.close()

    def test_prerequisites(self):
        p = sample()
        self.assertFalse(reason(p,"layer-edge"))
        for blade in (replace(p,layers=p.layers[:-1]),replace(p,fill_material="",fill_density_kg_m3=0),
                      replace(p,layers=(*p.layers[:-1],replace(p.layers[-1],side="lower")))):
            self.assertIn("adhesive",reason(blade,"layer-edge"))
        self.assertTrue(reason(replace(p,loft_mode="ruled"),"layer-edge"))

    def test_rejects_bore_or_no_retained_stack(self):
        p = sample()
        with self.assertRaisesRegex(ValueError,"root bore"):
            plan(p,{"core":(4,34)},[(0.,"both","",30,"compression",.5)],{})
        with self.assertRaisesRegex(ValueError,"uncompressed"):
            plan(p,{"core":(4,34)},[(0.,"both","",19,"compression",.5)],{})

    def test_unrecognized_limit_cannot_be_waived(self):
        with self.assertRaisesRegex(ValueError,"unresolved"):
            plan(sample(),{"core":(4,34)},[(0.,"both","",3,"unresolved","")],{})

    def test_band_excludes_full_basis_support(self):
        p = sample()
        limits = [(0.,"both","",7,"pole compression",.5),(.5,"lower","",36,"pole fallback","")]
        report = {}
        intervals = {"core":(3.6,34.4)}
        self.assertEqual(plan(p,intervals,limits,report),(8,33))
        self.assertEqual(intervals["closeout-trailing"],(0,8))
        self.assertEqual(intervals["closeout-leading"],(33,40))
        self.assertEqual(report["original_compression_samples"],1)
        self.assertEqual(report["original_fallback_samples"],1)


@unittest.skipUnless(importlib.util.find_spec("cadquery"),"Install tooling")
class EdgeSolids(unittest.TestCase):
    def verify(self,design):
        blade = sample(design)
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)/"study"
            result = export_design_bundle("layer-edge",blade,folder)
            self.assertIn("retained chord",result["stack_summary"])
            record = json.loads((folder/"manifest.json").read_bytes())
            stack = record["laminate"]
            self.assertTrue(record["status"].startswith("Study only"),record["status"])
            self.assertLess(stack["volume_error"],1.e-5)
            self.assertEqual(stack["compressed_samples"],0)
            self.assertEqual(stack["sections"]["unresolved"],0)
            edge = stack["edge_fill"]
            self.assertGreater(edge["original_compression_samples"],0)
            self.assertGreater(edge["retained_chord_fraction"],.65)
            self.assertLess(edge["retained_chord_fraction"],1.)
            self.assertGreater(edge["resin_mass_g"],0.)
            self.assertAlmostEqual(edge["resin_mass_g"],sum(record["solids"][f"closeout-{s}.step"]["mass_g"]
                                                            for s in ("leading","trailing")))
            self.assertGreater(stack["adhesive_mass_g"],edge["resin_mass_g"])
            width = rows(folder/"edge-fill.csv")
            self.assertEqual(len(width),len(blade.stations))
            for r in width:
                self.assertAlmostEqual(sum(float(r[n]) for n in ("nominal_leading_mm","nominal_trailing_mm",
                                                                  "nominal_stack_width_mm")),float(r["chord_mm"]))
            replaced = rows(folder/"edge-replaced.csv")
            self.assertEqual(len(replaced),edge["original_fallback_samples"]+edge["original_compression_samples"])
            for r in replaced:
                self.assertFalse(edge["trailing_index"] <= int(r["index"]) <= edge["leading_index"])
            depth = rows(folder/"ply-depth.csv")
            self.assertEqual(len(depth),edge["depth_screen"]["lines"])
            self.assertGreater(len(depth),100)
            self.assertEqual(edge["depth_screen"]["unmeasured_plies"],[])
            self.assertEqual({row["status"] for row in depth},{"measured"})
            self.assertTrue(all(float(r["measured_mm"])+.001 >= float(r["scheduled_mm"]) for r in depth))
            self.assertFalse((folder/"layer-limits.csv").exists())
            if design=="tapered" and os.environ.get("KATANA_UI_TESTS")=="1":
                self.check_view(folder)
            return stack,depth

    def check_view(self,folder):
        import tkinter as tk
        from katana_app.study_view import study
        root = tk.Tk()
        root.withdraw()
        try:
            errors = []
            root.report_callback_exception = lambda *args: errors.append(str(args[1]))
            win = study(root,folder)
            win.withdraw()
            root.update()
            self.assertFalse(errors)
            self.assertTrue(any("Root fill" in w.cget("text") for w in win.winfo_children()
                                if w.winfo_class()=="TLabel"))
        finally:
            root.destroy()

    def test_tapered_c2(self):
        stack,depth = self.verify("tapered")
        self.assertTrue(any(r["ply"]=="ply-02-lower" and 0.<float(r["scheduled_mm"])<.04 for r in depth))
        self.assertGreater(stack["edge_fill"]["verified_resin_columns"],0)
        audit = stack["intersections"]
        self.assertEqual(len(audit["subtractions"]),9)
        for metric in ("missing","excess","overlap"):
            self.assertLessEqual(audit[metric+"_mm3"],1.e-5)

    def test_swept_ruled(self):
        stack,depth = self.verify("swept")
        self.assertEqual(stack["refinement"]["unresolved"],0)
        self.assertGreater(len(depth),700)

    def test_progress_counts_removal_pairs_and_excess(self):
        import cadquery as cq
        from katana_app.finished_layers import volume_progress
        from katana_app.jobs import _perform_reported
        whole = cq.Solid.makeBox(2,1,1)
        halves = {"skin":cq.Solid.makeBox(1,1,1),"core":cq.Solid.makeBox(1,1,1,(1,0,0))}
        def run(request):
            return volume_check(whole,halves,sequential=True)
        with tempfile.TemporaryDirectory() as tmp, patch("katana_app.jobs.perform",side_effect=run):
            dest = Path(tmp)/"response.json"
            result = _perform_reported(dict(kind="layer-edge",report_progress=True),dest)
            self.assertAlmostEqual(result["missing_mm3"],0.)
            self.assertEqual(json.loads(dest.with_suffix(".progress.json").read_bytes()),
                             dict(phase="Excess",done=5,total=5))
            self.assertIsNone(volume_progress.get())

    def test_overlapping_or_incomplete_solids(self):
        import cadquery as cq
        whole = cq.Solid.makeBox(2,1,1)
        left = cq.Solid.makeBox(1,1,1)
        for start in (.9,1.1):
            other = cq.Solid.makeBox(2-start,1,1,(start,0,0))
            parts = {"left":left,"core":other}
            if start < 1:
                with self.assertRaisesRegex(ValueError,"removed volume"):
                    volume_check(whole,parts,sequential=True)
            else:
                self.assertAlmostEqual(volume_check(whole,parts,sequential=True)["missing_mm3"],.1)

    def test_retained_depth_detects_thin_and_missing_lines(self):
        import cadquery as cq
        p = sample()
        box = cq.Solid.makeBox(2,2,.03)
        parts = {"core":box,"ply-01-upper":box}
        paths = [(.5,12,(1.,1.,0.),(0.,0.,1.)),(.5,20,(5.,1.,0.),(0.,0.,1.))]
        with tempfile.TemporaryDirectory() as tmp, patch("katana_app.edge_fill._paths",return_value=paths):
            check = depth_audit(Path(tmp),p,{},parts,.02)
        self.assertEqual(check["thin"],1)
        self.assertEqual(check["unresolved"],1)

    def test_uncovered_edge_is_still_a_defect(self):
        import cadquery as cq
        part = cq.Solid.makeBox(4,2,1)
        bands = {"closeout-leading":cq.Solid.makeBox(1,2,1),
                 "closeout-trailing":cq.Solid.makeBox(1,2,1,(3,0,0))}
        rows = [(0.,"both","",0,"edge termination",0.,x,1.) for x in (.5,2.)]
        self.assertEqual(classify_limits(part,bands,rows),(1,rows[1:]))
