"""CFD exchange contract tests; mocked CAD and synthetic loads, not CFD validation."""
from dataclasses import replace
import hashlib
import json
import math
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from katana_app.analysis import solve_hover
from katana_app.cfd import CFDError, compare_results, export_cfd_bundle, import_cfd_result, validate_cfd_result
from katana_app.model import OperatingPoint, Project, fingerprint
from katana_app.session import Document
from katana_app.pose import cad_pose_hash, collective_angle


def _mock_step(project, path, *, operating_point=None):
    # Deliberately a small test marker, not a claim of CAD or flow acceptance.
    payload = b"ISO-10303-21;\nTEST-ONLY-MOCK-STEP\n"
    Path(path).write_bytes(payload)
    return {"geometry_hash": project.geometry_hash(), "units": "mm", "solid_count": 1,
            "cad_pose_hash":cad_pose_hash(project,operating_point),"collective_deg":collective_angle(operating_point),
            "sha256": hashlib.sha256(payload).hexdigest(), "path": str(path)}


class CFDExchangeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name) / "case"
        self.project = Project.default("fpv-tri-blade")
        self.operating = OperatingPoint()
        self.cad = patch("katana_app.cfd.export_step", side_effect=_mock_step)
        self.cad.start()
        self.addCleanup(self.cad.stop)

    def _bundle(self):
        return export_cfd_bundle(self.project, self.operating, self.folder)

    def _synthetic_result_file(self, *, scale=1.1):
        self._bundle()
        bemt = solve_hover(self.project, self.operating)
        result = json.loads((self.folder / "cfd-result-template.json").read_text())
        result.update(solver_name="Synthetic test fixture, no CFD solve", solver_version="test-1",
                      converged=True, thrust_n=scale*bemt.thrust_n,
                      torque_nm=scale*bemt.torque_nm, power_w=scale*bemt.power_w)
        path = self.folder / "cfd-result.json"
        path.write_text(json.dumps(result), encoding="utf-8")
        return path, bemt

    def test_bundle_contains_captured_project_and_unconverged_template(self):
        manifest = self._bundle()
        self.assertEqual(manifest["geometry_hash"], self.project.geometry_hash())
        self.assertEqual(manifest["operating_point"], self.operating.to_dict())
        self.assertTrue((self.folder / "project.katana").is_file())
        self.assertTrue((self.folder / "geometry.step").is_file())
        template = self.folder / "cfd-result-template.json"
        record = json.loads(template.read_text())
        self.assertIs(record["converged"], False)
        self.assertIsNone(record["thrust_n"])
        with self.assertRaisesRegex(CFDError, "not marked converged"):
            import_cfd_result(template, self.project, self.operating)

    def test_existing_output_is_preserved(self):
        self.folder.mkdir()
        marker = self.folder / "keep.txt"
        marker.write_text("existing")
        with self.assertRaises(FileExistsError):
            self._bundle()
        self.assertEqual(marker.read_text(), "existing")
        self.assertEqual(list(self.folder.iterdir()), [marker])

    def test_raced_empty_destination_is_not_replaced(self):
        def export_then_race(project, path, **kwargs):
            report = _mock_step(project, path, **kwargs)
            self.folder.mkdir()
            return report
        with patch("katana_app.cfd.export_step", side_effect=export_then_race):
            with self.assertRaises(FileExistsError):
                self._bundle()
        self.assertTrue(self.folder.is_dir())
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_failed_export_leaves_no_published_folder(self):
        with patch("katana_app.cfd.export_step", side_effect=RuntimeError("CAD failed")):
            with self.assertRaisesRegex(RuntimeError, "CAD failed"):
                self._bundle()
        self.assertFalse(self.folder.exists())
        self.assertEqual(list(Path(self.temp.name).iterdir()), [])

    def test_collective_is_captured_in_cad_evidence(self):
        operating=replace(self.operating,collective_deg=2)
        manifest=export_cfd_bundle(self.project,operating,self.folder)
        self.assertEqual(manifest["cad_validation"]["cad_pose_hash"],cad_pose_hash(self.project,operating))
        self.assertEqual(manifest["cad_validation"]["collective_deg"],2)

    def test_matching_import_and_signed_comparison(self):
        path, bemt = self._synthetic_result_file(scale=1.1)
        cfd = import_cfd_result(path, self.project, self.operating)
        self.assertEqual(validate_cfd_result(cfd), cfd)
        compared = compare_results(bemt, cfd)
        self.assertEqual(compared["geometry_hash"], self.project.geometry_hash())
        for quantity in compared["quantities"].values():
            self.assertAlmostEqual(quantity["percent_delta"], 10)
            self.assertGreater(quantity["delta"], 0)
        self.assertTrue(any("external solver/user" in warning for warning in cfd["warnings"]))

    def test_optional_power_is_derived_from_signed_shaft_torque(self):
        path, _bemt = self._synthetic_result_file()
        record = json.loads(path.read_text())
        del record["power_w"]
        record["torque_nm"] = -0.002
        path.write_text(json.dumps(record))
        result = import_cfd_result(path, self.project, self.operating)
        self.assertAlmostEqual(result["power_w"], -0.002*self.operating.rpm*math.pi/30)

    def test_active_geometry_and_exact_operating_mismatch_are_refused(self):
        path, _bemt = self._synthetic_result_file()
        for project, operating in ((replace(self.project, span_mm=65), self.operating),
                                   (self.project, replace(self.operating, rpm=3000.00001)),
                                   (self.project, replace(self.operating, axial_velocity_m_s=0.1))):
            with self.subTest(project=project.name, operating=operating), self.assertRaisesRegex(CFDError, "stale"):
                import_cfd_result(path, project, operating)

    def test_result_identity_mismatch_is_refused(self):
        path, _bemt = self._synthetic_result_file()
        baseline = json.loads(path.read_text())
        for key in ("geometry_hash", "step_sha256", "handoff_hash"):
            record = {**baseline, key: "0"*64}
            path.write_text(json.dumps(record))
            with self.subTest(key=key), self.assertRaisesRegex(CFDError, "identity"):
                import_cfd_result(path, self.project, self.operating)

    def test_result_operating_metadata_cannot_omit_default_values(self):
        path, _bemt = self._synthetic_result_file()
        baseline = json.loads(path.read_text())
        for missing in baseline["operating_point"]:
            record = json.loads(json.dumps(baseline))
            del record["operating_point"][missing]
            path.write_text(json.dumps(record))
            with self.subTest(missing=missing), self.assertRaisesRegex(CFDError, "explicitly specify exactly"):
                import_cfd_result(path, self.project, self.operating)
        record = json.loads(json.dumps(baseline))
        record["operating_point"]["temperature_k"] = 288.15
        path.write_text(json.dumps(record))
        with self.assertRaisesRegex(CFDError, "explicitly specify exactly"):
            import_cfd_result(path, self.project, self.operating)

    def test_manifest_operating_metadata_cannot_omit_default_values(self):
        path, _bemt = self._synthetic_result_file()
        manifest_path = self.folder / "manifest.json"
        baseline = json.loads(manifest_path.read_text())
        for missing in baseline["operating_point"]:
            manifest = json.loads(json.dumps(baseline))
            del manifest["operating_point"][missing]
            manifest["handoff_hash"] = fingerprint({k: v for k, v in manifest.items() if k != "handoff_hash"})
            manifest_path.write_text(json.dumps(manifest))
            with self.subTest(missing=missing), self.assertRaisesRegex(CFDError, "explicitly specify exactly"):
                import_cfd_result(path, self.project, self.operating)

    def test_saved_result_status_requires_complete_verified_identity_and_units(self):
        path, _bemt = self._synthetic_result_file()
        imported = import_cfd_result(path, self.project, self.operating)
        document = Document(self.project, self.operating)
        self.assertEqual(document.result_status(imported), "current")
        for kind in ("operating", "units", "verification"):
            record = json.loads(json.dumps(imported))
            if kind == "operating":
                del record["operating_point"]["collective_deg"]
            elif kind == "units":
                record["units"]["torque_nm"] = "lbf*ft"
            else:
                record["verification"]["step_sha256"] = "0" * 64
            with self.subTest(kind=kind), self.assertRaises(CFDError):
                validate_cfd_result(record)
            self.assertEqual(document.result_status(record), "unverified")

    def test_step_and_manifest_changes_are_refused(self):
        path, _bemt = self._synthetic_result_file()
        step_path = self.folder / "geometry.step"
        original = step_path.read_bytes()
        step_path.write_bytes(original.replace(b"TEST", b"FAIL"))
        with self.assertRaisesRegex(CFDError, "STEP hash changed"):
            import_cfd_result(path, self.project, self.operating)
        step_path.write_bytes(original)
        manifest_path = self.folder / "manifest.json"
        manifest = json.loads(manifest_path.read_text())
        manifest["operating_point"]["rpm"] += 1
        manifest_path.write_text(json.dumps(manifest))
        with self.assertRaisesRegex(CFDError, "manifest hash"):
            import_cfd_result(path, self.project, self.operating)

    def test_malformed_nonfinite_and_unconverged_result_refused(self):
        path, _bemt = self._synthetic_result_file()
        baseline = json.loads(path.read_text())
        for key, bad in (("thrust_n", float("nan")), ("torque_nm", True),
                         ("power_w", 123456), ("converged", False),
                         ("solver_name", ""), ("units", {"thrust_n": "lbf"})):
            record = {**baseline, key: bad}
            path.write_text(json.dumps(record))
            with self.subTest(key=key), self.assertRaises(CFDError):
                import_cfd_result(path, self.project, self.operating)
        path.write_text('{"schema_version":1,"schema_version":2}')
        with self.assertRaisesRegex(CFDError, "Duplicate"):
            import_cfd_result(path, self.project, self.operating)

    def test_comparison_rejects_stale_unconverged_or_unimported_evidence(self):
        path, bemt = self._synthetic_result_file()
        cfd = import_cfd_result(path, self.project, self.operating)
        other = solve_hover(self.project, replace(self.operating, rpm=3100))
        with self.assertRaisesRegex(CFDError, "stale"):
            compare_results(other, cfd)
        with self.assertRaisesRegex(CFDError, "not marked converged"):
            compare_results(bemt, {**cfd, "converged": False})
        unimported = json.loads(path.read_text())
        with self.assertRaises(CFDError):
            compare_results(bemt, unimported)
        with self.assertRaises(CFDError):
            validate_cfd_result({"geometry_hash": self.project.geometry_hash(),
                                 "operating_point": self.operating.to_dict(), "converged": True})

    def test_result_without_bundle_is_refused(self):
        path = Path(self.temp.name) / "unaccompanied.json"
        path.write_text("{}")
        with self.assertRaisesRegex(CFDError, "beside the exported"):
            import_cfd_result(path, self.project, self.operating)


if __name__ == "__main__":
    unittest.main()
