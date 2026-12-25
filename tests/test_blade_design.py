"""Coverage for the nonplanar tooling and blade design increment."""
import importlib.util
import json
import math
import os
from pathlib import Path
from dataclasses import replace
import tempfile
import unittest

from katana_app.design_exports import export_design_bundle
from katana_app.geometry import export_step, preview_geometry
from katana_app.layup import Ply, schedule
from katana_app.model import Project
from katana_app.release import verify_release
from katana_app.session import Document
from katana_app.shape_editor import reshape
from test_geometry import _cad_available


def layered():
    return replace(Project.default("curved-swept-blade"), fill_material="Example core",
                   fill_density_kg_m3=75, layers=(Ply("Example weave", 1500, .12, 45),
                   Ply("Example tape", 1600, .18, 0, 0, .7, "upper")))


class BladeDesign(unittest.TestCase):
    def test_variable_arm_sections_and_legacy_defaults(self):
        from katana_app.model import LOOP_PROFILE_FIELDS
        from katana_app.toroidal import sections
        base = replace(Project.default("prop-twin"), loop_chord_mm=3, loop_spacing_mm=7)
        prior = Document(base).to_dict()
        prior["schema_version"] = 18
        for key in (*LOOP_PROFILE_FIELDS, "shoulder_style"):
            del prior["project"][key]
        self.assertEqual(Document.from_dict(prior).project, base)
        p = replace(base, return_chord_mm=3.4, outbound_tip_mm=2., return_tip_mm=2.6,
                    loop_flare_mm=.4, outbound_ratio=.15, return_ratio=.21)
        frames,_ = sections(p,p,0)
        n = (len(frames)-19)//2
        for index,chord,ratio in ((0,3.4,.15), (n-1,2.,.15), (-n,2.6,.21), (-1,3.8,.21)):
            a,b = frames[index][:2]
            self.assertAlmostEqual(2*a, chord)
            self.assertAlmostEqual(b/a, ratio)
        self.assertAlmostEqual(frames[len(frames)//2][0]*2, 2.3)
        self.assertNotEqual(base.geometry_hash(), p.geometry_hash())
        self.assertEqual(Document.from_dict(Document(p).to_dict()).project, p)
        with self.assertRaises(ValueError):
            replace(p, loop_flare_mm=3)
        with self.assertRaises(ValueError):
            replace(p, return_ratio=.7)


    def test_quintic_shoulder_control_net(self):
        from katana_app.shoulder import control_points
        for side in (-1, 1):
            for slope in (0., -.35, -1.):
                poles = control_points(5, side, slope, 1.5)
                for triple in (poles[:3], poles[-3:]):
                    for a,b,c in zip(*triple):
                        self.assertAlmostEqual(a-2*b+c, 0)
                self.assertEqual(poles[0][1], poles[1][1])
                dx,dy = (b-a for a,b in zip(poles[-2], poles[-1]))
                self.assertAlmostEqual(dx/dy, side*slope)
        base = replace(Project.default(), shoulder_radius_mm=1)
        eased = replace(base, shoulder_style="quintic")
        self.assertNotEqual(base.geometry_hash(), eased.geometry_hash())
        self.assertEqual(Document.from_dict(Document(eased).to_dict()).project, eased)


    @unittest.skipUnless(_cad_available() and importlib.util.find_spec("cadquery"), "CAD required")
    def test_shoulder_step_and_smooth_tip(self):
        from katana_app.tips import TipShape
        from katana_app.tooling import read_single_step
        tip = TipShape("smooth")
        self.assertAlmostEqual(tip.rows()[-1][1], tip.end_scale)
        self.assertAlmostEqual(tip.rows()[6][1], .51)
        with tempfile.TemporaryDirectory() as folder:
            for p in (replace(Project.default(), tip_shape=tip, shoulder_radius_mm=2),
                      replace(Project.default("curved-swept-blade"), shoulder_radius_mm=1)):
                path = Path(folder)/(p.name+".step")
                report = export_step(p,path)
                self.assertIn("closed shells", report["fillet_readback"])
                part = read_single_step(path)
                self.assertGreaterEqual(sum(f.geomType()=="CYLINDER" for f in part.Faces()),3)
                self.assertEqual(Document.from_dict(Document(p).to_dict()).project,p)
        with self.assertRaises(ValueError):
            replace(Project.default(), shoulder_radius_mm=7)

    def test_material_identity_and_units(self):
        p = layered()
        q = replace(p, layers=p.layers[::-1])
        self.assertNotEqual(p.material_hash(), q.material_hash())
        self.assertEqual(p.geometry_hash(), Project.default("curved-swept-blade").geometry_hash())
        report = schedule(p)
        self.assertGreater(report["blade_mass_g"], report["mass_per_blade_g"])
        self.assertEqual(schedule(replace(p, display_units="in")), report)
        self.assertAlmostEqual(report["layers"][0]["mass_g"], report["layers"][0]["area_mm2"]*.12*.0015)
        self.assertEqual(Document.from_dict(json.loads(json.dumps(Document(p).to_dict()))).project, p)

    def test_lamina_source_and_constants(self):
        ply = Ply("Test",1450,.12,source="Coupon series",revision="R1",e1_gpa=110,
                  e2_gpa=7.5,g12_gpa=4.5,nu12=.27)
        p = replace(Project.default(),layers=(ply,))
        q = replace(p,layers=(replace(ply,revision="R2"),))
        self.assertNotEqual(p.material_hash(),q.material_hash())
        self.assertEqual(p.geometry_hash(),q.geometry_hash())
        self.assertEqual(Document.from_dict(Document(p).to_dict()).project,p)
        for change in (dict(revision=""),dict(e2_gpa=None),dict(g12_gpa=-1),dict(e1_gpa=.01)):
            with self.assertRaises(ValueError):
                replace(ply,**change)

    def test_stack_and_hub_guards(self):
        for bad in (dict(fill_material="core"), dict(fill_density_kg_m3=20),
                    dict(layers=(Ply("weave", 1500, 1.5),)), dict(boss_radius_mm=3),
                    dict(root_fillet_mm=-1), dict(tangent_scale=1.1)):
            with self.assertRaises(ValueError):
                replace(Project.default(), **bad)
        for bad in (dict(bolt_count=1), dict(bolt_count=3, bolt_pcd_mm=6, bolt_diameter_mm=2),
                    dict(boss_radius_mm=2, boss_height_mm=4)):
            with self.assertRaises(ValueError):
                replace(Project.default("prop-twin"), **bad)
        with self.assertRaises(ValueError):
            Ply("weave", 1000, .1, 45, .7, .4)

    def test_saved_loop_controls(self):
        from katana_app.analysis import solve_hover, AnalysisError
        from katana_app.model import OperatingPoint
        p = replace(Project.default("prop-twin"),loop_spacing_mm=7,loop_chord_mm=3)
        other = replace(p, return_twist_deg=8)
        self.assertNotEqual(preview_geometry(p).vertices,preview_geometry(other).vertices)
        self.assertNotEqual(p.geometry_hash(),other.geometry_hash())
        self.assertEqual(Document.from_dict(Document(other).to_dict()).project,other)
        with self.assertRaises(ValueError):
            replace(p,loop_spacing_mm=2)
        with self.assertRaises(AnalysisError):
            solve_hover(p,OperatingPoint())
        for kind in ("openvsp","cad-handoff"):
            with self.assertRaisesRegex(ValueError,"toroidal"):
                export_design_bundle(kind,p,None)

    @unittest.skipUnless(os.environ.get("KATANA_UI_TESTS")=="1","Tk required")
    def test_loop_editor_in_inches(self):
        import tkinter as tk
        from katana_app.ui import KatanaWindow
        root = tk.Tk()
        root.withdraw()
        p = replace(Project.default("prop-twin"),display_units="in")
        app = KatanaWindow(root,Document(p))
        try:
            dialog = app.open_shape_editor()
            dialog.loop.set(True)
            dialog.dimensions["loop_spacing_mm"].set(".27")
            dialog.dimensions["loop_chord_mm"].set(".11")
            dialog.dimensions["return_twist_deg"].set("-6")
            dialog.dimensions["return_tip_mm"].set(".09")
            dialog.dimensions["outbound_ratio"].set(".18")
            self.assertAlmostEqual(dialog.refresh().return_tip_mm,.09*25.4)
            self.assertAlmostEqual(dialog.refresh().outbound_ratio,.18)
            self.assertAlmostEqual(dialog.refresh().loop_spacing_mm,.27*25.4)
            dialog.apply()
            root.update()
            self.assertEqual(app.document.project.return_twist_deg,-6)
            self.assertEqual(preview_geometry(app.document.project).stats["representation"],"toroidal")
            dialog = app.open_shape_editor()
            dialog.loop.set(False)
            dialog.apply()
            self.assertEqual(app.document.project,p)
            app.undo()
            self.assertAlmostEqual(app.document.project.loop_chord_mm,.11*25.4)
        finally:
            app.close()
            root.destroy()

    def test_station_pitch_and_mirrored_preview(self):
        p = Project.default("prop-twin")
        pitches = [12,20,35,50,60]
        q = reshape(p, pitches=pitches, hand="left")
        for s, pitch in zip(q.stations,pitches):
            r = max(q.hub_radius_mm, q.span_mm*s.radius_fraction)
            self.assertAlmostEqual(math.tau*r*math.tan(math.radians(s.twist_deg)), pitch)
        self.assertEqual(Document.from_dict(Document(q).to_dict()).project,q)
        right = replace(q,prop_hand="right")
        self.assertNotEqual(q.geometry_hash(),right.geometry_hash())
        x,y,z = preview_geometry(q).vertices[0]
        self.assertEqual((-x,y,z),preview_geometry(right).vertices[0])
        with self.assertRaises(ValueError):
            reshape(p,pitches=pitches[:-1])
        with self.assertRaises(ValueError):
            reshape(p,pitches=pitches,pitch=40)

    def test_prop_pitch_taper_and_phase(self):
        p = Project.default("prop-quad")
        q = reshape(p, taper=.75, pitch=55, washout=3, sweep=5)
        tip = q.stations[-1]
        self.assertAlmostEqual(tip.twist_deg, math.degrees(math.atan2(55, math.tau*70))-3)
        self.assertAlmostEqual(tip.chord_mm, p.stations[-1].chord_mm*.75)
        self.assertAlmostEqual(tip.sweep_mm, p.stations[-1].sweep_mm+5)
        q = replace(q, bolt_count=4, bolt_pcd_mm=12, bolt_diameter_mm=1, bolt_phase_deg=90)
        self.assertAlmostEqual(q.bolt_centers()[0][0], -6.)
        self.assertTrue(preview_geometry(q).faces)

    @unittest.skipUnless(os.environ.get("KATANA_UI_TESTS") == "1", "Tk required")
    def test_editors_apply_and_undo(self):
        import tkinter as tk
        from katana_app.ui import KatanaWindow
        root = tk.Tk()
        root.withdraw()
        p = replace(Project.default("prop-twin"), display_units="in")
        app = KatanaWindow(root, Document(p))
        try:
            dialog = app.open_layup_editor()
            dialog.fill.set("Bulk")
            dialog.density.set("85")
            for k, v in dict(material="Demo", density_kg_m3="1550", thickness_mm=".003",
                             angle_deg="45", start=".1").items():
                dialog.values[k].set(v)
            dialog.props["source"].set("Example")
            dialog.props["revision"].set("A")
            self.assertTrue(dialog.modify("add"), dialog.error.get())
            preview = dialog.view_ply()
            root.update()
            self.assertIsNotNone(preview)
            preview.destroy()
            dialog.apply()
            root.update()
            self.assertAlmostEqual(app.document.project.layers[0].thickness_mm, .0762)
            self.assertEqual(app.document.project.layers[0].source, "Example")
            self.assertEqual(app.document.project.fill_material, "Bulk")
            dialog = app.open_shape_editor()
            dialog.values["pitch"].set("2")
            dialog.values["rise"].set(".1")
            first = dialog.refresh()
            self.assertEqual(first, dialog.refresh())
            self.assertAlmostEqual(first.stations[-1].dihedral_mm, 2.54)
            dialog.values["pitch"].set("")
            dialog.hand.set("left")
            dialog.distribution.set("1, 1.2, 1.4, 1.6, 2")
            self.assertAlmostEqual(dialog.refresh().stations[-1].twist_deg,first.stations[-1].twist_deg)
            dialog.apply()
            self.assertEqual(app.document.project.prop_hand,"left")
            app.undo()
            app.undo()
            self.assertEqual(app.document.project, p)
        finally:
            app.close()
            root.destroy()


@unittest.skipUnless(_cad_available() and importlib.util.find_spec("cadquery"), "Tooling required")
class BladeCAD(unittest.TestCase):
    def test_variable_loop_step(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = replace(Project.default("prop-twin"), loop_spacing_mm=7, loop_chord_mm=3,
                              return_chord_mm=3.4, outbound_tip_mm=2., return_tip_mm=2.6,
                              outbound_ratio=.15, return_ratio=.21, loop_flare_mm=.4)
            report = export_step(project, Path(tmp)/"variable.step")
            self.assertEqual(report["solid_count"], 1)
            self.assertEqual(report["windows_checked"], 2)


    def test_repeated_shoulders_roundtrip(self):
        from katana_app.model import OperatingPoint
        with tempfile.TemporaryDirectory() as tmp:
            for style in ("circular", "quintic"):
                blade = replace(Project.default(), blade_count=3, root_offset_mm=30,
                                shoulder_radius_mm=1, shoulder_style=style, loft_mode="C2")
                report = export_step(blade, Path(tmp)/(style+".step"),
                                     operating_point=OperatingPoint(collective_deg=6))
                self.assertEqual(report["solid_count"], 3)
                self.assertEqual(report["shoulder_style"], style)
                for part in report["bodies"]:
                    self.assertAlmostEqual(part["volume_mm3"]*3/report["volume_mm3"], 1, places=5)

    def test_twisted_root_strip_and_smooth_lofts(self):
        from katana_app.tooling import read_single_step
        with tempfile.TemporaryDirectory() as tmp:
            for preset in ("rc-heli-blade", "curved-swept-blade"):
                base = Project.default(preset)
                stations = tuple(replace(s,twist_deg=6) if i<2 else s for i,s in enumerate(base.stations))
                for mode in ("ruled","C1","C2"):
                    p = replace(base,stations=stations,loft_mode=mode,shoulder_radius_mm=1)
                    path = Path(tmp)/(preset+mode+".step")
                    with self.subTest(preset=preset,mode=mode):
                        report = export_step(p,path)
                        self.assertEqual(bool(report["root_strip"]),mode!="ruled")
                        solid = read_single_step(path)
                        self.assertGreaterEqual(sum(f.geomType()=="CYLINDER" for f in solid.Faces()),3)

    def test_live_loop_step_and_kernel_preview(self):
        from katana_app.geometry import cad_preview_geometry
        from katana_app.model import OperatingPoint
        from katana_app.tooling import read_single_step
        op = OperatingPoint(collective_deg=3)
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("prop-twin","fpv-tri-blade","prop-quad"):
                p = replace(Project.default(name),loop_spacing_mm=7,loop_chord_mm=3,
                            prop_hand="left" if name!="prop-twin" else "right",azimuth_deg=12,return_twist_deg=5)
                path = Path(tmp)/(name+".step")
                report = export_step(p,path,operating_point=op)
                self.assertEqual(report["windows_checked"],p.blade_count)
                self.assertEqual(report["solid_count"],1)
                solid = read_single_step(path)
                self.assertAlmostEqual(solid.Volume(1.e-8),report["volume_mm3"],places=3)
                if name=="prop-twin":
                    self.assertEqual(cad_preview_geometry(p,op).stats["solid_count"],1)

    def test_toroidal_and_mirrored_step(self):
        from katana_app.model import OperatingPoint
        from katana_app.tooling import ToolOptions
        with tempfile.TemporaryDirectory() as tmp:
            for preset in ("prop-twin","fpv-tri-blade","prop-quad"):
                p = replace(Project.default(preset),prop_hand="left",azimuth_deg=12)
                path = Path(tmp)/preset
                report = export_step(p,path.with_suffix(".step"))
                self.assertEqual(report["solid_count"],1)
                self.assertIn("mirror_readback", report)
                import csv
                result = export_design_bundle("toroidal",p,path,OperatingPoint(collective_deg=3))
                data = json.loads((path/"manifest.json").read_text())
                self.assertEqual(result["loop_openings"],data["loop_openings"])
                self.assertIn("bend-clearance.csv",data["files"])
                with (path/"bend-clearance.csv").open(encoding="utf8",newline="") as stream:
                    rows = list(csv.DictReader(stream))
                self.assertEqual(len(rows),7*p.blade_count)
                self.assertAlmostEqual(min(float(r["strip_width_mm"]) for r in rows if r["strip_width_mm"]),
                                       result["loop_openings"]["verified_bend_passage_mm"])
                self.assertEqual(data["windows_checked"],p.blade_count)
                self.assertGreater(data["solids"]["toroidal.step"]["volume_mm3"],0)
            with self.assertRaises(ValueError):
                export_design_bundle("toroidal",p,Path(tmp)/"bad",options=ToolOptions(loop_chord_mm=12))
            self.assertFalse((Path(tmp)/"bad").exists())

    def test_nonplanar_review_and_tamper(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)/"curved"
            export_design_bundle("release-conformal", layered(), dest)
            data = json.loads((dest/"manifest.json").read_text())
            self.assertEqual(verify_release(dest)["verified_files"], 20)
            self.assertLess(data["mold"]["relative_volume_error"], .005)
            self.assertEqual(data["layup"]["layup_hash"], layered().material_hash())
            self.assertIn("Example weave", (dest/"bom.csv").read_text())
            for side, check in data["mold"]["halves"].items():
                self.assertTrue(check["closed"])
                self.assertEqual((dest/f"mold-{side}.stl").stat().st_size, 84+50*check["triangles"])
            (dest/"layers.csv").write_text("changed")
            with self.assertRaisesRegex(ValueError, "layers.csv"):
                verify_release(dest)

    def test_root_blends_and_tangency(self):
        import cadquery as cq
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"sample.step"
            for preset in ("prop-twin", "fpv-tri-blade", "prop-quad", "rc-heli-blade", "curved-swept-blade"):
                p = Project.default(preset)
                prop = p.family == "fpv-tri-blade"
                options = dict(boss_radius_mm=3.3, boss_height_mm=1.25, bolt_count=4,
                               bolt_pcd_mm=11, bolt_diameter_mm=1.4) if prop else dict(loft_mode="C2")
                p = replace(p, root_fillet_mm=.15, **options)
                with self.subTest(preset=preset):
                    result = export_step(p, path, overwrite=True)
                    self.assertIn("fillet_readback", result)
                    solid = cq.importers.importStep(str(path)).val().Solids()[0]
                    self.assertTrue(solid.isValid())
                    for x,y in p.bolt_centers():
                        self.assertFalse(solid.isInside((x,y,0)))
            q = replace(Project.default("curved-swept-blade"), loft_mode="C2", tangent_scale=.8)
            export_step(q, path, overwrite=True)
            self.assertTrue(cq.importers.importStep(str(path)).val().isValid())
