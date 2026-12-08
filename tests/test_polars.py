import csv
from dataclasses import replace
import itertools
import math
import os
from pathlib import Path
import tempfile
import unittest
from katana_app.model import Project, OperatingPoint
from katana_app.polars import PolarTable, import_polars, solve_polar_annulus, HEADER
from katana_app.analysis import solve_hover, AnalysisError, ConvergenceError, AnalysisResult, _analysis_hash
from katana_app.session import Document


def linear_table(project, slope=2*math.pi, clamp=False, reynolds=(100,1e7), mach=(0,1)):
    rows=tuple((r,re,m,alpha,slope*math.radians(alpha),.01) for r,re,m,alpha in itertools.product((0,1),reynolds,mach,(-30,-15,0,15,30,45)))
    return PolarTable(rows,project.geometry_hash(),"a"*64,"Synthetic linear verification table",allow_re_mach_clamp=clamp)


class PolarTests(unittest.TestCase):
    def test_multidimensional_interpolation_and_explicit_range_policy(self):
        project=Project.default("fpv-tri-blade")
        rows=tuple((r,re,m,alpha,r+math.log10(re)+2*m+.01*alpha,.01+.001*m) for r,re,m,alpha in itertools.product((0,1),(1e4,1e6),(0,.4),(-10,10)))
        table=PolarTable(rows,project.geometry_hash(),"a"*64,"Synthetic interpolation fixture")
        cl,cd,clamped=table.interpolator.evaluate(.5,1e5,.2,0)
        self.assertAlmostEqual(cl,5.9);self.assertAlmostEqual(cd,.0102);self.assertFalse(clamped)
        with self.assertRaises(ValueError):table.interpolator.evaluate(.5,1e7,.2,0)
        admitted=replace(table,allow_re_mach_clamp=True)
        self.assertTrue(admitted.interpolator.evaluate(.5,1e7,.9,0)[2])
        with self.assertRaises(ValueError):admitted.interpolator.evaluate(.5,1e5,.2,30)
        with self.assertRaises(ValueError):replace(table,rows=rows[:-1])
        with self.assertRaises(ValueError):replace(table,rows=rows+(rows[0],))

    def test_tabulated_linear_coefficients_match_independent_closed_form_path(self):
        project=Project.default("fpv-tri-blade");op=OperatingPoint()
        for loss in (False,True):
            baseline=solve_hover(project,op,cd2=0,tip_loss=loss,tolerance=1e-12)
            tabulated=solve_hover(replace(project,polar_data=linear_table(project)),op,tip_loss=loss,tolerance=1e-12)
            self.assertAlmostEqual(tabulated.thrust_n/baseline.thrust_n,1,places=7)
            self.assertAlmostEqual(tabulated.power_w/baseline.power_w,1,places=7)
        self.assertTrue(all(row["reynolds"]>0 and row["mach"]>0 for row in tabulated.stations))
        self.assertEqual(AnalysisResult.from_dict(tabulated.to_dict()),tabulated)

    def test_polar_lift_changes_result_and_data_changes_mark_result_stale(self):
        project=Project.default("fpv-tri-blade")
        first=replace(project,polar_data=linear_table(project))
        result=solve_hover(first,OperatingPoint())
        second=replace(project,polar_data=linear_table(project,slope=math.pi))
        reduced=solve_hover(second,OperatingPoint())
        self.assertLess(reduced.thrust_n,result.thrust_n)
        self.assertEqual(first.geometry_hash(),second.geometry_hash())
        document=Document(first)
        self.assertEqual(document.result_status(result.to_dict()),"current")
        document.apply(project=second)
        self.assertEqual(document.result_status(result.to_dict()),"stale")
        with self.assertRaisesRegex(AnalysisError,"stale"):
            solve_hover(replace(first,span_mm=first.span_mm+1),OperatingPoint())

    def test_out_of_range_and_unconverged_cases_fail_and_clamping_is_reported(self):
        project=Project.default("fpv-tri-blade")
        limited=linear_table(project,reynolds=(1e5,),mach=(0,))
        with self.assertRaises(AnalysisError):solve_hover(replace(project,polar_data=limited),OperatingPoint())
        result=solve_hover(replace(project,polar_data=replace(limited,allow_re_mach_clamp=True)),OperatingPoint())
        self.assertTrue(any("clamped" in text for text in result.warnings))
        with self.assertRaises(ConvergenceError):solve_hover(replace(project,polar_data=linear_table(project)),OperatingPoint(),max_iterations=1,tolerance=1e-12)

    def test_ambiguous_static_polar_roots_are_rejected(self):
        project=Project.default("fpv-tri-blade")
        curve=((-20,0),(0,3),(5,0),(10,.1),(15,1))
        rows=tuple((.5,re,m,alpha,cl,.01) for re,m,(alpha,cl) in itertools.product((100,1e8),(0,1),curve))
        table=PolarTable(rows,project.geometry_hash(),"a"*64,"Synthetic multiple-root fixture")
        with self.assertRaisesRegex(AnalysisError,"Multiple"):
            solve_polar_annulus(table,.5,.2,.05,100,.1,2,False,500,1e-9)

    def test_import_embeds_rows_and_preserves_legacy_linear_evidence(self):
        project=Project.default("fpv-tri-blade")
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"polar.csv"
            with path.open("w",newline="") as stream:
                writer=csv.writer(stream);writer.writerow(HEADER);writer.writerows(linear_table(project).rows)
            table=import_polars(path,project)
            document=Document(replace(project,polar_data=table));saved=Path(folder)/"polar.katana"
            document.save(saved);path.unlink()
            self.assertEqual(Document.open(saved).project,document.project)
        old=solve_hover(project,OperatingPoint()).to_dict();old["solver_version"]="1.0.0"
        old["analysis_hash"]=_analysis_hash(old["geometry_hash"],old["operating_point"],old["settings"],"1.0.0")
        self.assertEqual(AnalysisResult.from_dict(old).solver_version,"1.0.0")

    @unittest.skipUnless(os.environ.get("KATANA_UI_TESTS")=="1", "Native Tk required")
    def test_polar_editor_import_and_undo(self):
        import tkinter as tk
        from katana_app.ui import KatanaWindow
        root=tk.Tk();root.withdraw()
        project=Project.default("fpv-tri-blade");app=KatanaWindow(root,Document(project))
        try:
            with tempfile.TemporaryDirectory() as folder:
                path=Path(folder)/"polar.csv"
                with path.open("w",newline="") as stream:
                    writer=csv.writer(stream);writer.writerow(HEADER);writer.writerows(linear_table(project).rows)
                editor=app.open_polar_editor()
                self.assertTrue(editor.load(path));self.assertTrue(editor.apply())
                self.assertIsNotNone(app.document.project.polar_data)
                app.undo();self.assertIsNone(app.document.project.polar_data)
        finally:app.close();root.destroy()

    def test_cli_analyzes_embedded_sample_and_preserves_data_identity(self):
        import subprocess, sys, json
        project_path=Path(__file__).resolve().parents[1]/"samples"/"tabulated-fpv-prop.katana"
        document=Document.open(project_path)
        with tempfile.TemporaryDirectory() as folder:
            result_path=Path(folder)/"analysis.json"
            process=subprocess.run([sys.executable,"-m","katana_app","analyze",str(project_path),"--output",str(result_path)],capture_output=True,text=True,timeout=30)
            self.assertEqual(process.returncode,0,process.stderr)
            result=AnalysisResult.from_dict(json.loads(result_path.read_text()))
            self.assertEqual(result.settings["polar_data_hash"],document.project.polar_data.data_hash)
            self.assertEqual(result.operating_point["collective_deg"],5)
