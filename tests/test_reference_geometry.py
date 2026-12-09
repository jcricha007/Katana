from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import tempfile
import unittest
from unittest.mock import patch

from katana_app import reference_geometry
from katana_app.geometry import preview_geometry
from katana_app.model import OperatingPoint, Project
from katana_app.reference_geometry import inspect_reference_geometry, REFERENCE_SOURCES


def cube_triangles():
    p = ((0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0),
         (0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1))
    faces = ((0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4),
             (3, 7, 6, 2), (0, 4, 7, 3), (1, 2, 6, 5))
    return [tuple(p[i] for i in tri) for q in faces
            for tri in ((q[0], q[1], q[2]), (q[0], q[2], q[3]))]


def binary_stl(triangles):
    payload = b"solid binary header".ljust(80, b" ") + struct.pack("<I", len(triangles))
    return payload + b"".join(struct.pack("<12fH", 0, 0, 1,
                                        *(v for point in tri for v in point), 0) for tri in triangles)


def ascii_stl(triangles):
    lines = ["solid cube"]
    for triangle in triangles:
        lines.extend(("facet normal 0 0 1", "outer loop"))
        lines.extend("vertex " + " ".join(str(v) for v in point) for point in triangle)
        lines.extend(("endloop", "endfacet"))
    return ("\n".join(lines + ["endsolid cube"]) + "\n").encode("ascii")


class ReferenceMeshTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name) / "reference.stl"

    def inspect(self, payload, **kwargs):
        self.path.write_bytes(payload)
        report = inspect_reference_geometry(self.path, **kwargs)
        self.assertEqual(self.path.read_bytes(), payload)
        self.assertEqual(report["source_sha256"], hashlib.sha256(payload).hexdigest())
        json.dumps(report, allow_nan=False)
        return report

    def test_ascii_and_binary_cube_have_same_measured_dimensions_and_topology(self):
        for writer, format_name in ((binary_stl, "binary_stl"), (ascii_stl, "ascii_stl")):
            with self.subTest(format=format_name):
                report = self.inspect(writer(cube_triangles()))
                self.assertEqual(report["format"], format_name)
                self.assertEqual(report["bounds_mm"], [0, 0, 0, 1, 1, 1])
                self.assertEqual(report["extents_mm"], [1, 1, 1])
                self.assertEqual(report["triangle_count"], 12)
                self.assertEqual(report["unique_vertex_count"], 8)
                self.assertAlmostEqual(report["surface_area_mm2"], 6)
                self.assertTrue(report["topology"]["all_edges_paired"])
                self.assertTrue(report["topology"]["consistent_edge_winding"])
                self.assertNotIn("volume_mm3", report)

    def test_input_units_scale_lengths_and_areas_not_hash(self):
        data = binary_stl(cube_triangles())
        mm = self.inspect(data, units="mm")
        inches = self.inspect(data, units="in")
        metres = self.inspect(data, units="m")
        self.assertEqual(mm["source_sha256"], inches["source_sha256"])
        self.assertEqual(inches["extents_mm"], [25.4] * 3)
        self.assertAlmostEqual(inches["surface_area_mm2"], 6 * 25.4 ** 2)
        self.assertEqual(metres["extents_mm"], [1000] * 3)
        with self.assertRaises(ValueError):
            inspect_reference_geometry(self.path, units="cm")

    def test_open_reversed_duplicate_and_degenerate_geometry_is_diagnostic(self):
        cube = cube_triangles()
        opened = self.inspect(binary_stl(cube[:-1]))
        self.assertEqual(opened["topology"]["boundary_edges"], 3)
        self.assertFalse(opened["topology"]["all_edges_paired"])
        reversed_face = [tuple(reversed(cube[0]))] + cube[1:]
        reverse = self.inspect(binary_stl(reversed_face))
        self.assertTrue(reverse["topology"]["all_edges_paired"])
        self.assertEqual(reverse["topology"]["inconsistent_winding_edges"], 3)
        self.assertFalse(reverse["topology"]["consistent_edge_winding"])
        repeated = self.inspect(binary_stl(cube + [cube[0]]))
        self.assertEqual(repeated["topology"]["duplicate_triangles"], 1)
        self.assertEqual(repeated["topology"]["nonmanifold_edges"], 3)
        flat = self.inspect(binary_stl([((0, 0, 0), (1, 0, 0), (2, 0, 0))]))
        self.assertEqual(flat["topology"]["degenerate_triangles"], 1)

    def test_no_tolerance_welding_hides_nearby_open_seams(self):
        cube = cube_triangles()
        cube[0] = ((0.00001, 0, 0),) + cube[0][1:]
        report = self.inspect(binary_stl(cube))
        self.assertFalse(report["topology"]["all_edges_paired"])
        self.assertEqual(report["unique_vertex_count"], 9)

    def test_malformed_input_is_rejected(self):
        triangle = ascii_stl(cube_triangles()[:1])
        malformed = [b"", b"solid empty\nendsolid empty", binary_stl([]),
                     binary_stl(cube_triangles())[:-1],
                     binary_stl(cube_triangles()) + b"trailing bytes",
                     triangle.replace(b"endfacet", b"endwrong"),
                     triangle.replace(b"endsolid cube", b""),
                     triangle + b"unexpected", triangle.replace(b"vertex 0 0 0", b"vertex 0 0")]
        for data in malformed:
            with self.subTest(data=data[:40]), self.assertRaises(ValueError):
                self.inspect(data)

    def test_nonfinite_and_huge_coordinates_are_rejected(self):
        for value in (float("nan"), float("inf"), 1e10):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.inspect(binary_stl([((value, 0, 0), (1, 0, 0), (0, 1, 0))]))
        with self.assertRaises(ValueError):
            self.inspect(ascii_stl(cube_triangles()).replace(b"normal 0 0 1", b"normal nan 0 1"))

    def test_ascii_numeric_grammar_rejects_python_only_number_spellings(self):
        payload = ascii_stl(cube_triangles())
        for replacement in (b"1_0", b"0x1", b"1e", b"--1", b"1.2.3"):
            with self.subTest(number=replacement), self.assertRaises(ValueError):
                self.inspect(payload.replace(b"vertex 0 0 0", b"vertex " + replacement + b" 0 0"))
        scientific = self.inspect(payload.replace(b"vertex 0 0 0", b"vertex +.0 -0.0e3 0E-3"))
        self.assertEqual(scientific["extents_mm"], [1, 1, 1])

    def test_hash_and_measurement_use_one_captured_source_even_if_path_changes(self):
        original = binary_stl(cube_triangles())
        self.path.write_bytes(original)
        read_snapshot = reference_geometry._read_snapshot

        def change_after_read(path):
            captured = read_snapshot(path)
            path.write_bytes(b"changed after capture")
            return captured

        with patch("katana_app.reference_geometry._read_snapshot", side_effect=change_after_read):
            report = inspect_reference_geometry(self.path)
        self.assertEqual(report["source_sha256"], hashlib.sha256(original).hexdigest())
        self.assertEqual(report["source_bytes"], len(original))
        self.assertEqual(report["extents_mm"], [1, 1, 1])
        self.assertEqual(self.path.read_bytes(), b"changed after capture")

    def test_byte_triangle_and_line_budgets(self):
        payload = binary_stl(cube_triangles())
        with patch("katana_app.reference_geometry.MAX_REFERENCE_BYTES", len(payload) - 1), self.assertRaises(ValueError):
            self.inspect(payload)
        for writer in (ascii_stl, binary_stl):
            with patch("katana_app.reference_geometry.MAX_TRIANGLES", 10), self.assertRaises(ValueError):
                self.inspect(writer(cube_triangles()))
        with self.assertRaisesRegex(ValueError, "line exceeds"):
            self.inspect(b"solid " + b"x" * 600 + b"\nendsolid\n")

    def test_comparison_uses_current_collective_and_assembly_pose(self):
        project = replace(Project.default("curved-swept-blade"), root_offset_mm=25,
                          blade_count=2, precone_deg=3, azimuth_deg=35, display_units="in")
        operating = OperatingPoint(collective_deg=14)
        original_hash = project.geometry_hash()
        report = self.inspect(binary_stl(cube_triangles()), project=project, operating_point=operating)
        preview = preview_geometry(project, operating)
        comparison = report["comparison"]
        self.assertEqual(comparison["project_bounds_mm"], list(preview.bounds))
        self.assertEqual(comparison["geometry_hash"], original_hash)
        self.assertEqual(comparison["cad_pose_hash"], preview.stats["cad_pose_hash"])
        self.assertEqual(comparison["collective_deg"], 14)
        self.assertNotEqual(list(preview_geometry(project).bounds), comparison["project_bounds_mm"])
        self.assertEqual(project.geometry_hash(), original_hash)
        self.assertEqual(comparison["bounds_delta_mm"],
                         [a - b for a, b in zip(report["bounds_mm"], preview.bounds)])

    def test_invalid_comparison_and_extension_do_not_read_file(self):
        with self.assertRaisesRegex(ValueError, "regular reference"):
            inspect_reference_geometry(self.path)
        with self.assertRaises(ValueError):
            inspect_reference_geometry(self.path, operating_point=OperatingPoint())
        with self.assertRaises(ValueError):
            inspect_reference_geometry(self.path, project={})
        with self.assertRaises(ValueError):
            inspect_reference_geometry(self.path.with_suffix(".x_t"))
        with self.assertRaisesRegex(ValueError, "units must"):
            inspect_reference_geometry(self.path, units=[])
        self.assertTrue(all(source["redistributed"] is False for source in REFERENCE_SOURCES))
        self.assertTrue(all(source["units"] is None for source in REFERENCE_SOURCES))


def cad_available():
    try:
        import gmsh
        return True
    except (ImportError, OSError):
        if os.environ.get("KATANA_REQUIRE_CAD") == "1":
            raise RuntimeError("Reference STEP tests require working Gmsh.")
        return False


@unittest.skipUnless(cad_available(), "Gmsh is not installed")
class ReferenceSTEPTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name) / "reference.step"

    def write_shape(self, solid=True):
        import gmsh
        gmsh.initialize([], readConfigFiles=False)
        try:
            gmsh.option.setNumber("General.Terminal", 0)
            gmsh.model.add("test-reference")
            if solid:
                gmsh.model.occ.addBox(0, 0, 0, 2, 3, 4)
            else:
                gmsh.model.occ.addRectangle(0, 0, 0, 2, 3)
            gmsh.model.occ.synchronize()
            gmsh.write(str(self.path))
        finally:
            gmsh.finalize()

    def test_step_solid_measures_volume_and_embedded_units(self):
        import gmsh
        self.write_shape()
        data = self.path.read_bytes()
        report = inspect_reference_geometry(self.path)
        json.dumps(report, allow_nan=False)
        self.assertEqual(report["solid_count"], 1)
        self.assertAlmostEqual(report["volume_mm3"], 24)
        for measured, expected in zip(report["extents_mm"], (2, 3, 4)):
            self.assertAlmostEqual(measured, expected, places=5)
        self.assertEqual(report["source_sha256"], hashlib.sha256(data).hexdigest())
        self.assertFalse(gmsh.isInitialized())
        self.assertEqual(self.path.read_bytes(), data)
        with self.assertRaisesRegex(ValueError, "embedded units"):
            inspect_reference_geometry(self.path, units="in")
        # Change the declared length unit while keeping geometric coordinates.
        self.assertIn(b"SI_UNIT(.MILLI.,.METRE.)", data)
        self.path.write_bytes(data.replace(b"SI_UNIT(.MILLI.,.METRE.)", b"SI_UNIT($,.METRE.)"))
        metres = inspect_reference_geometry(self.path)
        self.assertAlmostEqual(metres["volume_mm3"], 24e9, delta=1)
        for measured, expected in zip(metres["extents_mm"], (2000, 3000, 4000)):
            self.assertAlmostEqual(measured, expected, places=5)

    def test_step_conversion_based_inches_remain_supported(self):
        self.write_shape()
        data = self.path.read_bytes()
        pattern = rb"(#\d+) = \( LENGTH_UNIT\(\) NAMED_UNIT\(\*\) SI_UNIT\(\.MILLI\.,\.METRE\.\) \);"
        self.assertIsNotNone(re.search(pattern, data))
        data = re.sub(pattern, rb"\1 = ( CONVERSION_BASED_UNIT('INCH',#9998) LENGTH_UNIT() NAMED_UNIT(#9997) );", data)
        records = (b"#9997 = DIMENSIONAL_EXPONENTS(1.,0.,0.,0.,0.,0.,0.);\n"
                   b"#9998 = LENGTH_MEASURE_WITH_UNIT(LENGTH_MEASURE(25.4),#9999);\n"
                   b"#9999 = ( LENGTH_UNIT() NAMED_UNIT(*) SI_UNIT(.MILLI.,.METRE.) );\n")
        self.path.write_bytes(data.replace(b"ENDSEC;\nEND-ISO", records + b"ENDSEC;\nEND-ISO"))
        report = inspect_reference_geometry(self.path)
        self.assertAlmostEqual(report["volume_mm3"], 24 * 25.4 ** 3, places=5)
        for measured, expected in zip(report["extents_mm"], (50.8, 76.2, 101.6)):
            self.assertAlmostEqual(measured, expected, places=5)

    def test_surface_only_step_is_not_reported_as_a_solid(self):
        self.write_shape(solid=False)
        report = inspect_reference_geometry(self.path)
        self.assertEqual(report["solid_count"], 0)
        self.assertIsNone(report["volume_mm3"])
        self.assertTrue(any("No volume solids" in value for value in report["warnings"]))

    def test_step_uses_captured_bytes_and_labels_overlapping_volume_as_a_sum(self):
        import gmsh
        gmsh.initialize([], readConfigFiles=False)
        try:
            gmsh.option.setNumber("General.Terminal", 0)
            gmsh.model.occ.addBox(0, 0, 0, 2, 3, 4)
            gmsh.model.occ.addBox(1, 0, 0, 2, 3, 4)
            gmsh.model.occ.synchronize()
            gmsh.write(str(self.path))
        finally:
            gmsh.finalize()
        original = self.path.read_bytes()
        read_snapshot = reference_geometry._read_snapshot

        def change_after_read(path):
            captured = read_snapshot(path)
            path.write_bytes(b"changed after capture")
            return captured

        with patch("katana_app.reference_geometry._read_snapshot", side_effect=change_after_read):
            report = inspect_reference_geometry(self.path)
        self.assertEqual(report["source_sha256"], hashlib.sha256(original).hexdigest())
        self.assertEqual(report["solid_count"], 2)
        self.assertAlmostEqual(report["volume_mm3"], 48)
        self.assertIn("overlaps are not removed", report["volume_definition"])
        self.assertEqual(self.path.read_bytes(), b"changed after capture")

    def test_kernel_is_finalized_on_failure_and_existing_session_is_preserved(self):
        import gmsh
        self.write_shape()
        with patch("katana_app.geometry._measure_bodies", side_effect=RuntimeError("bad solid")):
            with self.assertRaisesRegex(RuntimeError, "bad solid"):
                inspect_reference_geometry(self.path)
        self.assertFalse(gmsh.isInitialized())
        gmsh.initialize([], readConfigFiles=False)
        try:
            with self.assertRaisesRegex(RuntimeError, "already in use"):
                inspect_reference_geometry(self.path)
            self.assertTrue(gmsh.isInitialized())
        finally:
            gmsh.finalize()

    def test_kernel_is_finalized_when_configuration_fails_after_initialization(self):
        import gmsh
        self.write_shape()
        with patch.object(gmsh.option, "setNumber", side_effect=RuntimeError("configuration failed")):
            with self.assertRaisesRegex(RuntimeError, "configuration failed"):
                inspect_reference_geometry(self.path)
        self.assertFalse(gmsh.isInitialized())

    def test_step_rejects_syntax_errors_missing_units_and_broken_references_before_import(self):
        self.write_shape()
        original = self.path.read_bytes()
        marker = b"ENDSEC;\nEND-ISO-10303-21;"
        self.assertIn(marker, original)
        malformed = [
            original.replace(marker, b"#9999=BAD_ENTRY(!!!!!);\n" + marker),
            original.replace(marker, b"#9999=CARTESIAN_POINT('',(1.2.3,0.,0.));\n" + marker),
            original.replace(marker, b"#9999=CARTESIAN_POINT('',(1. 0. 0.));\n" + marker),
            original.replace(marker, b"#9999=CARTESIAN_POINT('',(1.,0.,0.);\n" + marker),
            original.replace(marker, b"#9999=AXIS2_PLACEMENT_3D('',#9998,$,$);\n" + marker),
            original.replace(marker, b"#1=CARTESIAN_POINT('',(0.,0.,0.));\n" + marker),
            original.replace(b"GLOBAL_UNIT_ASSIGNED_CONTEXT", b"BAD_UNIT_ASSIGNED_CONTEXT"),
            original.replace(b"LENGTH_UNIT()", b"BAD_LENGTH_UNIT()"),
        ]
        for data in malformed:
            with self.subTest(payload=data[-120:]), patch("katana_app.geometry._load_gmsh") as load:
                self.path.write_bytes(data)
                with self.assertRaises(ValueError):
                    inspect_reference_geometry(self.path)
                load.assert_not_called()
                self.assertEqual(self.path.read_bytes(), data)

    def test_step_lexical_budgets_and_comments_do_not_supply_missing_units(self):
        self.write_shape()
        original = self.path.read_bytes()
        for setting, maximum in (("MAX_STEP_TOKENS", 20), ("MAX_STEP_NESTING", 1), ("MAX_STEP_TOKEN_BYTES", 5)):
            with self.subTest(setting=setting), patch("katana_app.reference_geometry." + setting, maximum), \
                    patch("katana_app.geometry._load_gmsh") as load:
                with self.assertRaisesRegex(ValueError, "inspection budget"):
                    inspect_reference_geometry(self.path)
                load.assert_not_called()
        nested = b"#9999=NESTED(" + b"(" * 70 + b"1." + b")" * 70 + b");\n"
        self.path.write_bytes(original.replace(b"ENDSEC;\nEND-ISO", nested + b"ENDSEC;\nEND-ISO"))
        with self.assertRaisesRegex(ValueError, "nesting exceeds"):
            inspect_reference_geometry(self.path)
        for oversized in (b"'" + b"x" * 1024 + b"'", b"/*" + b"x" * 1024 + b"*/"):
            self.path.write_bytes(original.replace(b"HEADER;", b"HEADER;" + oversized))
            with patch("katana_app.reference_geometry.MAX_STEP_TOKEN_BYTES", 256), \
                    patch("katana_app.geometry._load_gmsh") as load:
                with self.assertRaisesRegex(ValueError, "token"):
                    inspect_reference_geometry(self.path)
                load.assert_not_called()
        self.path.write_bytes(original.replace(b"GLOBAL_UNIT_ASSIGNED_CONTEXT", b"BAD_UNIT_ASSIGNED_CONTEXT")
                              .replace(b"HEADER;", b"/* GLOBAL_UNIT_ASSIGNED_CONTEXT((#346)); */\nHEADER;"))
        with self.assertRaisesRegex(ValueError, "assigned length unit"):
            inspect_reference_geometry(self.path)

    def test_step_budget_and_incomplete_envelope(self):
        self.write_shape()
        with patch("katana_app.reference_geometry.MAX_STEP_REFERENCES", 1):
            with self.assertRaisesRegex(ValueError, "reference count"):
                inspect_reference_geometry(self.path)
        with patch("katana_app.reference_geometry.MAX_STEP_ENTITIES", 1):
            with self.assertRaisesRegex(ValueError, "entity inspection"):
                inspect_reference_geometry(self.path)
        self.path.write_bytes(self.path.read_bytes()[:-40])
        with self.assertRaisesRegex(ValueError, "complete STEP"):
            inspect_reference_geometry(self.path)


if __name__ == "__main__":
    unittest.main()
