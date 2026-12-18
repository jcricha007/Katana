import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from katana_app.model import Project
from katana_app.session import Document
from katana_app.geometry import export_step
from test_geometry import _cad_available


class LoftModes(unittest.TestCase):
    def test_legacy_identity_and_new_mode_roundtrip(self):
        old = Document(Project.default()).to_dict()
        old["schema_version"] = 10
        del old["project"]["loft_mode"]
        original = Document.from_dict(old).project
        self.assertEqual(original.geometry_hash(), Project.default().geometry_hash())
        changed = replace(original, loft_mode="C1")
        self.assertNotEqual(changed.geometry_hash(), original.geometry_hash())
        self.assertEqual(Document.from_dict(Document(changed).to_dict()).project, changed)
        with self.assertRaises(ValueError):
            replace(original, loft_mode="unknown")

    @unittest.skipUnless(_cad_available(), "CAD runtime")
    def test_interpolated_skins_have_fewer_seams(self):
        with tempfile.TemporaryDirectory() as folder:
            for preset in ("rc-heli-blade", "curved-swept-blade", "fpv-tri-blade"):
                counts = []
                for mode in ("ruled", "C1", "C2"):
                    with self.subTest(preset=preset, mode=mode):
                        project = replace(Project.default(preset), loft_mode=mode)
                        report = export_step(project, Path(folder)/(preset+mode+".step"))
                        self.assertEqual(report["loft_mode"], mode)
                        self.assertEqual(report["solid_count"], 1)
                        if preset != "fpv-tri-blade" and mode != "ruled":
                            self.assertAlmostEqual(report["bounds_mm"][4], project.span_mm, delta=.01)
                            self.assertLess(report["bounds_mm"][3], 40 if preset.startswith("curved") else 24.1)
                        counts.append(report["face_count"])
                self.assertTrue(all(n < counts[0] for n in counts[1:]))
