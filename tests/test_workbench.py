"""Application workbench releases are verified from samples, not just constructors."""
import csv
from dataclasses import replace
import importlib.util
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from katana_app.availability import reason
from katana_app.components import components
from katana_app.geometry import preview_geometry, export_step
from katana_app.model import Project
from katana_app.pose import cad_pose_hash
from katana_app.session import Document, SCHEMA_VERSION, json_bytes
from katana_app.toroidal import write_loop_csv
from test_geometry import _cad_available

SAMPLES = Path(__file__).resolve().parents[1]/"samples"


def sample(name):
    return Document.open(SAMPLES/(name+".katana"))


class Workbench(unittest.TestCase):
    def test_every_sample_upgrade_and_history(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,KATANA_STATE_DIR=tmp):
            for source in SAMPLES.glob("*.katana"):
                before = source.read_bytes()
                doc = Document.open(source)
                original = doc.project
                doc.apply(project=replace(original,name="Revision B"))
                self.assertTrue(doc.undo())
                self.assertEqual(doc.project,original)
                dest = Path(tmp)/source.name
                doc.save(dest)
                new = Document.open(dest)
                self.assertEqual(new.source_schema,SCHEMA_VERSION)
                self.assertEqual(new.project,original)
                self.assertEqual(source.read_bytes(),before)
                self.assertEqual(len(components(original)),len({r["id"] for r in components(original)}))

    def test_loop_identity_and_section_csv(self):
        loop = sample("three-loop").project
        updated = replace(loop,stations=tuple(replace(x,sweep_mm=x.sweep_mm+.1) for x in loop.stations))
        self.assertEqual(loop.geometry_hash(),updated.geometry_hash())
        self.assertEqual(preview_geometry(loop).vertices,preview_geometry(updated).vertices)
        self.assertNotEqual(loop.geometry_hash(),replace(loop,loop_profile="airfoil").geometry_hash())
        for op in ("bemt","openvsp","cad-handoff","layer-normal","airfoil"):
            self.assertTrue(reason(loop,op))
        out = io.StringIO()
        write_loop_csv(csv.writer(out),loop,5.)
        rows = list(csv.DictReader(io.StringIO(out.getvalue())))
        self.assertEqual({r["arm"] for r in rows},{"outbound","bend","return"})
        self.assertTrue(all(float(r["chord_mm"])==3. for r in rows))

    def test_component_roles_and_section(self):
        from katana_app.inspection import subset
        for name,n in (("two-blade-cyclic-head",48),("eight-blade-tail-rotor",37),("guided-three-blade-head",28)):
            self.assertEqual(len(components(sample(name).project)),n)
        mesh = dict(vertices=[(0,0,0),(0,2,0),(0,2,2)],edges=[[0,1],[1,2]],faces=[[0,1,2]],
                    stats=dict(bodies=[dict(id="a",face_start=0,mesh_faces=1)]))
        v,e,f = subset(mesh,{"a"},(1,1))
        self.assertEqual(len(e),1)
        self.assertEqual({x[1] for x in v},{1.})
        with self.assertRaises(ValueError):
            subset(mesh,set())

    @unittest.skipUnless(importlib.util.find_spec("scipy"),"Tooling needed")
    def test_motion_closure_unreachable_and_limits(self):
        import numpy as np
        from katana_app.motion import sweep, segment_distance
        for name,inputs in (("two-blade-cyclic-head",[5,-5,3]),("eight-blade-tail-rotor",[1]),("tail-rotor",[1])):
            doc = sample(name)
            snapshot = doc.to_dict()
            result = sweep(doc.project,inputs,8)
            rows = result["rows"]
            self.assertEqual(len(rows),40)
            self.assertIsNone(result["first_issue"])
            self.assertLess(max(r["max_error_mm"] for r in rows),1.e-5)
            self.assertTrue(all(abs(v)<1.e-7 for v in rows[0]["pitch_deg"]))
            self.assertGreater(abs(rows[16]["pitch_deg"][0]),1)
            self.assertEqual(snapshot,doc.to_dict())
            json_bytes(result)
        self.assertEqual(sweep(doc.project,[35])["first_issue"]["status"],"unreachable")
        self.assertEqual(sweep(doc.project,[1],rod_limit_deg=.01)["first_issue"]["status"],"limit")
        self.assertAlmostEqual(segment_distance(*np.array([[0,0,0],[1,0,0],[.5,-1,0],[.5,1,0]])),0.)
        with self.assertRaises(ValueError):
            sweep(doc.project,[float("nan")])

    @unittest.skipUnless(_cad_available() and importlib.util.find_spec("cadquery"),"Tooling needed")
    def test_named_subset_and_no_overwrite(self):
        from katana_app.assembly_exchange import export_assembly
        with tempfile.TemporaryDirectory() as tmp:
            p = sample("hardware-rotor").project
            dest = Path(tmp)/"subset"
            keys = ["retention-pin-2","blade-1"]
            export_assembly(p,dest,options=keys)
            m = json.loads((dest/"manifest.json").read_bytes())
            self.assertEqual({r["id"] for r in m["included"]},set(keys))
            self.assertEqual(len(m["omitted"]),3)
            with self.assertRaises(FileExistsError):
                export_assembly(p,dest)
            with self.assertRaises(ValueError):
                export_assembly(p,Path(tmp)/"bad",options=["absent"])

    @unittest.skipUnless(_cad_available() and importlib.util.find_spec("cadquery"),"Tooling needed")
    def test_reopened_seams_and_loop_volume(self):
        from katana_app.toroidal import verify_windows,build_loop
        from katana_app.tooling import kernel
        with tempfile.TemporaryDirectory() as tmp:
            p = replace(sample("two-blade-cyclic-head").project.local_blade(),loft_mode="C2",
                        shoulder_radius_mm=1.,shoulder_style="quintic",root_fillet_mm=.15,tip_tangent=.8)
            report = export_step(p,Path(tmp)/"blade.step")
            for group in ("root_surface","step_surface"):
                for name in ("root_strip","bore_rim","shoulder_trim","tip_cap"):
                    self.assertGreater(report[group][name]["samples"],0)
            loop = replace(sample("three-loop").project,prop_hand="left",loop_profile="airfoil",loop_blend_mm=.1)
            inspected = export_step(loop,Path(tmp)/"loop.step")["loop_openings"]
            self.assertGreater(inspected["verified_passage_mm"],0.)
            body,r = build_loop(loop,loop,0.)
            # Entirely above Z=0 and between section planes.
            block = kernel().Solid.makeBox(1,.15,.15,(-.5,r+.18,.2))
            blocked = kernel().Compound.makeCompound([body,block])
            with self.assertRaisesRegex(ValueError,"full-depth"):
                verify_windows(blocked,loop.blade_count,0.,loop.loop_spacing_mm,r,
                               hub=loop.hub_radius_mm,bend=2*r-loop.hub_radius_mm)


@unittest.skipUnless(os.environ.get("KATANA_UI_TESTS")=="1","Native desktop")
class DesktopWorkbench(unittest.TestCase):
    def test_dormant_controls_and_stale_preview(self):
        import tkinter as tk
        from katana_app.ui import KatanaWindow
        root = tk.Tk()
        root.withdraw()
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,KATANA_STATE_DIR=tmp):
            app = KatanaWindow(root,sample("three-loop"),preferences_path=Path(tmp)/"prefs.json")
            try:
                self.assertTrue(app._inputs["chord_mm"].instate(["disabled"]))
                self.assertTrue(app.action_buttons["bemt"].instate(["disabled"]))
                self.assertTrue(app.export_stations(Path(tmp)/"arms.csv"))
                self.assertTrue(app.open_project(SAMPLES/"two-blade-cyclic-head.katana"))
                self.assertTrue(app._inputs["chord_mm"].instate(["!disabled"]))
                doc = app.document
                app._job_sources["late"] = cad_pose_hash(doc.project,doc.operating_point)
                app.operating_vars["collective_deg"].set("3")
                self.assertTrue(app.apply_inputs())
                with patch.object(app.jobs,"poll",return_value=[dict(id="late",kind="preview",status="completed",result={})]):
                    app.after_cancel(app._poll_timer)
                    app._poll_jobs()
                self.assertIn("earlier design",app.status.get())
                self.assertIsNone(app._inspection)
                self.assertFalse(app.hardware_editor.distances.get_children())
            finally:
                app.close()
                root.destroy()
