import json
import os
from dataclasses import replace
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from katana_app.model import Airfoil, OperatingPoint, Project, Station, import_airfoil
from katana_app.session import Document, atomic_write, json_bytes


class ModelTests(unittest.TestCase):
    def test_curved_preset_matches_existing_blade_study_and_roundtrips(self):
        study = Document.open(Path(__file__).parents[1] / "samples" / "swept-tip-rotor.katana").project
        blade = Project.default("curved-swept-blade")
        self.assertEqual(blade, replace(study, name="Curved swept blade", blade_count=1,
                                       root_offset_mm=0, precone_deg=0, azimuth_deg=0))
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "curved.katana"
            doc = Document(replace(blade, display_units="in"))
            doc.save(target)
            loaded = Document.open(target).project
            self.assertEqual(loaded, doc.project)
            self.assertEqual(loaded.geometry_hash(), blade.geometry_hash())

    def test_display_preferences_do_not_change_geometry_identity(self):
        original=Project.default("fpv-tri-blade")
        changed=replace(original,name="Different label",display_units="in")
        self.assertEqual(original.geometry_hash(),changed.geometry_hash())
        self.assertNotEqual(original.geometry_hash(),replace(original,span_mm=70).geometry_hash())

    def test_roundtrip_detaches_and_rejects_invalid_fields(self):
        project=Project.default()
        record=project.to_dict()
        self.assertEqual(Project.from_dict(record),project)
        record["stations"][0]["chord_mm"]=-1
        with self.assertRaises(ValueError):
            Project.from_dict(record)
        self.assertGreater(project.stations[0].chord_mm,0)
        for bad in (float("nan"),float("inf"),True,"12"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                replace(project,span_mm=bad)

    def test_station_order_and_hub_overlap(self):
        project=Project.default("fpv-tri-blade")
        for values in ({"stations":tuple(reversed(project.stations))},
                       {"hub_radius_mm":2},{"bore_diameter_mm":20},{"blade_count":1}):
            with self.subTest(values=values),self.assertRaises(ValueError):
                replace(project,**values)

    def test_airfoil_selig_import_and_invalid_shape(self):
        source=Airfoil.symmetric()
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"section.dat"
            path.write_text("NACA reference\n"+"\n".join(f"{x} {y}" for x,y in source.coordinates))
            result=import_airfoil(path)
            self.assertEqual(result.coordinates,source.coordinates)
            path.write_text("bad\n1 0\nnot coordinates\n")
            with self.assertRaises(ValueError):
                import_airfoil(path)

    def test_legacy_mm_and_imperial_project_migration(self):
        for version in (1,2):
            record={"schema_version":version,"units":"mm","preset":"fpv-tri-blade",
                    "span_mm":64.75,"chord_mm":13,"thickness_mm":2.2}
            if version==2:
                record["display_units"]="in"
            document=Document.from_dict(record)
            self.assertEqual(document.project.span_mm,64.75)
            self.assertEqual(document.project.display_units,"mm" if version==1 else "in")
            self.assertEqual(document.project.airfoil.name,"Legacy ellipse")
            from katana_app.session import SCHEMA_VERSION
            self.assertEqual(document.to_dict()["schema_version"],SCHEMA_VERSION)
            self.assertEqual(Document.from_dict(document.to_dict()).project,document.project)


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
        self.env=patch.dict(os.environ,{"KATANA_STATE_DIR":str(self.root/"state")})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.temp.cleanup()

    def test_save_reopen_undo_redo_and_backup(self):
        doc=Document()
        path=self.root/"blade.katana"
        doc.save(path)
        self.assertFalse(doc.dirty)
        first=path.read_bytes()
        doc.apply(replace(doc.project,span_mm=350))
        self.assertTrue(doc.dirty)
        doc.undo()
        self.assertFalse(doc.dirty)
        doc.redo()
        doc.save()
        self.assertEqual(Path(str(path)+".bak").read_bytes(),first)
        reopened=Document.open(path)
        self.assertEqual(reopened.project,doc.project)
        self.assertFalse(reopened.dirty)

    def test_failed_publish_preserves_original(self):
        target=self.root/"original.katana"
        target.write_bytes(b"preserve me")
        with patch("katana_app.session.os.replace",side_effect=OSError("simulated disk failure")):
            with self.assertRaises(OSError):
                atomic_write(target,b"replacement")
        self.assertEqual(target.read_bytes(),b"preserve me")
        self.assertEqual(list(self.root.glob("*.tmp")),[])
        with self.assertRaises(FileExistsError):
            atomic_write(target,b"replacement",overwrite=False)
        self.assertEqual(target.read_bytes(),b"preserve me")

    def test_recovery_requires_save_as_and_preserves_original(self):
        doc=Document()
        target=self.root/"blade.katana"
        doc.save(target)
        original=target.read_bytes()
        doc.apply(replace(doc.project,span_mm=351))
        doc.autosave()
        recovered=Document.recover()
        self.assertIsNone(recovered.path)
        self.assertTrue(recovered.dirty)
        self.assertEqual(recovered.project.span_mm,351)
        self.assertEqual(target.read_bytes(),original)
        recovered.save(self.root/"recovered.katana")
        self.assertFalse(Document.recovery_path().exists())

    def test_results_remain_saved_and_turn_stale_after_edits(self):
        doc=Document(Project.default("fpv-tri-blade"))
        from katana_app.analysis import solve_hover
        result=solve_hover(doc.project,doc.operating_point).to_dict()
        doc.add_result(result)
        self.assertEqual(doc.result_status(result),"current")
        doc.apply(replace(doc.project,display_units="in"))
        self.assertEqual(doc.result_status(result),"current")
        doc.apply(operating_point=replace(doc.operating_point,rpm=3500))
        self.assertEqual(doc.result_status(result),"stale")
        doc.undo()
        self.assertEqual(doc.result_status(result),"current")
        doc.save(self.root/"with-result.katana")
        self.assertEqual(Document.open(doc.path).results,doc.results)

    def test_incomplete_results_are_not_current(self):
        doc=Document(Project.default("fpv-tri-blade"))
        fake={"geometry_hash":doc.project.geometry_hash(),"operating_point":doc.operating_point.to_dict(),
              "converged":True,"thrust_n":123}
        self.assertEqual(doc.result_status(fake),"unverified")

    def test_two_sessions_keep_separate_recovery_slots(self):
        first=Document()
        second=Document(first.project)
        # Even two instances of the same saved project cannot clobber recovery.
        second.project_id=first.project_id
        first_path=first.autosave()
        second_path=second.autosave()
        self.assertNotEqual(first_path,second_path)
        first.remove_recovery()
        self.assertTrue(second_path.exists())

    def test_bad_project_cannot_replace_current_document(self):
        path=self.root/"broken.katana"
        path.write_text('{"schema_version":999}')
        with self.assertRaises(ValueError):
            Document.open(path)
        path.write_text('{"schema_version":NaN}')
        with self.assertRaises(ValueError):
            Document.open(path)


if __name__=="__main__":
    unittest.main()
