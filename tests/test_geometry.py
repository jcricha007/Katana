"""CAD invariants verified independently from the desktop presentation."""
from dataclasses import replace
import hashlib
import math
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from katana_app.geometry import (
    cad_preview_geometry, export_step, preview_geometry, sample_sections,
)
from katana_app.model import Airfoil, FAMILIES, PRESETS, Project


def _cad_available():
    try:
        import gmsh
        return True
    except (ImportError, OSError):
        if os.environ.get("KATANA_REQUIRE_CAD") == "1":
            raise RuntimeError("CAD acceptance requires a working Gmsh installation.")
        return False


class SectionGeometryTests(unittest.TestCase):
    def test_section_samples_preserve_chord_thickness_and_position(self):
        project = Project.default("fpv-tri-blade")
        sections = sample_sections(project)
        self.assertEqual(len(sections), len(project.stations))
        for station, section in zip(project.stations, sections):
            local = []
            angle = math.radians(station.twist_deg)
            for x, y, z in section:
                self.assertAlmostEqual(y, station.radius_fraction * project.span_mm)
                x, z = x - station.sweep_mm, z - station.dihedral_mm
                local.append((x * math.cos(angle) - z * math.sin(angle),
                              x * math.sin(angle) + z * math.cos(angle)))
            self.assertAlmostEqual(max(p[0] for p in local) - min(p[0] for p in local),
                                   station.chord_mm)
            self.assertAlmostEqual(max(p[1] for p in local) - min(p[1] for p in local),
                                   station.chord_mm * station.thickness_ratio)

    def test_units_change_display_not_geometry(self):
        project = Project.default()
        imperial = replace(project, display_units="in")
        self.assertEqual(sample_sections(project), sample_sections(imperial))
        self.assertEqual(preview_geometry(project).vertices, preview_geometry(imperial).vertices)
        self.assertEqual(project.geometry_hash(), imperial.geometry_hash())

    def test_airfoil_order_and_start_vertex_do_not_change_section_geometry(self):
        project = Project.default()
        points = project.airfoil.coordinates
        reversed_profile = replace(project, airfoil=Airfoil("reverse", tuple(reversed(points))))
        shifted_profile = replace(project, airfoil=Airfoil("shift", points[10:] + points[:10]))
        self.assertEqual(sample_sections(project), sample_sections(reversed_profile))
        self.assertEqual(sample_sections(project), sample_sections(shifted_profile))

    def test_prop_preview_repeats_same_blade_at_equal_angles(self):
        project = Project.default("fpv-tri-blade")
        mesh = preview_geometry(project)
        sections = sample_sections(project)
        blade_vertices = len(sections) * len(sections[0])
        theta = 2 * math.pi / project.blade_count
        for first, second in zip(mesh.vertices[:blade_vertices],
                                 mesh.vertices[blade_vertices:2 * blade_vertices]):
            x, y, z = first
            self.assertAlmostEqual(second[0], x * math.cos(theta) - y * math.sin(theta))
            self.assertAlmostEqual(second[1], x * math.sin(theta) + y * math.cos(theta))
            self.assertAlmostEqual(second[2], z)
        self.assertEqual(mesh.stats["representation"], "sampled_sections")
        self.assertIn("bore", mesh.stats["note"])

    def test_invalid_extension_and_existing_target_are_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "existing.step"
            target.write_bytes(b"preserved")
            with self.assertRaises(FileExistsError):
                export_step(Project.default(), target)
            self.assertEqual(target.read_bytes(), b"preserved")
            with self.assertRaises(ValueError):
                export_step(Project.default(), Path(folder) / "bad.obj")


@unittest.skipUnless(_cad_available(), "Gmsh is not installed; this is not STEP acceptance")
class CADGeometryTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.output = Path(self.folder.name) / "blade.step"

    def test_all_presets_read_back_independently_with_through_bores(self):
        import gmsh
        for preset in PRESETS:
            with self.subTest(preset=preset):
                project = Project.default(preset)
                report = export_step(project, self.output, overwrite=True)
                payload = self.output.read_bytes()
                self.assertEqual(hashlib.sha256(payload).hexdigest(), report["sha256"])
                self.assertEqual(report["geometry_hash"], project.geometry_hash())
                self.assertEqual(report["units"], "mm")
                self.assertEqual(report["solid_count"], 1)
                self.assertGreater(report["volume_mm3"], 0)
                self.assertIn(b"SI_UNIT(.MILLI.,.METRE.)", payload)
                # A separate reader establishes body, dimensions, and that the
                # intended mounting hole is actually empty in the B-rep.
                gmsh.initialize([], readConfigFiles=False)
                try:
                    gmsh.option.setNumber("General.Terminal", 0)
                    gmsh.option.setString("Geometry.OCCTargetUnit", "MM")
                    gmsh.model.add("independent-reader")
                    gmsh.model.occ.importShapes(str(self.output))
                    gmsh.model.occ.synchronize()
                    solids = gmsh.model.getEntities(3)
                    self.assertEqual(len(solids), 1)
                    bounds = gmsh.model.occ.getBoundingBox(*solids[0])
                    self.assertAlmostEqual(bounds[4], project.span_mm, delta=1e-4)
                    measured = gmsh.model.occ.getMass(*solids[0])
                    self.assertAlmostEqual(measured, report["volume_mm3"], delta=measured * 1e-7)
                    hole_y = project.root_bore_offset_mm if project.family == "rc-heli-blade" else 0
                    self.assertEqual(gmsh.model.isInside(*solids[0], [0, hole_y, 0]), 0)
                    material_x = 3 if project.family == "rc-heli-blade" else 6
                    self.assertEqual(gmsh.model.isInside(*solids[0], [material_x, hole_y, 0]), 1)
                finally:
                    gmsh.finalize()

    def test_changed_span_and_repeated_exports_reproduce_solid(self):
        project = replace(Project.default(), span_mm=350, display_units="in")
        first = export_step(project, self.output)
        second = export_step(project, Path(self.folder.name) / "repeat.step")
        self.assertEqual(first["geometry_hash"], second["geometry_hash"])
        self.assertAlmostEqual(first["volume_mm3"], second["volume_mm3"], places=6)
        self.assertAlmostEqual(first["bounds_mm"][4], 350, delta=1e-4)
        self.assertEqual(first["bounds_mm"], second["bounds_mm"])

    def test_legacy_files_reproduce_original_analytic_ellipse_solids(self):
        import gmsh
        import katana_cad
        for preset in FAMILIES:
            with self.subTest(preset=preset):
                legacy = katana_cad.Project.default(preset)
                record = {"schema_version": 2, "units": "mm", "preset": preset,
                          "span_mm": legacy.span_mm, "chord_mm": legacy.chord_mm,
                          "thickness_mm": legacy.thickness_mm, "display_units": "in"}
                project = Project.from_legacy(record)
                self.assertEqual(project.airfoil.kind, "legacy-ellipse")
                original = Path(self.folder.name) / f"original-{preset}.step"
                original_volume = katana_cad.export_step(legacy, original)
                gmsh.initialize([], readConfigFiles=False)
                try:
                    gmsh.option.setNumber("General.Terminal", 0)
                    gmsh.model.add("legacy-reader")
                    gmsh.model.occ.importShapes(str(original))
                    gmsh.model.occ.synchronize()
                    original_bounds = gmsh.model.occ.getBoundingBox(*gmsh.model.getEntities(3)[0])
                finally:
                    gmsh.finalize()
                report = export_step(project, self.output, overwrite=True)
                self.assertAlmostEqual(report["volume_mm3"], original_volume, delta=original_volume * 1e-7)
                for expected, measured in zip(original_bounds, report["bounds_mm"]):
                    self.assertAlmostEqual(expected, measured, delta=1e-5)

    def test_actual_cad_preview_is_closed_and_has_no_unowned_nodes(self):
        project = Project.default("fpv-tri-blade")
        mesh = cad_preview_geometry(project)
        self.assertEqual(mesh.stats["representation"], "cad_boundary")
        self.assertEqual(mesh.stats["geometry_hash"], project.geometry_hash())
        self.assertGreater(mesh.stats["volume_mm3"], 0)
        self.assertEqual({i for face in mesh.faces for i in face}, set(range(len(mesh.vertices))))
        edge_counts = {}
        for face in mesh.faces:
            for index in range(len(face)):
                key = tuple(sorted((face[index], face[(index + 1) % len(face)])))
                edge_counts[key] = edge_counts.get(key, 0) + 1
        self.assertTrue(edge_counts)
        self.assertEqual(set(edge_counts.values()), {2})

    def test_kernel_failure_preserves_existing_file_and_finalizes(self):
        import gmsh
        self.output.write_bytes(b"previous export")
        with patch("katana_app.geometry._build_solid", side_effect=RuntimeError("failed CAD")):
            with self.assertRaisesRegex(RuntimeError, "failed CAD"):
                export_step(Project.default(), self.output, overwrite=True)
        self.assertEqual(self.output.read_bytes(), b"previous export")
        self.assertFalse(gmsh.isInitialized())
        self.assertEqual(list(Path(self.folder.name).glob(".katana-step-*")), [])

    def test_disconnected_blades_and_missed_bores_do_not_publish(self):
        for preset, expected in (("fpv-tri-blade", "connected"), ("rc-heli-blade", "bore misses")):
            with self.subTest(preset=preset):
                project = Project.default(preset)
                project = replace(project, stations=tuple(replace(s, sweep_mm=200)
                                                          for s in project.stations))
                with self.assertRaisesRegex(RuntimeError, expected):
                    export_step(project, self.output)
                self.assertFalse(self.output.exists())

    def test_cad_does_not_take_over_initialized_external_kernel(self):
        import gmsh
        gmsh.initialize([], readConfigFiles=False)
        try:
            gmsh.option.setNumber("General.Terminal", 0)
            gmsh.model.add("someone-elses-model")
            with self.assertRaisesRegex(RuntimeError, "already in use"):
                export_step(Project.default(), self.output)
            self.assertTrue(gmsh.isInitialized())
            self.assertEqual(gmsh.model.getCurrent(), "someone-elses-model")
        finally:
            gmsh.finalize()


if __name__ == "__main__":
    unittest.main()
