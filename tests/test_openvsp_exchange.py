"""Numerical mapping and receiver API contracts, not live OpenVSP validation."""
import csv
from dataclasses import replace
import hashlib
import importlib.util
import json
import math
from pathlib import Path
import tempfile
import types
import unittest
from unittest.mock import patch

from katana_app.airfoils import parametric_airfoil
from katana_app.geometry import sample_sections
from katana_app.model import AirfoilSection, OperatingPoint, PRESETS, Project
from katana_app.openvsp_exchange import export_openvsp_bundle
from katana_app.planform import effective_stations
from katana_app.session import Document


class FakeOpenVSP(types.ModuleType):
    """Strict local API contract double; deliberately not a geometry engine."""
    LINEAR = 0
    XS_FILE_AIRFOIL = 12
    SET_ALL = 0
    PROP_CHORD, PROP_TWIST, PROP_AXIAL, PROP_TANGENTIAL = range(4)
    PROP_RAKE, PROP_SKEW, PROP_SWEEP, PROP_CLI, PROP_THICK = range(4, 9)

    def __init__(self):
        super().__init__("openvsp")
        self.params, self.curves, self.sections, self.loaded = {}, {}, ["root", "middle", "tip"], []
        self.params.update(root=.2, middle=.4, tip=1)
        self.ErrorMgrSingleton = types.SimpleNamespace(getInstance=lambda: types.SimpleNamespace(GetNumTotalErrors=lambda: 0))

    def ClearVSPModel(self):
        pass

    def AddGeom(self, kind):
        assert kind == "PROP"
        return "prop"

    def SetGeomName(self, geom, name):
        assert geom == "prop"

    def FindParm(self, geom, name, group):
        assert geom == "prop"
        return group + "." + name

    def SetParmVal(self, parm, value):
        self.params[parm] = value

    def GetParmVal(self, parm):
        return self.params[parm]

    def Update(self):
        pass

    def GetXSecSurf(self, geom, index):
        assert geom == "prop" and index == 0
        return "surf"

    def GetNumXSec(self, surf):
        assert surf == "surf"
        return len(self.sections)

    def CutXSec(self, geom, index):
        assert geom == "prop" and 0 < index < len(self.sections)-1
        self.sections.pop(index)

    def GetXSec(self, surf, index):
        assert surf == "surf"
        return self.sections[index]

    def GetXSecParm(self, xsec, name):
        assert xsec in self.sections and name == "RadiusFrac"
        return xsec

    def InsertXSec(self, geom, index, shape):
        assert geom == "prop" and shape == self.XS_FILE_AIRFOIL
        name = "section" + str(len(self.sections))
        self.sections.insert(index+1, name)

    def ChangeXSecShape(self, surf, index, shape):
        assert surf == "surf" and shape == self.XS_FILE_AIRFOIL
        assert index < len(self.sections)

    def ReadFileAirfoil(self, xsec, path):
        assert xsec in self.sections and Path(path).is_file()
        self.loaded.append(path)

    def GetAirfoilUpperPnts(self, xsec):
        return [0, 1]

    def GetAirfoilLowerPnts(self, xsec):
        return [0, 1]

    def ResetPropellerThicknessCurve(self, geom):
        assert geom == "prop"
        self.curves[self.PROP_THICK] = ([self.params[x] for x in self.sections], [.123] * len(self.sections))

    def PCurveGetTVec(self, geom, curve):
        return self.curves[curve][0]

    def PCurveGetValVec(self, geom, curve):
        return self.curves[curve][1]

    def SetPCurve(self, geom, curve, t, values, kind):
        assert geom == "prop" and kind == self.LINEAR
        self.curves[curve] = (t, values)

    def WriteVSPFile(self, path, subset):
        assert subset == self.SET_ALL
        Path(path).write_text("API-CONTRACT-TEST-ONLY", encoding="utf-8")


class OpenVSPExchangeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name) / "bundle"

    def bundle(self, project=None, point=None):
        return export_openvsp_bundle(project or Project.default(), self.folder, point)

    def rows(self):
        with (self.folder / "blade-stations.csv").open(encoding="utf-8", newline="") as stream:
            return list(csv.DictReader(stream))

    def script(self):
        spec = importlib.util.spec_from_file_location("exported_openvsp_script", self.folder / "build_openvsp.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_presets_source_profiles_and_hashes_are_captured(self):
        for preset in PRESETS:
            with self.subTest(preset=preset):
                project = Project.default(preset)
                folder = Path(self.temp.name) / preset
                report = export_openvsp_bundle(project, folder)
                self.assertEqual(report["geometry_hash"], project.geometry_hash())
                self.assertEqual(report["section_count"], len(effective_stations(project)))
                self.assertEqual(Document.open(folder / "project.katana").project, project)
                self.assertEqual(report["openvsp_parameters"]["Design"]["NumBlade"], 1)
                for artifact in report["artifacts"]:
                    data = (folder / artifact["file"]).read_bytes()
                    self.assertEqual(len(data), artifact["bytes"])
                    self.assertEqual(hashlib.sha256(data).hexdigest(), artifact["sha256"])
                self.assertNotIn(str(folder), (folder / "manifest.json").read_text())

    def test_exported_profiles_and_centers_reconstruct_katana_station_points(self):
        # Independent coordinate calculation catches sweep signs, quarter-chord
        # corrections, vertical sign, camber scaling and collective-axis errors.
        base = Project.default()
        stations = tuple(replace(s, sweep_mm=11*s.radius_fraction-2, dihedral_mm=3*s.radius_fraction+1,
                                 twist_deg=20-13*s.radius_fraction) for s in base.stations)
        project = replace(base, stations=stations, twist_axis_fraction=.63,
                          airfoil_sections=(AirfoilSection(0, parametric_airfoil(.02)),
                                            AirfoilSection(.6, parametric_airfoil(-.01))))
        operating = OperatingPoint(collective_deg=17)
        self.bundle(project, operating)
        expected = sample_sections(project, operating)
        for row, section in zip(self.rows(), expected):
            profile = [tuple(map(float, line.split())) for line in
                       (self.folder / row["airfoil_file"]).read_text().splitlines()[1:]]
            chord = float(row["chord_over_radius"]) * project.span_mm
            theta = math.radians(float(row["posed_twist_deg"]))
            center_x = float(row["tangential_over_radius"]) * project.span_mm
            center_z = -float(row["axial_over_radius"]) * project.span_mm
            for (px, py), point in zip(profile, section):
                x, z = (px-project.twist_axis_fraction)*chord, py*chord
                reconstructed = (x*math.cos(theta)+z*math.sin(theta)+center_x,
                                 float(row["radius_mm"]), -x*math.sin(theta)+z*math.cos(theta)+center_z)
                for actual, wanted in zip(reconstructed, point):
                    self.assertAlmostEqual(actual, wanted, places=10)
        report = json.loads((self.folder / "manifest.json").read_text())
        self.assertTrue(any("tilts sections" in message for message in report["warnings"]))

    def test_plain_cambered_airfoil_keeps_katana_height_scaling(self):
        project = replace(Project.default(), airfoil=parametric_airfoil(.04))
        self.bundle(project)
        for row, section in zip(self.rows(), sample_sections(project)):
            profile = [tuple(map(float, line.split())) for line in
                       (self.folder / row["airfoil_file"]).read_text().splitlines()[1:]]
            for (_x, y), (_px, _py, pz) in zip(profile, section):
                self.assertAlmostEqual(y*float(row["chord_mm"]), pz, places=11)

    def test_display_units_do_not_rescale_engineering_geometry(self):
        project = replace(Project.default(), display_units="in")
        report = self.bundle(project)
        self.assertEqual(report["units"]["length"], "mm")
        self.assertEqual(report["openvsp_parameters"]["Design"]["Diameter"], 2*project.span_mm)
        self.assertEqual(float(self.rows()[-1]["radius_mm"]), project.span_mm)

    def test_tip_and_assembly_omissions_are_explicit(self):
        project = replace(Project.default("curved-swept-blade"), blade_count=2,
                          root_offset_mm=20, precone_deg=4, azimuth_deg=35, tip_rake_deg=5)
        report = self.bundle(project)
        self.assertTrue(any("radial tip rake is omitted" in item for item in report["warnings"]))
        self.assertEqual(report["excluded_assembly"]["blade_count"], 2)
        self.assertEqual(report["excluded_assembly"]["precone_deg"], 4)
        self.assertEqual(report["openvsp_parameters"]["Design"]["Precone"], 0)

    def test_existing_destination_and_failed_publication_are_safe(self):
        self.folder.mkdir()
        keep = self.folder / "keep.txt"
        keep.write_text("keep")
        with self.assertRaises(FileExistsError):
            self.bundle()
        self.assertEqual(keep.read_text(), "keep")
        target = Path(self.temp.name) / "failed"
        with patch("katana_app.openvsp_exchange._publish_directory", side_effect=RuntimeError("test failure")):
            with self.assertRaisesRegex(RuntimeError, "test failure"):
                export_openvsp_bundle(Project.default(), target)
        self.assertFalse(target.exists())
        self.assertEqual(list(Path(self.temp.name).iterdir()), [self.folder])

    def test_raced_destination_is_not_replaced(self):
        from katana_app.cfd import _publish_directory
        def race(source, target):
            target.mkdir()
            _publish_directory(source, target)
        with patch("katana_app.openvsp_exchange._publish_directory", side_effect=race):
            with self.assertRaises(FileExistsError):
                self.bundle()
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_invalid_inputs_leave_no_output(self):
        with self.assertRaises(ValueError):
            export_openvsp_bundle({}, self.folder)
        with self.assertRaises(ValueError):
            self.bundle(point={"collective_deg": 3})
        self.assertFalse(self.folder.exists())

    def test_generated_script_builds_api_contract_without_solver(self):
        report = self.bundle(Project.default("curved-swept-blade"))
        vsp = FakeOpenVSP()
        with patch.dict("sys.modules", openvsp=vsp):
            path = self.script().main()
        self.assertEqual(path.read_text(), "API-CONTRACT-TEST-ONLY")
        self.assertEqual(len(vsp.loaded), report["section_count"])
        self.assertEqual(vsp.params["Design.ConstructXoC"], .25)
        self.assertEqual(vsp.params["XForm.Y_Rel_Rotation"], 90)
        self.assertEqual(vsp.params["EndCap.CapUMinOption"], 1)
        self.assertEqual(vsp.params["EndCap.CapUMaxOption"], 1)
        self.assertTrue(all(v == 0 for v in vsp.curves[vsp.PROP_SWEEP][1]))
        self.assertTrue(any(v != 0 for v in vsp.curves[vsp.PROP_TANGENTIAL][1]))
        self.assertEqual(vsp.curves[vsp.PROP_THICK][1], [.123]*report["section_count"])
        with self.assertRaises(FileExistsError):
            self.script().main()

    def test_script_rejects_modified_artifact_before_openvsp_import(self):
        self.bundle()
        (self.folder / "airfoils/section-000.dat").write_text("changed")
        with self.assertRaisesRegex(ValueError, "Bundle artifact changed"):
            self.script().main()
        self.assertFalse((self.folder / "blade.vsp3").exists())

    def test_script_rejects_receiver_curve_clamping_without_publishing(self):
        self.bundle()
        vsp = FakeOpenVSP()
        setter = vsp.SetPCurve
        def clamp(geom, curve, t, values, kind):
            setter(geom, curve, t, values, kind)
            if curve == vsp.PROP_CHORD:
                vsp.curves[curve] = (t, [v+.01 for v in values])
        vsp.SetPCurve = clamp
        with patch.dict("sys.modules", openvsp=vsp):
            with self.assertRaisesRegex(RuntimeError, "OpenVSP changed PROP_CHORD"):
                self.script().main()
        self.assertFalse((self.folder / "blade.vsp3").exists())

    def test_script_rejects_modified_manifest_before_using_parameters(self):
        self.bundle()
        path = self.folder / "manifest.json"
        record = json.loads(path.read_text())
        record["openvsp_parameters"]["Design"]["Diameter"] *= 1000
        path.write_text(json.dumps(record), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Bundle manifest changed"):
            self.script().main()
        self.assertFalse((self.folder / "blade.vsp3").exists())

    def test_script_rejects_missing_or_invalid_receiver_thickness(self):
        self.bundle()
        for invalid in ([], [float("nan")], [0], [-.1]):
            with self.subTest(values=invalid):
                vsp = FakeOpenVSP()
                reset = vsp.ResetPropellerThicknessCurve
                def bad_thickness(geom):
                    reset(geom)
                    t, _values = vsp.curves[vsp.PROP_THICK]
                    vsp.curves[vsp.PROP_THICK] = (t, invalid*len(t))
                vsp.ResetPropellerThicknessCurve = bad_thickness
                with patch.dict("sys.modules", openvsp=vsp):
                    with self.assertRaisesRegex(RuntimeError, "thickness"):
                        self.script().main()
                self.assertFalse((self.folder / "blade.vsp3").exists())


if __name__ == "__main__":
    unittest.main()
