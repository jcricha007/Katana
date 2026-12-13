from dataclasses import replace
import csv
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from katana_app.cad_handoff import USD_LAUNCHER, export_cad_handoff_bundle
from katana_app.geometry import sample_sections, place_blade_point
from katana_app.model import Project, OperatingPoint, fingerprint
from katana_app.session import Document


def _cad_available():
    try:
        import gmsh
        return True
    except (ImportError, OSError):
        if os.environ.get("KATANA_REQUIRE_CAD") == "1":
            raise RuntimeError("CAD handoff tests require Gmsh.")
        return False


def rows(path):
    with Path(path).open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def points(path):
    with Path(path).open(encoding="utf-8", newline="") as stream:
        return [tuple(float(value) for value in row) for row in csv.reader(stream)]


@unittest.skipUnless(_cad_available(), "Gmsh required for actual CAD handoff")
class CADHandoffTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="katana-cad-handoff-test-")
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)

    def test_curved_sections_rails_pose_and_independent_brep(self):
        project = replace(Project.default("curved-swept-blade"), blade_count=2,
                          root_offset_mm=25, precone_deg=3, azimuth_deg=27,
                          display_units="in")
        operating = OperatingPoint(collective_deg=11)
        before = project.to_dict()
        target = self.folder / "handoff"
        result = export_cad_handoff_bundle(project, target, operating)
        manifest = json.loads((target / "manifest.json").read_text())
        self.assertEqual(result["solid_count"], 2)
        self.assertEqual(project.to_dict(), before)
        self.assertEqual(Document.open(target / "project.katana").project, project)
        self.assertEqual(manifest["external_acceptance"], {"ntop": "not_run", "usd_brep": "not_run"})
        recorded_hash = manifest.pop("handoff_hash")
        self.assertEqual(recorded_hash, fingerprint(manifest))
        for filename, record in manifest["files"].items():
            self.assertFalse(Path(filename).is_absolute())
            payload = (target / filename).read_bytes()
            self.assertEqual(hashlib.sha256(payload).hexdigest(), record["sha256"])
            self.assertEqual(len(payload), record["bytes"])
        self.assertEqual(manifest["cad_validation"]["path"], "geometry.step")
        local = sample_sections(project)
        section = len(local) - 1
        local_rows = rows(target / f"sections-local/{section:03d}.csv")
        for raw, expected in zip(local_rows, local[section]):
            self.assertEqual(tuple(float(raw[k]) for k in ("x_mm", "y_mm", "z_mm")), expected)
        self.assertEqual(points(target / f"ntop/sections-local/{section:03d}.csv"), list(local[section]))
        # Rake makes the outer section non-planar in the radial coordinate.
        self.assertGreater(max(p[1] for p in local[section])-min(p[1] for p in local[section]), 1)
        rail = rows(target / "rails-local.csv")[section]
        record = manifest["sections"][section]
        for prefix, field in (("le", "leading_edge_index"), ("te_upper", "trailing_edge_upper_index"),
                              ("te_lower", "trailing_edge_lower_index")):
            self.assertEqual(tuple(float(rail[f"{prefix}_{axis}_mm"]) for axis in "xyz"),
                             local[section][record[field]])
        assembly_rows = rows(target / "sections-assembly.csv")
        point = next(row for row in assembly_rows if row["blade"] == "1" and row["section"] == str(section) and row["point"] == "0")
        self.assertEqual(tuple(float(point[k]) for k in ("x_mm", "y_mm", "z_mm")),
                         place_blade_point(project, local[section][0], 1, 11))
        profile = rows(target / f"profiles-xy/{section:03d}.csv")
        self.assertTrue(all(float(p["z_mm"]) == 0 for p in profile))
        self.assertAlmostEqual(max(float(p["x_mm"]) for p in profile), 16)
        self.assertAlmostEqual(max(float(p["y_mm"]) for p in profile)-min(float(p["y_mm"]) for p in profile), 1.6)
        self.assertEqual(points(target / f"ntop/profiles-xy/{section:03d}.csv"),
                         [tuple(float(p[k]) for k in ("x_mm", "y_mm", "z_mm")) for p in profile])
        for label, prefix in (("leading-edge", "le"), ("trailing-edge-upper", "te_upper"), ("trailing-edge-lower", "te_lower")):
            self.assertEqual(points(target / f"ntop/rails/{label}.csv")[section],
                             tuple(float(rail[f"{prefix}_{axis}_mm"]) for axis in "xyz"))
        import gmsh
        gmsh.initialize([], readConfigFiles=False)
        try:
            gmsh.option.setNumber("General.Terminal", 0)
            gmsh.model.occ.importShapes(str(target / "geometry.brep"))
            gmsh.model.occ.synchronize()
            bodies = gmsh.model.getEntities(3)
            self.assertEqual(len(bodies), 2)
            self.assertAlmostEqual(sum(gmsh.model.occ.getMass(*body) for body in bodies),
                                   manifest["cad_validation"]["volume_mm3"], places=5)
        finally:
            gmsh.finalize()

    def test_existing_target_and_failed_brep_never_publish(self):
        target = self.folder / "existing"
        target.mkdir()
        marker = target / "keep.txt"
        marker.write_text("keep")
        with self.assertRaises(FileExistsError):
            export_cad_handoff_bundle(Project.default(), target)
        self.assertEqual(marker.read_text(), "keep")
        failed = self.folder / "failed"
        with patch("katana_app.cad_handoff._step_to_brep", side_effect=RuntimeError("native failure")):
            with self.assertRaisesRegex(RuntimeError, "native failure"):
                export_cad_handoff_bundle(Project.default(), failed)
        self.assertFalse(failed.exists())
        self.assertEqual(list(self.folder.iterdir()), [target])

    def test_fpv_handoff_contains_fused_hub_and_profile_rows(self):
        target = self.folder / "prop"
        result = export_cad_handoff_bundle(Project.default("fpv-tri-blade"), target, OperatingPoint(collective_deg=4))
        self.assertEqual(result["solid_count"], 1)
        manifest = json.loads((target / "manifest.json").read_text())
        self.assertEqual(manifest["brep_validation"]["solid_count"], 1)
        self.assertEqual({row["blade"] for row in rows(target / "sections-assembly.csv")}, {"0", "1", "2"})

    def test_trailing_rails_follow_kernel_closure_tolerance(self):
        base = Project.default()
        for delta, finite in ((1e-9, True), (.001, False)):
            with self.subTest(endpoint_delta=delta):
                points = list(base.airfoil.coordinates)
                points[-1] = (points[-1][0] - delta, points[-1][1])
                project = replace(base, airfoil=replace(base.airfoil, coordinates=tuple(points)))
                target = self.folder / str(delta)
                export_cad_handoff_bundle(project, target)
                manifest = json.loads((target / "manifest.json").read_text())
                local = sample_sections(project)
                rail = rows(target / "rails-local.csv")[0]
                lower_index = len(local[0]) - 1 if finite else 0
                self.assertEqual(manifest["sections"][0]["trailing_edge_upper_index"], 0)
                self.assertEqual(manifest["sections"][0]["trailing_edge_lower_index"], lower_index)
                self.assertEqual(tuple(float(rail[f"te_lower_{axis}_mm"]) for axis in "xyz"), local[0][lower_index])
                self.assertEqual(manifest["sections"][0]["closure"],
                                 "finite_trailing_edge_line" if finite else "lower_spline_to_upper_trailing_edge")


class USDLauncherTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="katana-usd-contract-")
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        self.brep = self.folder / "geometry.brep"
        self.brep.write_bytes(b"contract fixture only")
        self.converter = self.folder / "converter with spaces.exe"
        self.converter.write_bytes(b"mock; never executed")
        self.validator = self.folder / "validator.exe"
        self.validator.write_bytes(b"mock; never executed")
        (self.folder / "plugin").mkdir()
        (self.folder / "manifest.json").write_text(json.dumps({"geometry_hash": "geometry-id", "cad_pose_hash": "pose-id",
            "files": {"geometry.brep": {"sha256": hashlib.sha256(self.brep.read_bytes()).hexdigest()}}}))
        namespace = {"__file__": str(self.folder / "convert_to_usd.py"), "__name__": "contract_test"}
        exec(compile(USD_LAUNCHER, namespace["__file__"], "exec"), namespace)
        self.convert = namespace["convert"]
        self.stage = Mock()
        self.stage.Traverse.return_value = [SimpleNamespace(GetTypeName=lambda: "BrepArray")]
        self.stage.GetRootLayer().Save.return_value = True
        self.usd_geom = SimpleNamespace(SetStageMetersPerUnit=Mock(return_value=True),
                                       SetStageUpAxis=Mock(return_value=True), Tokens=SimpleNamespace(z="Z"))
        self.pxr = SimpleNamespace(Usd=SimpleNamespace(Stage=SimpleNamespace(Open=Mock(return_value=self.stage))),
                                   UsdGeom=self.usd_geom)

    def test_explicit_command_units_and_output_contract(self):
        output = self.folder / "new output.usda"
        def simulate(command, **kwargs):
            self.assertEqual(kwargs["env"]["OMNISOLID_PLUGIN_PATH"], str((self.folder / "plugin").resolve()))
            self.assertFalse(kwargs.get("shell", False))
            self.assertEqual(kwargs["timeout"], 300)
            if command[0] == str(self.converter.resolve()):
                self.assertEqual(Path(command[1]).read_bytes(), self.brep.read_bytes())
                self.assertNotEqual(Path(command[1]), self.brep.resolve())
                Path(command[2]).write_text("#usda 1.0\n")
            else:
                self.assertEqual(command[0], str(self.validator.resolve()))
                self.assertTrue(Path(command[1]).is_file())
                self.assertEqual(command[2:], ["--level", "2"])
            return SimpleNamespace(returncode=0, stdout=f"BREP_GEOMETRY file={command[1]} breps=1 invalid=0 checksFailed=0\n", stderr="")
        with patch.dict("sys.modules", {"pxr": self.pxr}), patch("subprocess.run", side_effect=simulate) as run:
            report = self.convert(self.converter, self.validator, output, self.folder / "plugin")
        self.assertEqual(run.call_count, 2)
        self.assertTrue(output.exists())
        self.assertEqual(report["meters_per_unit"], .001)
        self.assertEqual(report["validated_brep_count"], 1)
        self.assertEqual(report["source_brep_sha256"], hashlib.sha256(self.brep.read_bytes()).hexdigest())
        self.usd_geom.SetStageMetersPerUnit.assert_called_once_with(self.stage, .001)
        self.usd_geom.SetStageUpAxis.assert_called_once_with(self.stage, "Z")
        self.stage.GetRootLayer().Save.assert_called_once()

    def test_tamper_existing_output_and_failed_converter_preserve_destination(self):
        output = self.folder / "new.usda"
        output.write_text("keep")
        with self.assertRaises(FileExistsError):
            self.convert(self.converter, self.validator, output, self.folder / "plugin")
        self.assertEqual(output.read_text(), "keep")
        new_output = self.folder / "failed.usda"
        with patch.dict("sys.modules", {"pxr": self.pxr}), patch("subprocess.run", return_value=SimpleNamespace(returncode=1, stderr="conversion failed", stdout="")):
            with self.assertRaisesRegex(RuntimeError, "conversion failed"):
                self.convert(self.converter, self.validator, new_output, self.folder / "plugin")
        self.assertFalse(new_output.exists())
        self.brep.write_bytes(b"changed")
        with patch("subprocess.run") as run:
            with self.assertRaisesRegex(ValueError, "checksum"):
                self.convert(self.converter, self.validator, new_output, self.folder / "plugin")
        run.assert_not_called()

    def test_failed_geometry_validation_never_publishes_usd(self):
        output = self.folder / "invalid.usda"
        def simulate(command, **kwargs):
            if command[0] == str(self.converter.resolve()):
                Path(command[2]).write_text("#usda 1.0\n")
                return SimpleNamespace(returncode=0, stdout="", stderr="")
            return SimpleNamespace(returncode=1, stdout="FAIL non-manifold edge", stderr="")
        with patch.dict("sys.modules", {"pxr": self.pxr}), patch("subprocess.run", side_effect=simulate):
            with self.assertRaisesRegex(RuntimeError, "non-manifold edge"):
                self.convert(self.converter, self.validator, output, self.folder / "plugin")
        self.assertFalse(output.exists())
        self.assertFalse(any(p.name.startswith(".katana-usd-") for p in self.folder.iterdir()))

    def test_zero_exit_without_clean_geometry_summary_never_publishes(self):
        for summary in ("", "BREP_GEOMETRY file=x breps=0 invalid=0 checksFailed=0\n",
                        "BREP_GEOMETRY file=x breps=1 invalid=1 checksFailed=2\n"):
            with self.subTest(summary=summary):
                output = self.folder / "unchecked.usda"
                def simulate(command, **kwargs):
                    if command[0] == str(self.converter.resolve()):
                        Path(command[2]).write_text("#usda 1.0\n")
                    return SimpleNamespace(returncode=0, stdout=summary, stderr="")
                with patch.dict("sys.modules", {"pxr": self.pxr}), patch("subprocess.run", side_effect=simulate):
                    with self.assertRaisesRegex(RuntimeError, "nonempty BREP_GEOMETRY"):
                        self.convert(self.converter, self.validator, output, self.folder / "plugin")
                self.assertFalse(output.exists())

    def test_stage_released_before_failed_metadata_cleanup(self):
        output = self.folder / "failed-metadata.usdc"
        released = []
        class Stage:
            def Traverse(self):
                return [SimpleNamespace(GetTypeName=lambda: "BrepArray")]
            def __del__(self):
                released.append(True)
        real_directory = tempfile.TemporaryDirectory
        owner = self
        class StagingDirectory:
            def __init__(self, **kwargs):
                self.directory = real_directory(**kwargs)
            def __enter__(self):
                return self.directory.__enter__()
            def __exit__(self, *args):
                owner.assertTrue(released, "USD stage must release its mapping before directory cleanup")
                return self.directory.__exit__(*args)
        pxr = SimpleNamespace(Usd=SimpleNamespace(Stage=SimpleNamespace(Open=lambda path: Stage())),
                              UsdGeom=SimpleNamespace(SetStageMetersPerUnit=lambda stage, units: False))
        def simulate(command, **kwargs):
            Path(command[2]).write_text("mock USDC")
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        with patch.dict("sys.modules", {"pxr": pxr}), patch("subprocess.run", side_effect=simulate), \
                patch("tempfile.TemporaryDirectory", StagingDirectory):
            with self.assertRaisesRegex(RuntimeError, "millimetre/Z-up"):
                self.convert(self.converter, self.validator, output, self.folder / "plugin")
        self.assertFalse(output.exists())

    def test_timeout_and_output_creation_race_preserve_files(self):
        output = self.folder / "timeout.usda"
        with patch.dict("sys.modules", {"pxr": self.pxr}), \
                patch("subprocess.run", side_effect=subprocess.TimeoutExpired("converter", 300)):
            with self.assertRaises(subprocess.TimeoutExpired):
                self.convert(self.converter, self.validator, output, self.folder / "plugin")
        self.assertFalse(output.exists())
        def simulate(command, **kwargs):
            if command[0] == str(self.converter.resolve()):
                Path(command[2]).write_text("#usda 1.0\n")
            else:
                output.write_text("created concurrently")
            return SimpleNamespace(returncode=0, stdout=f"BREP_GEOMETRY file={command[1]} breps=1 invalid=0 checksFailed=0\n", stderr="")
        with patch.dict("sys.modules", {"pxr": self.pxr}), patch("subprocess.run", side_effect=simulate):
            with self.assertRaises(FileExistsError):
                self.convert(self.converter, self.validator, output, self.folder / "plugin")
        self.assertEqual(output.read_text(), "created concurrently")
        self.assertFalse(any(p.name.startswith(".katana-usd-") for p in self.folder.iterdir()))

    def test_conversion_uses_captured_brep_if_source_is_edited(self):
        output = self.folder / "snapshot.usda"
        expected = self.brep.read_bytes()
        def simulate(command, **kwargs):
            if command[0] == str(self.converter.resolve()):
                self.brep.write_bytes(b"source edited while converter starts")
                self.assertEqual(Path(command[1]).read_bytes(), expected)
                Path(command[2]).write_text("#usda 1.0\n")
            return SimpleNamespace(returncode=0, stdout=f"BREP_GEOMETRY file={command[1]} breps=1 invalid=0 checksFailed=0\n", stderr="")
        with patch.dict("sys.modules", {"pxr": self.pxr}), patch("subprocess.run", side_effect=simulate):
            report = self.convert(self.converter, self.validator, output, self.folder / "plugin")
        self.assertEqual(report["source_brep_sha256"], hashlib.sha256(expected).hexdigest())
        self.assertTrue(output.exists())


if __name__ == "__main__":
    unittest.main()
